"""V2 lead scoring and V2 quality gates (Features 10, 11, 12, 5).

V1's lead score leaned heavily on engagement (25 of 100 points) and average
views (another 25), which made it easy for a channel with a bought audience
and one viral video to score well. V2 rebalances onto the composite
dimensions built in this release -- health, authority, growth, activity,
engagement and topic match -- so the score reflects whether the creator is
genuinely a good partner rather than whether one metric happened to spike.

Nothing here replaces ``LeadScoringService``/``QualityFilterService``: those
remain the V1 implementation and stay in use whenever V2 is off. This module
is additive, selected at runtime by ``Settings.v2_lead_score_active``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from config.settings import Settings
from models.creator import GrowthTrend
from services.channel_health import ChannelHealth
from services.creator_authority import CreatorAuthority
from services.quality_metrics import QualityMetrics
from services.video_analysis import CreatorFreshness

_GROWTH_TREND_SCORE = {
    GrowthTrend.GROWING: 100.0,
    GrowthTrend.STABLE: 60.0,
    GrowthTrend.DECLINING: 20.0,
    GrowthTrend.UNKNOWN: 50.0,
}


@dataclass(frozen=True)
class V2FilterResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)


class QuickScreenService:
    """Cheap pre-filter for pipeline optimization (V2 Feature 12).

    Runs on the ``channels.list`` response alone -- data the pipeline has
    already paid for -- and rejects hopeless channels *before* the two extra
    quota units per channel that deep video analysis costs, and long before
    any email-enrichment network I/O.

    Deliberately conservative: it only rejects channels that cannot plausibly
    pass the real filters afterwards, because a false reject here is a lost
    lead that never gets a second look. Follows the project-wide "0 disables
    this check" convention.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def screen(
        self,
        *,
        video_count: int | None,
        total_view_count: int | None,
    ) -> V2FilterResult:
        settings = self._settings
        if not settings.quick_screen_enabled:
            return V2FilterResult(passed=True)

        reasons: list[str] = []

        if settings.quick_screen_min_video_count > 0:
            if video_count is None or video_count < settings.quick_screen_min_video_count:
                reasons.append("quick_screen_video_count_too_low")

        if settings.quick_screen_min_lifetime_avg_views > 0 and video_count:
            lifetime_avg = (total_view_count or 0) / video_count
            if lifetime_avg < settings.quick_screen_min_lifetime_avg_views:
                reasons.append("quick_screen_lifetime_avg_views_too_low")

        return V2FilterResult(passed=not reasons, reasons=reasons)


class HealthFilterService:
    """Applies the V2 health-score and topic-match gates (Features 5 and 11).

    Both thresholds default to 0 (disabled), so switching V2 on never starts
    rejecting channels that V1 would have kept until an operator explicitly
    raises a threshold.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def evaluate(
        self,
        *,
        health: ChannelHealth,
        topic_match_score: float | None,
    ) -> V2FilterResult:
        settings = self._settings
        reasons: list[str] = []

        if settings.min_health_score > 0 and health.health_score < settings.min_health_score:
            reasons.append("health_score_below_minimum")

        # ``None`` means no desired topic is configured -- not applicable, so
        # it must never be treated as a zero match.
        if settings.min_topic_match_score > 0 and topic_match_score is not None:
            if topic_match_score < settings.min_topic_match_score:
                reasons.append("topic_match_below_minimum")

        return V2FilterResult(passed=not reasons, reasons=reasons)


class LeadScoringServiceV2:
    """Weighted 0-100 lead score over the V2 scoring dimensions (Feature 10)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def score(
        self,
        *,
        metrics: QualityMetrics,
        health: ChannelHealth,
        authority: CreatorAuthority,
        freshness: CreatorFreshness,
        topic_match_score: float | None,
    ) -> int:
        settings = self._settings

        components: dict[str, tuple[float, int]] = {
            "health": (float(health.health_score), settings.lead_score_v2_weight_health),
            "authority": (
                float(authority.authority_score),
                settings.lead_score_v2_weight_authority,
            ),
            "growth": (
                _GROWTH_TREND_SCORE[metrics.growth_trend or GrowthTrend.UNKNOWN],
                settings.lead_score_v2_weight_growth,
            ),
            "activity": (float(freshness.freshness_score), settings.lead_score_v2_weight_activity),
            "engagement": (
                self._engagement_score(metrics.engagement_rate),
                settings.lead_score_v2_weight_engagement,
            ),
        }

        # Topic match only participates when a desired topic is configured.
        # Otherwise its weight is dropped entirely rather than scored as zero,
        # so turning targeting off does not depress every creator's score.
        if topic_match_score is not None:
            components["topic_match"] = (
                max(0.0, min(100.0, topic_match_score)),
                settings.lead_score_v2_weight_topic_match,
            )

        total_weight = sum(weight for _, weight in components.values())
        if total_weight <= 0:
            return 0

        weighted = sum(value * weight for value, weight in components.values()) / total_weight
        return round(max(0.0, min(100.0, weighted)))

    def _engagement_score(self, engagement_rate: float | None) -> float:
        if engagement_rate is None:
            return 0.0
        target = self._settings.min_engagement_rate * self._settings.lead_score_target_multiplier
        if target <= 0:
            return 100.0 if engagement_rate > 0 else 0.0
        return max(0.0, min(100.0, engagement_rate / target * 100))
