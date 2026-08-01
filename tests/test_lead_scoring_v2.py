"""Tests for V2 lead scoring, the quick screen and the V2 quality gates
(Features 10, 11, 12 and 5)."""

from datetime import UTC, datetime

from config.settings import Settings
from models.creator import GrowthTrend
from services.channel_health import ChannelHealth
from services.creator_authority import CreatorAuthority
from services.lead_scoring_v2 import (
    HealthFilterService,
    LeadScoringServiceV2,
    QuickScreenService,
)
from services.quality_metrics import QualityMetrics
from services.video_analysis import CreatorFreshness

NOW = datetime(2026, 7, 30, tzinfo=UTC)


def _settings(**overrides) -> Settings:
    return Settings(**{"discovery_v2_enabled": True, **overrides})


def _metrics(engagement_rate: float = 5.0, growth: GrowthTrend = GrowthTrend.STABLE):
    return QualityMetrics(
        avg_views=10_000,
        engagement_rate=engagement_rate,
        last_upload_date=NOW,
        last_upload_days=2,
        uploads_last_90_days=12,
        growth_trend=growth,
    )


def _health(score: int = 70, fake: bool = False):
    return ChannelHealth(
        health_score=score,
        subscriber_view_ratio=0.1,
        is_suspected_fake_subscribers=fake,
        components={},
    )


def _authority(score: int = 60):
    return CreatorAuthority(
        channel_age_years=5.0, avg_views_lifetime=9_000, view_stability=0.9, authority_score=score
    )


def _freshness(score: int = 80):
    return CreatorFreshness(
        days_since_upload=2,
        uploads_last_30_days=4,
        uploads_last_90_days=12,
        uploads_last_365_days=48,
        posting_consistency=0.9,
        freshness_score=score,
    )


def _score(settings: Settings | None = None, topic_match_score: float | None = None, **overrides):
    kwargs = {
        "metrics": _metrics(),
        "health": _health(),
        "authority": _authority(),
        "freshness": _freshness(),
        "topic_match_score": topic_match_score,
    }
    kwargs.update(overrides)
    return LeadScoringServiceV2(settings or _settings()).score(**kwargs)


# --- Quick screen (Feature 12) ---------------------------------------------


def test_quick_screen_rejects_a_channel_with_too_few_videos() -> None:
    result = QuickScreenService(_settings()).screen(video_count=1, total_view_count=50_000)

    assert result.passed is False
    assert "quick_screen_video_count_too_low" in result.reasons


def test_quick_screen_rejects_a_channel_with_negligible_lifetime_views() -> None:
    result = QuickScreenService(_settings()).screen(video_count=100, total_view_count=500)

    assert result.passed is False
    assert "quick_screen_lifetime_avg_views_too_low" in result.reasons


def test_quick_screen_passes_a_plausible_channel() -> None:
    result = QuickScreenService(_settings()).screen(video_count=200, total_view_count=2_000_000)

    assert result.passed is True
    assert result.reasons == []


def test_quick_screen_can_be_disabled() -> None:
    result = QuickScreenService(_settings(quick_screen_enabled=False)).screen(
        video_count=0, total_view_count=0
    )

    assert result.passed is True


def test_quick_screen_thresholds_follow_the_zero_disables_convention() -> None:
    settings = _settings(quick_screen_min_video_count=0, quick_screen_min_lifetime_avg_views=0)

    result = QuickScreenService(settings).screen(video_count=1, total_view_count=1)

    assert result.passed is True


def test_quick_screen_handles_unknown_counts() -> None:
    result = QuickScreenService(_settings()).screen(video_count=None, total_view_count=None)

    assert result.passed is False


# --- Health / topic gates (Features 5 and 11) ------------------------------


def test_health_gate_is_disabled_by_default() -> None:
    """Enabling V2 must not start rejecting channels V1 would have kept."""
    result = HealthFilterService(_settings()).evaluate(
        health=_health(score=1), topic_match_score=0.0
    )

    assert result.passed is True


def test_health_gate_rejects_below_the_configured_minimum() -> None:
    result = HealthFilterService(_settings(min_health_score=50)).evaluate(
        health=_health(score=20), topic_match_score=None
    )

    assert result.passed is False
    assert "health_score_below_minimum" in result.reasons


def test_topic_gate_rejects_an_off_topic_creator() -> None:
    result = HealthFilterService(_settings(min_topic_match_score=40)).evaluate(
        health=_health(), topic_match_score=5.0
    )

    assert result.passed is False
    assert "topic_match_below_minimum" in result.reasons


def test_topic_gate_ignores_creators_when_no_desired_topic_is_set() -> None:
    """A None match score means 'not applicable' and must never reject."""
    result = HealthFilterService(_settings(min_topic_match_score=90)).evaluate(
        health=_health(), topic_match_score=None
    )

    assert result.passed is True


# --- V2 lead score (Feature 10) --------------------------------------------


def test_score_is_bounded_0_to_100() -> None:
    assert 0 <= _score() <= 100
    assert (
        _score(health=_health(100), authority=_authority(100), freshness=_freshness(100)) <= 100
    )


def test_score_rises_with_health() -> None:
    assert _score(health=_health(90)) > _score(health=_health(20))


def test_score_rises_with_authority() -> None:
    assert _score(authority=_authority(95)) > _score(authority=_authority(5))


def test_score_rises_with_activity() -> None:
    assert _score(freshness=_freshness(95)) > _score(freshness=_freshness(5))


def test_growing_channel_outscores_declining_channel() -> None:
    growing = _score(metrics=_metrics(growth=GrowthTrend.GROWING))
    declining = _score(metrics=_metrics(growth=GrowthTrend.DECLINING))

    assert growing > declining


def test_topic_match_lifts_an_on_topic_creator() -> None:
    """Feature 11: two otherwise identical creators must be separated by how
    well they actually match the desired topic."""
    assert _score(topic_match_score=100.0) > _score(topic_match_score=0.0)


def test_topic_match_weight_is_dropped_when_not_applicable() -> None:
    """With no desired topic the score must not be dragged down as if the
    creator scored zero on topic match."""
    not_applicable = _score(topic_match_score=None)
    zero_match = _score(topic_match_score=0.0)

    assert not_applicable > zero_match


def test_v2_score_is_not_dominated_by_engagement() -> None:
    """The V1 complaint: engagement alone could carry a weak channel. Under
    V2 a channel that is only good at engagement must not outscore one that
    is strong across health, authority and activity."""
    engagement_only = _score(
        metrics=_metrics(engagement_rate=100.0),
        health=_health(20),
        authority=_authority(10),
        freshness=_freshness(10),
    )
    well_rounded = _score(
        metrics=_metrics(engagement_rate=1.0),
        health=_health(85),
        authority=_authority(80),
        freshness=_freshness(85),
    )

    assert well_rounded > engagement_only


def test_weights_are_configurable() -> None:
    """Zeroing every weight but health makes the score a pure health read-out."""
    settings = _settings(
        lead_score_v2_weight_health=100,
        lead_score_v2_weight_authority=0,
        lead_score_v2_weight_growth=0,
        lead_score_v2_weight_activity=0,
        lead_score_v2_weight_engagement=0,
        lead_score_v2_weight_topic_match=0,
    )

    assert _score(settings, health=_health(73)) == 73


def test_zero_total_weight_yields_zero_rather_than_dividing_by_zero() -> None:
    settings = _settings(
        lead_score_v2_weight_health=0,
        lead_score_v2_weight_authority=0,
        lead_score_v2_weight_growth=0,
        lead_score_v2_weight_activity=0,
        lead_score_v2_weight_engagement=0,
        lead_score_v2_weight_topic_match=0,
    )

    assert _score(settings) == 0
