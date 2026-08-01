"""Computes per-channel quality metrics from a channel's latest videos.

Single source of truth for the metrics the discovery pipeline scores and
filters on -- avg views, engagement rate, upload recency/frequency, and
growth trend -- so ``CreatorDiscoveryPipeline`` (and every entry point that
uses it) sees identical numbers for identical input.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from config.settings import Settings
from models.creator import GrowthTrend


@dataclass(frozen=True)
class QualityMetrics:
    avg_views: int | None
    engagement_rate: float | None
    last_upload_date: datetime | None
    last_upload_days: int | None
    uploads_last_90_days: int
    growth_trend: GrowthTrend | None

    def as_dict(self) -> dict[str, object]:
        return {
            "avg_views": self.avg_views,
            "engagement_rate": self.engagement_rate,
            "last_upload_date": self.last_upload_date,
            "last_upload_days": self.last_upload_days,
            "uploads_last_90_days": self.uploads_last_90_days,
            "growth_trend": self.growth_trend,
        }


class QualityMetricsService:
    """Derives ``QualityMetrics`` from a channel's fetched video pool.

    ``videos`` is expected sorted newest-first; this is enforced here rather
    than trusted from the caller, since YouTube's uploads-playlist ordering
    isn't a documented guarantee.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def compute(
        self,
        videos: list[dict[str, Any]],
        subscriber_count: int | None,
        *,
        now: datetime | None = None,
    ) -> QualityMetrics:
        now = now or datetime.now(UTC)
        ordered = sorted(videos, key=lambda video: video["published_at"], reverse=True)

        sample = ordered[: self._settings.creator_latest_videos_count]
        avg_views = self._average_views(sample)
        engagement_rate = self._engagement_rate(avg_views, subscriber_count)

        last_upload_date = ordered[0]["published_at"] if ordered else None
        last_upload_days = (now - last_upload_date).days if last_upload_date else None

        window_start = now - timedelta(days=self._settings.creator_upload_frequency_window_days)
        uploads_last_90_days = sum(
            1 for video in ordered if video["published_at"] >= window_start
        )

        growth_trend = self._growth_trend(sample)

        return QualityMetrics(
            avg_views=avg_views,
            engagement_rate=engagement_rate,
            last_upload_date=last_upload_date,
            last_upload_days=last_upload_days,
            uploads_last_90_days=uploads_last_90_days,
            growth_trend=growth_trend,
        )

    def _average_views(self, sample: list[dict[str, Any]]) -> int | None:
        if not sample:
            return None
        total_views = sum(int(video["view_count"]) for video in sample)
        return round(total_views / len(sample))

    def _engagement_rate(self, avg_views: int | None, subscriber_count: int | None) -> float | None:
        if avg_views is None or not subscriber_count:
            return None
        return round(avg_views / subscriber_count * 100, 2)

    def _growth_trend(self, sample: list[dict[str, Any]]) -> GrowthTrend:
        # Fewer than 4 videos isn't enough of a signal to call a direction --
        # a 1-vs-1 or 2-vs-1 split is noise, not a trend.
        if len(sample) < 4:
            return GrowthTrend.UNKNOWN

        midpoint = len(sample) // 2
        recent_half = sample[:midpoint]
        older_half = sample[midpoint:]
        recent_avg = sum(video["view_count"] for video in recent_half) / len(recent_half)
        older_avg = sum(video["view_count"] for video in older_half) / len(older_half)

        if older_avg == 0:
            return GrowthTrend.GROWING if recent_avg > 0 else GrowthTrend.UNKNOWN

        ratio = recent_avg / older_avg
        if ratio >= self._settings.growth_trend_growth_ratio:
            return GrowthTrend.GROWING
        if ratio <= self._settings.growth_trend_decline_ratio:
            return GrowthTrend.DECLINING
        return GrowthTrend.STABLE
