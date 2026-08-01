"""Quality filtering and lead scoring for discovered channels.

``QualityFilterService`` decides whether a channel's computed
``QualityMetrics`` clear the configured quality bar; ``LeadScoringService``
turns the same metrics into a single 0-100 lead score. Both read every
threshold/weight from ``Settings`` -- nothing here is hard-coded.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from config.settings import Settings
from models.creator import GrowthTrend
from services.quality_metrics import QualityMetrics

_GROWTH_TREND_SCORE_SETTINGS = {
    GrowthTrend.GROWING: "lead_score_growth_trend_growing_score",
    GrowthTrend.STABLE: "lead_score_growth_trend_stable_score",
    GrowthTrend.DECLINING: "lead_score_growth_trend_declining_score",
    GrowthTrend.UNKNOWN: "lead_score_growth_trend_unknown_score",
}


@dataclass(frozen=True)
class FilterResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)


class QualityFilterService:
    """Applies the metrics-based quality filters (avg views, engagement,
    recency, upload frequency, total video count). Subscriber range and
    country are filtered earlier, in ``YouTubeDiscoveryService._format_channel``,
    so they are intentionally not repeated here.

    Every threshold follows a "<= 0 disables this filter" convention.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def evaluate(self, *, video_count: int | None, metrics: QualityMetrics) -> FilterResult:
        reasons: list[str] = []
        settings = self._settings

        if settings.min_average_views > 0:
            if metrics.avg_views is None or metrics.avg_views < settings.min_average_views:
                reasons.append("avg_views_below_minimum")

        if settings.min_engagement_rate > 0:
            if (
                metrics.engagement_rate is None
                or metrics.engagement_rate < settings.min_engagement_rate
            ):
                reasons.append("engagement_rate_below_minimum")

        if settings.max_last_upload_days > 0:
            if (
                metrics.last_upload_days is None
                or metrics.last_upload_days > settings.max_last_upload_days
            ):
                reasons.append("inactive_channel")

        if settings.min_uploads_last_90_days > 0:
            if metrics.uploads_last_90_days < settings.min_uploads_last_90_days:
                reasons.append("upload_frequency_below_minimum")

        if settings.min_total_video_count > 0:
            if video_count is None or video_count < settings.min_total_video_count:
                reasons.append("video_count_below_minimum")

        return FilterResult(passed=not reasons, reasons=reasons)


class LeadScoringService:
    """Computes a weighted 0-100 lead score from a channel's stats and
    ``QualityMetrics``. Each component is normalized to 0-100 before being
    weighted, so the configured weights (default: sum to 100) determine each
    component's contribution directly.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def score(
        self,
        *,
        subscriber_count: int | None,
        video_count: int | None,
        metrics: QualityMetrics,
    ) -> int:
        settings = self._settings
        components = {
            "subscriber_quality": (
                self._subscriber_quality_score(subscriber_count),
                settings.lead_score_weight_subscriber_quality,
            ),
            "average_views": (
                self._scale(metrics.avg_views, settings.min_average_views),
                settings.lead_score_weight_average_views,
            ),
            "engagement": (
                self._scale(metrics.engagement_rate, settings.min_engagement_rate),
                settings.lead_score_weight_engagement,
            ),
            "recent_upload": (
                self._recent_upload_score(metrics.last_upload_days),
                settings.lead_score_weight_recent_upload,
            ),
            "upload_frequency": (
                self._scale(metrics.uploads_last_90_days, settings.min_uploads_last_90_days),
                settings.lead_score_weight_upload_frequency,
            ),
            "growth_trend": (
                self._growth_trend_score(metrics.growth_trend),
                settings.lead_score_weight_growth_trend,
            ),
            "video_count": (
                self._scale(video_count, settings.min_total_video_count),
                settings.lead_score_weight_video_count,
            ),
        }

        total_weight = sum(weight for _, weight in components.values())
        if total_weight <= 0:
            return 0

        weighted_sum = sum(
            component_score * weight for component_score, weight in components.values()
        )
        return round(max(0.0, min(100.0, weighted_sum / total_weight)))

    def _scale(self, value: float | int | None, floor_threshold: float) -> float:
        """Normalizes ``value`` to 0-100, reaching 100 at
        ``floor_threshold * lead_score_target_multiplier``. A non-positive
        ``floor_threshold`` (filter disabled) falls back to a baseline of 1
        so the scale stays meaningful instead of dividing by zero."""
        if value is None:
            return 0.0
        baseline = floor_threshold if floor_threshold > 0 else 1
        target = baseline * self._settings.lead_score_target_multiplier
        if target <= 0:
            return 100.0 if value > 0 else 0.0
        return max(0.0, min(100.0, value / target * 100))

    def _subscriber_quality_score(self, subscriber_count: int | None) -> float:
        if subscriber_count is None:
            return 0.0
        low = self._settings.creator_min_subscribers
        high = self._settings.creator_max_subscribers
        if high <= low:
            return 100.0
        return max(0.0, min(100.0, (subscriber_count - low) / (high - low) * 100))

    def _recent_upload_score(self, last_upload_days: int | None) -> float:
        if last_upload_days is None:
            return 0.0
        max_days = self._settings.max_last_upload_days
        if max_days <= 0:
            return 100.0 if last_upload_days <= 0 else 0.0
        return max(0.0, min(100.0, (1 - last_upload_days / max_days) * 100))

    def _growth_trend_score(self, growth_trend: GrowthTrend | None) -> float:
        trend = growth_trend or GrowthTrend.UNKNOWN
        setting_name = _GROWTH_TREND_SCORE_SETTINGS[trend]
        return float(getattr(self._settings, setting_name))
