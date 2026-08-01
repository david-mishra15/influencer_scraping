"""Single entry point for V2 deep creator analysis.

Composes the V2 analysers -- video analysis, freshness, health, authority and
topic classification -- over one already-fetched video sample, and folds in
V1's ``QualityMetricsService`` rather than recomputing what it already owns.

Having exactly one place that assembles a ``CreatorAnalysis`` means the
pipeline, any future worker, and the tests all describe a channel with the
same numbers, and adding a V2 dimension later is a change in one file.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from config.settings import Settings
from services.channel_health import ChannelHealth, ChannelHealthService
from services.creator_authority import CreatorAuthority, CreatorAuthorityService
from services.quality_metrics import QualityMetrics, QualityMetricsService
from services.topic_classification import TopicClassification, TopicClassificationService
from services.video_analysis import (
    CreatorFreshness,
    CreatorFreshnessService,
    VideoAnalysis,
    VideoAnalysisService,
)


@dataclass(frozen=True)
class CreatorAnalysis:
    """Everything V2 knows about one channel."""

    metrics: QualityMetrics
    video_analysis: VideoAnalysis
    freshness: CreatorFreshness
    health: ChannelHealth
    authority: CreatorAuthority
    topics: TopicClassification
    topic_match_score: float | None

    def as_creator_fields(self) -> dict[str, object]:
        """Flattens the analysis into the V2 ``creators`` columns.

        V1 columns are intentionally excluded -- they are written from
        ``QualityMetrics.as_dict()`` by the pipeline, so there is exactly one
        writer per column and V2 can never overwrite a V1 metric with a
        differently-derived value.
        """
        return {
            **self.video_analysis.as_dict(),
            **self.freshness.as_dict(),
            **self.health.as_dict(),
            **self.authority.as_dict(),
            **self.topics.as_dict(),
            "topic_match_score": self.topic_match_score,
        }


class CreatorAnalysisService:
    def __init__(
        self,
        settings: Settings,
        *,
        quality_metrics: QualityMetricsService | None = None,
        video_analysis: VideoAnalysisService | None = None,
        freshness: CreatorFreshnessService | None = None,
        health: ChannelHealthService | None = None,
        authority: CreatorAuthorityService | None = None,
        topics: TopicClassificationService | None = None,
    ) -> None:
        self._settings = settings
        self._quality_metrics = quality_metrics or QualityMetricsService(settings)
        self._video_analysis = video_analysis or VideoAnalysisService(settings)
        self._freshness = freshness or CreatorFreshnessService(settings)
        self._health = health or ChannelHealthService(settings)
        self._authority = authority or CreatorAuthorityService(settings)
        self._topics = topics or TopicClassificationService(settings)

    def analyze(
        self,
        *,
        videos: list[dict[str, Any]],
        channel: dict[str, Any],
        desired_topic: str | None = None,
        metrics: QualityMetrics | None = None,
        now: datetime | None = None,
    ) -> CreatorAnalysis:
        """Analyses one channel from its formatted channel dict and video pool.

        ``metrics`` may be passed in when the caller has already computed V1
        quality metrics for this channel, so a pipeline never computes them
        twice.
        """
        subscriber_count = channel.get("subscriber_count")

        quality_metrics = metrics or self._quality_metrics.compute(
            videos, subscriber_count, now=now
        )
        video_analysis = self._video_analysis.analyze(videos, now=now)
        freshness = self._freshness.compute(videos, now=now)
        health = self._health.evaluate(
            subscriber_count=subscriber_count,
            metrics=quality_metrics,
            analysis=video_analysis,
        )
        authority = self._authority.compute(
            published_at=channel.get("published_at"),
            video_count=channel.get("video_count"),
            total_view_count=channel.get("view_count"),
            recent_avg_views=quality_metrics.avg_views,
            now=now,
        )
        topics = self._topics.classify(
            videos,
            channel_title=channel.get("title"),
            channel_description=channel.get("description"),
        )
        topic_match_score = self._topics.topic_match_score(topics, desired_topic)

        return CreatorAnalysis(
            metrics=quality_metrics,
            video_analysis=video_analysis,
            freshness=freshness,
            health=health,
            authority=authority,
            topics=topics,
            topic_match_score=topic_match_score,
        )
