"""V2 discovery pipeline (Feature 12), extending the V1 pipeline.

Stage order is the point of this class -- each stage is cheaper than the one
after it, so a channel that will be rejected is rejected before anything
expensive is spent on it:

    Channel details (already paid for, 1 unit per 50 channels)
      -> Eligibility (country / subscriber range)   .. free
      -> Quick screen                               .. free  <-- V2 Feature 12
      -> Fetch latest videos                        .. 2 quota units
      -> V1 quality metrics + V1 quality filters
      -> V2 deep analysis (health/authority/topics/freshness)
      -> V2 health + topic-match gates
      -> Lead score threshold
      -> Email enrichment                           .. network I/O  <-- last
      -> Upsert

V1 ran email enrichment *before* knowing whether the channel would be kept
and had no pre-video screen at all. Moving enrichment behind every gate and
adding the free quick screen is where the API-call saving comes from.

``CreatorDiscoveryPipelineV2`` subclasses ``CreatorDiscoveryPipeline`` and
overrides only ``_process_one``. Batching, per-channel error isolation and
the ``PipelineOutcome`` contract are inherited unchanged, so both pipelines
behave identically to their callers and there is still one implementation of
each shared step.
"""

from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from schemas.creator import CreatorCreate
from services.creator_analysis import CreatorAnalysisService
from services.creator_pipeline import CreatorDiscoveryPipeline, PipelineOutcome
from services.lead_enrichment import LeadEnrichmentService, email_source_from_enrichment
from services.lead_scoring import LeadScoringService, QualityFilterService
from services.lead_scoring_v2 import (
    HealthFilterService,
    LeadScoringServiceV2,
    QuickScreenService,
)
from services.quality_metrics import QualityMetricsService
from services.youtube_discovery import YouTubeDiscoveryService
from utils.logging import get_logger

logger = get_logger(__name__)

V2_DISCOVERY_SOURCE_VIDEO_SEARCH = "video_search"
V2_DISCOVERY_SOURCE_CHANNEL_SEARCH = "channel_search"


class CreatorDiscoveryPipelineV2(CreatorDiscoveryPipeline):
    def __init__(
        self,
        settings: Settings,
        *,
        session: AsyncSession | None = None,
        youtube_discovery: YouTubeDiscoveryService | None = None,
        lead_enrichment: LeadEnrichmentService | None = None,
        creator_repository: CreatorRepository | None = None,
        quality_metrics: QualityMetricsService | None = None,
        quality_filter: QualityFilterService | None = None,
        lead_scoring: LeadScoringService | None = None,
        creator_analysis: CreatorAnalysisService | None = None,
        quick_screen: QuickScreenService | None = None,
        health_filter: HealthFilterService | None = None,
        lead_scoring_v2: LeadScoringServiceV2 | None = None,
        desired_topic: str | None = None,
        discovery_source: str = V2_DISCOVERY_SOURCE_VIDEO_SEARCH,
    ) -> None:
        super().__init__(
            settings,
            session=session,
            youtube_discovery=youtube_discovery,
            lead_enrichment=lead_enrichment,
            creator_repository=creator_repository,
            quality_metrics=quality_metrics,
            quality_filter=quality_filter,
            lead_scoring=lead_scoring,
        )
        self._creator_analysis = creator_analysis or CreatorAnalysisService(settings)
        self._quick_screen = quick_screen or QuickScreenService(settings)
        self._health_filter = health_filter or HealthFilterService(settings)
        self._lead_scoring_v2 = lead_scoring_v2 or LeadScoringServiceV2(settings)
        # An explicit "" desired topic means "targeting deliberately off" and
        # must not fall back to the configured default.
        self._desired_topic = desired_topic if desired_topic is not None else settings.desired_topic
        self._discovery_source = discovery_source

    async def _process_one(
        self, channel: dict, keyword: str, seen_channel_ids: set[str]
    ) -> PipelineOutcome | None:
        formatted = self._youtube_discovery._format_channel(channel, keyword)
        if formatted is None:
            return PipelineOutcome(
                creator=None,
                saved=False,
                is_new=False,
                rejected_reason="filtered:channel_ineligible",
            )

        channel_id = formatted["channel_id"]
        if channel_id in seen_channel_ids:
            return None
        seen_channel_ids.add(channel_id)

        # --- Stage 1: quick screen (free -- no extra API call) ---------------
        quick = self._quick_screen.screen(
            video_count=formatted.get("video_count"),
            total_view_count=formatted.get("view_count"),
        )
        if not quick.passed:
            logger.info(
                "Channel rejected by quick screen before deep analysis",
                channel_id=channel_id,
                reasons=quick.reasons,
            )
            return PipelineOutcome(
                creator=None,
                saved=False,
                is_new=False,
                rejected_reason=f"filtered:{','.join(quick.reasons)}",
            )

        # --- Stage 2: deep analysis (costs 2 quota units) --------------------
        try:
            videos = await asyncio.to_thread(
                self._youtube_discovery.fetch_latest_videos,
                formatted.get("uploads_playlist_id"),
                self._settings.creator_video_sample_size,
            )
        except Exception:
            logger.exception("Latest-videos lookup failed", channel_id=channel_id)
            videos = []

        metrics = self._quality_metrics.compute(videos, formatted.get("subscriber_count"))

        filter_result = self._quality_filter.evaluate(
            video_count=formatted.get("video_count"), metrics=metrics
        )
        if not filter_result.passed:
            reason = f"filtered:{','.join(filter_result.reasons)}"
            logger.info(
                "Channel rejected by quality filters",
                channel_id=channel_id,
                reasons=filter_result.reasons,
            )
            return PipelineOutcome(creator=None, saved=False, is_new=False, rejected_reason=reason)

        analysis = self._creator_analysis.analyze(
            videos=videos,
            channel=formatted,
            desired_topic=self._desired_topic,
            metrics=metrics,
        )

        # --- Stage 3: V2 gates ----------------------------------------------
        health_result = self._health_filter.evaluate(
            health=analysis.health, topic_match_score=analysis.topic_match_score
        )
        if not health_result.passed:
            logger.info(
                "Channel rejected by V2 health/topic gates",
                channel_id=channel_id,
                reasons=health_result.reasons,
                health_score=analysis.health.health_score,
                suspected_fake_subscribers=analysis.health.is_suspected_fake_subscribers,
                topic_match_score=analysis.topic_match_score,
            )
            return PipelineOutcome(
                creator=None,
                saved=False,
                is_new=False,
                rejected_reason=f"filtered:{','.join(health_result.reasons)}",
            )

        if self._settings.v2_lead_score_active:
            lead_score = self._lead_scoring_v2.score(
                metrics=metrics,
                health=analysis.health,
                authority=analysis.authority,
                freshness=analysis.freshness,
                topic_match_score=analysis.topic_match_score,
            )
            lead_score_version = 2
        else:
            lead_score = self._lead_scoring.score(
                subscriber_count=formatted.get("subscriber_count"),
                video_count=formatted.get("video_count"),
                metrics=metrics,
            )
            lead_score_version = 1

        if lead_score < self._settings.lead_score_threshold:
            logger.info(
                "Channel rejected below lead score threshold",
                channel_id=channel_id,
                lead_score=lead_score,
                lead_score_version=lead_score_version,
                threshold=self._settings.lead_score_threshold,
            )
            return PipelineOutcome(
                creator=None,
                saved=False,
                is_new=False,
                rejected_reason="below_lead_score_threshold",
            )

        # --- Stage 4: enrichment, only for channels that survived everything -
        existing = await self._creator_repository.get_by_channel_id(channel_id)
        enrichment = await self._lead_enrichment.enrich(formatted.get("description"))

        creator = await self._creator_repository.upsert(
            CreatorCreate(
                channel_id=channel_id,
                channel_url=formatted["channel_url"],
                title=formatted["title"] or channel_id,
                description=formatted.get("description"),
                subscriber_count=formatted.get("subscriber_count"),
                video_count=formatted.get("video_count"),
                view_count=formatted.get("view_count"),
                thumbnail=formatted.get("thumbnail"),
                published_at=formatted.get("published_at"),
                keyword=formatted.get("discovered_keyword", keyword),
                country="India",
                lead_score=lead_score,
                lead_score_version=lead_score_version,
                discovery_source=self._discovery_source,
                **metrics.as_dict(),
                **analysis.as_creator_fields(),
                **enrichment.as_dict(),
            )
        )
        source = email_source_from_enrichment(enrichment)
        if source is not None:
            await self._creator_repository.mark_email_discovered(creator, source)

        logger.info(
            "Creator saved by V2 pipeline",
            channel_id=channel_id,
            lead_score=lead_score,
            health_score=analysis.health.health_score,
            authority_score=analysis.authority.authority_score,
            freshness_score=analysis.freshness.freshness_score,
            primary_topic=analysis.topics.primary_topic,
            topic_match_score=analysis.topic_match_score,
        )
        return PipelineOutcome(
            creator=creator, saved=True, is_new=existing is None, rejected_reason=None
        )
