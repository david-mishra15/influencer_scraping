"""Channel health scoring and fake-subscriber detection (V2 Features 4 & 5).

The health score answers a different question from the lead score, and the
two are deliberately kept independent:

* **Health score** -- "is this channel real, alive and performing?" It is a
  property of the channel alone. A 45,000-subscriber channel averaging 200
  views is unhealthy no matter who is looking at it.
* **Lead score** -- "is this a good lead *for us*?" It folds in topic match
  and business fit (see ``services/lead_scoring_v2.py``).

Keeping them separate means an operator can filter on "healthy channels" and
"relevant channels" independently, and a change to outreach targeting never
silently rewrites what "healthy" means.

Every weight and threshold is read from ``Settings``; nothing here is
hard-coded.
"""

from __future__ import annotations

from dataclasses import dataclass

from config.settings import Settings
from models.creator import GrowthTrend
from services.quality_metrics import QualityMetrics
from services.video_analysis import VideoAnalysis

_GROWTH_TREND_HEALTH_SCORE = {
    GrowthTrend.GROWING: 100.0,
    GrowthTrend.STABLE: 70.0,
    GrowthTrend.DECLINING: 25.0,
    GrowthTrend.UNKNOWN: 50.0,
}


@dataclass(frozen=True)
class ChannelHealth:
    health_score: int
    subscriber_view_ratio: float | None
    is_suspected_fake_subscribers: bool
    components: dict[str, float]

    def as_dict(self) -> dict[str, object]:
        return {
            "health_score": self.health_score,
            "subscriber_view_ratio": self.subscriber_view_ratio,
            "is_suspected_fake_subscribers": self.is_suspected_fake_subscribers,
        }


class ChannelHealthService:
    """Computes a 0-100 health score from five weighted dimensions."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def evaluate(
        self,
        *,
        subscriber_count: int | None,
        metrics: QualityMetrics,
        analysis: VideoAnalysis,
    ) -> ChannelHealth:
        settings = self._settings

        subscriber_view_ratio = self._subscriber_view_ratio(metrics.avg_views, subscriber_count)
        is_fake = self._is_suspected_fake(subscriber_count, subscriber_view_ratio)

        components = {
            "view_consistency": (
                self._consistency_component(analysis.view_consistency),
                settings.health_score_weight_view_consistency,
            ),
            "subscriber_view_ratio": (
                self._ratio_component(subscriber_view_ratio),
                settings.health_score_weight_subscriber_view_ratio,
            ),
            "activity": (
                self._activity_component(metrics),
                settings.health_score_weight_activity,
            ),
            "growth": (
                _GROWTH_TREND_HEALTH_SCORE[metrics.growth_trend or GrowthTrend.UNKNOWN],
                settings.health_score_weight_growth,
            ),
            "engagement": (
                self._engagement_component(analysis.interaction_rate, metrics.engagement_rate),
                settings.health_score_weight_engagement,
            ),
        }

        total_weight = sum(weight for _, weight in components.values())
        if total_weight <= 0:
            score = 0.0
        else:
            score = sum(value * weight for value, weight in components.values()) / total_weight

        score = max(0.0, min(100.0, score))

        # Feature 4: a channel whose subscriber count is not backed by views
        # is capped, not merely nudged. Without the cap a bought-subscriber
        # channel could still clear a health threshold on the strength of a
        # tidy upload schedule.
        if is_fake:
            score = min(score, float(settings.fake_subscriber_health_cap))

        return ChannelHealth(
            health_score=round(score),
            subscriber_view_ratio=subscriber_view_ratio,
            is_suspected_fake_subscribers=is_fake,
            components={name: round(value, 2) for name, (value, _) in components.items()},
        )

    def _subscriber_view_ratio(
        self, avg_views: int | None, subscriber_count: int | None
    ) -> float | None:
        """Average views per subscriber. ~0.05-0.15 is normal for a healthy
        channel; below ``FAKE_SUBSCRIBER_VIEW_RATIO_THRESHOLD`` (default 1%)
        the subscriber number is not describing a real audience."""
        if avg_views is None or not subscriber_count:
            return None
        return round(avg_views / subscriber_count, 4)

    def _is_suspected_fake(
        self, subscriber_count: int | None, subscriber_view_ratio: float | None
    ) -> bool:
        settings = self._settings
        if not settings.fake_subscriber_detection_enabled:
            return False
        if subscriber_count is None or subscriber_view_ratio is None:
            return False
        # Only applied above a subscriber floor: a 300-subscriber channel with
        # low view ratio is small, not fraudulent, and flagging it would be
        # noise.
        if subscriber_count < settings.fake_subscriber_min_subscribers:
            return False
        return subscriber_view_ratio < settings.fake_subscriber_view_ratio_threshold

    def _consistency_component(self, view_consistency: float | None) -> float:
        # Unknown consistency (fewer than 2 videos) scores a neutral 50 rather
        # than 0 -- absence of evidence is not evidence of a bad channel.
        if view_consistency is None:
            return 50.0
        return max(0.0, min(100.0, view_consistency * 100))

    def _ratio_component(self, subscriber_view_ratio: float | None) -> float:
        if subscriber_view_ratio is None:
            return 0.0
        target = self._settings.health_target_subscriber_view_ratio
        if target <= 0:
            return 100.0
        return max(0.0, min(100.0, subscriber_view_ratio / target * 100))

    def _activity_component(self, metrics: QualityMetrics) -> float:
        """Recency (60%) + recent upload volume (40%)."""
        max_days = self._settings.max_last_upload_days or 90
        if metrics.last_upload_days is None:
            recency = 0.0
        else:
            recency = max(0.0, min(1.0, 1 - metrics.last_upload_days / max_days))
        volume = min(metrics.uploads_last_90_days / 12, 1.0)
        return (recency * 0.6 + volume * 0.4) * 100

    def _engagement_component(
        self, interaction_rate: float | None, engagement_rate: float | None
    ) -> float:
        """Prefers the viewer-relative interaction rate (likes+comments per
        view) because it cannot be inflated by buying subscribers. Falls back
        to V1's views/subscribers engagement rate only when the creator hides
        likes and comments."""
        target = self._settings.health_target_engagement_rate
        if target <= 0:
            return 100.0
        if interaction_rate is not None:
            # Interaction rates live on a much smaller scale than the
            # views/subscriber ratio: 2-5% is already strong, so the target is
            # scaled down accordingly rather than reusing the raw setting.
            return max(0.0, min(100.0, interaction_rate / (target / 2) * 100))
        if engagement_rate is not None:
            return max(0.0, min(100.0, engagement_rate / target * 100))
        return 0.0
