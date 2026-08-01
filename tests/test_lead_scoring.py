from dataclasses import replace

from config.settings import Settings
from models.creator import GrowthTrend
from services.lead_scoring import LeadScoringService, QualityFilterService
from services.quality_metrics import QualityMetrics

GOOD_METRICS = QualityMetrics(
    avg_views=5000,
    engagement_rate=10.0,
    last_upload_date=None,
    last_upload_days=1,
    uploads_last_90_days=5,
    growth_trend=GrowthTrend.GROWING,
)


def _settings(**overrides) -> Settings:
    base = {
        "min_average_views": 500,
        "min_engagement_rate": 1.0,
        "max_last_upload_days": 90,
        "min_uploads_last_90_days": 1,
        "min_total_video_count": 5,
    }
    base.update(overrides)
    return Settings(**base)


# --- QualityFilterService --------------------------------------------------


def test_filter_passes_when_all_metrics_clear_the_configured_thresholds() -> None:
    filter_service = QualityFilterService(_settings())

    result = filter_service.evaluate(video_count=50, metrics=GOOD_METRICS)

    assert result.passed is True
    assert result.reasons == []


def test_filter_rejects_low_average_views() -> None:
    filter_service = QualityFilterService(_settings())
    metrics = replace(GOOD_METRICS, avg_views=10)

    result = filter_service.evaluate(video_count=50, metrics=metrics)

    assert result.passed is False
    assert "avg_views_below_minimum" in result.reasons


def test_filter_rejects_low_engagement_rate() -> None:
    filter_service = QualityFilterService(_settings())
    metrics = replace(GOOD_METRICS, engagement_rate=0.1)

    result = filter_service.evaluate(video_count=50, metrics=metrics)

    assert "engagement_rate_below_minimum" in result.reasons


def test_filter_rejects_inactive_channel() -> None:
    filter_service = QualityFilterService(_settings())
    metrics = replace(GOOD_METRICS, last_upload_days=400)

    result = filter_service.evaluate(video_count=50, metrics=metrics)

    assert "inactive_channel" in result.reasons


def test_filter_rejects_channel_with_no_uploads_at_all() -> None:
    filter_service = QualityFilterService(_settings())
    metrics = replace(GOOD_METRICS, last_upload_days=None)

    result = filter_service.evaluate(video_count=50, metrics=metrics)

    assert "inactive_channel" in result.reasons


def test_filter_rejects_low_upload_frequency() -> None:
    filter_service = QualityFilterService(_settings())
    metrics = replace(GOOD_METRICS, uploads_last_90_days=0)

    result = filter_service.evaluate(video_count=50, metrics=metrics)

    assert "upload_frequency_below_minimum" in result.reasons


def test_filter_rejects_low_video_count() -> None:
    filter_service = QualityFilterService(_settings())

    result = filter_service.evaluate(video_count=1, metrics=GOOD_METRICS)

    assert "video_count_below_minimum" in result.reasons


def test_filter_accumulates_multiple_reasons() -> None:
    filter_service = QualityFilterService(_settings())
    metrics = replace(GOOD_METRICS, avg_views=1, engagement_rate=0.0)

    result = filter_service.evaluate(video_count=1, metrics=metrics)

    assert set(result.reasons) == {
        "avg_views_below_minimum",
        "engagement_rate_below_minimum",
        "video_count_below_minimum",
    }


def test_zero_threshold_disables_that_filter() -> None:
    filter_service = QualityFilterService(_settings(min_average_views=0))
    metrics = replace(GOOD_METRICS, avg_views=None)

    result = filter_service.evaluate(video_count=50, metrics=metrics)

    assert result.passed is True


# --- LeadScoringService ------------------------------------------------


def test_score_is_high_for_a_channel_that_clears_every_threshold_comfortably() -> None:
    scoring = LeadScoringService(
        _settings(
            lead_score_target_multiplier=1.0,
            creator_min_subscribers=5_000,
            creator_max_subscribers=40_000,
        )
    )
    metrics = QualityMetrics(
        avg_views=10_000,
        engagement_rate=20.0,
        last_upload_date=None,
        last_upload_days=0,
        uploads_last_90_days=10,
        growth_trend=GrowthTrend.GROWING,
    )

    # subscriber_count at the top of the configured band gives the
    # subscriber-quality component full marks too, so every component maxes
    # out at 100 and the weighted total is exactly 100.
    score = scoring.score(subscriber_count=40_000, video_count=100, metrics=metrics)

    assert score == 100


def test_score_is_zero_for_a_channel_with_no_signal_at_all() -> None:
    scoring = LeadScoringService(_settings())
    metrics = QualityMetrics(
        avg_views=None,
        engagement_rate=None,
        last_upload_date=None,
        last_upload_days=None,
        uploads_last_90_days=0,
        growth_trend=None,
    )

    score = scoring.score(subscriber_count=None, video_count=None, metrics=metrics)

    # growth_trend=None maps to UNKNOWN, which still contributes its
    # configured (non-zero) neutral score, so this isn't a hard 0.
    assert 0 <= score < 30


def test_score_stays_within_0_and_100_bounds() -> None:
    scoring = LeadScoringService(_settings())
    huge_metrics = QualityMetrics(
        avg_views=10_000_000,
        engagement_rate=5000.0,
        last_upload_date=None,
        last_upload_days=0,
        uploads_last_90_days=1000,
        growth_trend=GrowthTrend.GROWING,
    )

    score = scoring.score(subscriber_count=1_000_000, video_count=100_000, metrics=huge_metrics)

    assert 0 <= score <= 100


def test_score_rewards_growing_over_declining_trend() -> None:
    scoring = LeadScoringService(_settings())
    growing = replace(GOOD_METRICS, growth_trend=GrowthTrend.GROWING)
    declining = replace(GOOD_METRICS, growth_trend=GrowthTrend.DECLINING)

    growing_score = scoring.score(subscriber_count=10_000, video_count=50, metrics=growing)
    declining_score = scoring.score(subscriber_count=10_000, video_count=50, metrics=declining)

    assert growing_score > declining_score


def test_configured_weights_change_the_outcome() -> None:
    metrics = QualityMetrics(
        avg_views=None,
        engagement_rate=None,
        last_upload_date=None,
        last_upload_days=None,
        uploads_last_90_days=0,
        growth_trend=GrowthTrend.GROWING,
    )

    default_scoring = LeadScoringService(_settings())
    growth_heavy_scoring = LeadScoringService(
        _settings(
            lead_score_weight_subscriber_quality=0,
            lead_score_weight_average_views=0,
            lead_score_weight_engagement=0,
            lead_score_weight_recent_upload=0,
            lead_score_weight_upload_frequency=0,
            lead_score_weight_growth_trend=100,
            lead_score_weight_video_count=0,
        )
    )

    default_score = default_scoring.score(subscriber_count=None, video_count=None, metrics=metrics)
    growth_heavy_score = growth_heavy_scoring.score(
        subscriber_count=None, video_count=None, metrics=metrics
    )

    assert growth_heavy_score > default_score
    expected = growth_heavy_scoring._settings.lead_score_growth_trend_growing_score
    assert growth_heavy_score == expected
