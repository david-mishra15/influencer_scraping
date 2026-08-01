"""Shared discovery pipeline: turns raw channel IDs into saved, scored,
enriched ``Creator`` rows.

This is the single implementation of
``Search -> Fetch Channel Details -> Fetch Latest Videos -> Compute Quality
Metrics -> Apply Quality Filters -> Lead Scoring -> Save Qualified Creator ->
Email Extraction`` used by every entry point that persists a discovered
channel: the resumable job runner (``services/discovery_runner.py``), the
direct ``/youtube/search`` API endpoint (``api/youtube_routes.py``), and the
legacy queue-based worker (``services/profile_processor.py``). Centralizing
it here means a channel is scored/filtered identically no matter how it was
discovered, and there is exactly one place to change that logic.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from models.creator import Creator
from schemas.creator import CreatorCreate
from services.lead_enrichment import LeadEnrichmentService, email_source_from_enrichment
from services.lead_scoring import LeadScoringService, QualityFilterService
from services.quality_metrics import QualityMetricsService
from services.youtube_discovery import YouTubeDiscoveryService
from utils.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class PipelineOutcome:
    creator: Creator | None
    saved: bool
    is_new: bool
    rejected_reason: str | None = None


class CreatorDiscoveryPipeline:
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
    ) -> None:
        if creator_repository is None:
            if session is None:
                raise ValueError(
                    "CreatorDiscoveryPipeline requires either session or creator_repository"
                )
            creator_repository = CreatorRepository(session)

        self._settings = settings
        self._youtube_discovery = youtube_discovery or YouTubeDiscoveryService(settings)
        self._lead_enrichment = lead_enrichment or LeadEnrichmentService(settings)
        self._creator_repository = creator_repository
        self._quality_metrics = quality_metrics or QualityMetricsService(settings)
        self._quality_filter = quality_filter or QualityFilterService(settings)
        self._lead_scoring = lead_scoring or LeadScoringService(settings)

    async def process_channel_ids(
        self, channel_ids: list[str], keyword: str
    ) -> list[PipelineOutcome]:
        if not channel_ids:
            return []

        channels = await asyncio.to_thread(
            self._youtube_discovery.fetch_channel_details, channel_ids
        )

        outcomes: list[PipelineOutcome] = []
        seen_channel_ids: set[str] = set()
        for channel in channels:
            try:
                outcome = await self._process_one(channel, keyword, seen_channel_ids)
            except Exception:
                # A single channel's enrichment/persistence failure is logged
                # and skipped -- it must never fail the whole batch. This is
                # the one place that decision is made, so all three pipeline
                # entry points get the same resilience.
                logger.exception(
                    "Skipping channel after enrichment/persistence failure",
                    channel_id=channel.get("id"),
                    keyword=keyword,
                )
                continue
            if outcome is not None:
                outcomes.append(outcome)
        return outcomes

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

        lead_score = self._lead_scoring.score(
            subscriber_count=formatted.get("subscriber_count"),
            video_count=formatted.get("video_count"),
            metrics=metrics,
        )
        if lead_score < self._settings.lead_score_threshold:
            logger.info(
                "Channel rejected below lead score threshold",
                channel_id=channel_id,
                lead_score=lead_score,
                threshold=self._settings.lead_score_threshold,
            )
            return PipelineOutcome(
                creator=None,
                saved=False,
                is_new=False,
                rejected_reason="below_lead_score_threshold",
            )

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
                **metrics.as_dict(),
                **enrichment.as_dict(),
            )
        )
        source = email_source_from_enrichment(enrichment)
        if source is not None:
            await self._creator_repository.mark_email_discovered(creator, source)

        return PipelineOutcome(
            creator=creator, saved=True, is_new=existing is None, rejected_reason=None
        )
