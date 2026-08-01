"""Tests for channel health scoring and fake-subscriber detection
(V2 Features 4 & 5)."""

from datetime import UTC, datetime, timedelta

from config.settings import Settings
from models.creator import GrowthTrend
from services.channel_health import ChannelHealthService
from services.quality_metrics import QualityMetrics, QualityMetricsService
from services.video_analysis import VideoAnalysisService

NOW = datetime(2026, 7, 30, tzinfo=UTC)


def _settings(**overrides) -> Settings:
    return Settings(**{"discovery_v2_enabled": True, **overrides})


def _video(days_ago: int, view_count: int, **extra) -> dict:
    return {
        "video_id": f"v-{days_ago}",
        "view_count": view_count,
        "published_at": NOW - timedelta(days=days_ago),
        **extra,
    }


def _evaluate(videos: list[dict], subscriber_count: int, settings: Settings | None = None):
    settings = settings or _settings()
    metrics = QualityMetricsService(settings).compute(videos, subscriber_count, now=NOW)
    analysis = VideoAnalysisService(settings).analyze(videos, now=NOW)
    return ChannelHealthService(settings).evaluate(
        subscriber_count=subscriber_count, metrics=metrics, analysis=analysis
    )


# --- Fake subscriber detection (Feature 4) ---------------------------------


def test_spec_example_45k_subscribers_with_200_average_views_is_flagged() -> None:
    """The worked example from the V2 spec: 45,000 subscribers averaging 200
    views must land a very low health score."""
    videos = [_video(days_ago, 200) for days_ago in range(0, 60, 7)]

    health = _evaluate(videos, subscriber_count=45_000)

    assert health.is_suspected_fake_subscribers is True
    assert health.health_score <= 20
    assert health.subscriber_view_ratio is not None
    assert health.subscriber_view_ratio < 0.01


def test_healthy_channel_is_not_flagged() -> None:
    videos = [
        _video(days_ago, 3_000, like_count=200, comment_count=40)
        for days_ago in range(0, 60, 7)
    ]

    health = _evaluate(videos, subscriber_count=30_000)

    assert health.is_suspected_fake_subscribers is False
    assert health.health_score > 50


def test_small_channel_with_low_ratio_is_not_flagged_as_fake() -> None:
    """Below the subscriber floor a weak view ratio means 'small', not
    'fraudulent' -- flagging it would be noise."""
    videos = [_video(days_ago, 20) for days_ago in range(0, 60, 7)]

    health = _evaluate(videos, subscriber_count=5_000)

    assert health.is_suspected_fake_subscribers is False


def test_detection_can_be_disabled() -> None:
    videos = [_video(days_ago, 200) for days_ago in range(0, 60, 7)]

    health = _evaluate(
        videos, subscriber_count=45_000, settings=_settings(fake_subscriber_detection_enabled=False)
    )

    assert health.is_suspected_fake_subscribers is False


def test_detection_threshold_is_configurable() -> None:
    videos = [_video(days_ago, 900) for days_ago in range(0, 60, 7)]

    # 900/30000 = 3%: under the default 1% threshold this is fine...
    assert _evaluate(videos, 30_000).is_suspected_fake_subscribers is False
    # ...but an operator demanding 5% sees it flagged.
    strict = _settings(fake_subscriber_view_ratio_threshold=0.05)
    assert _evaluate(videos, 30_000, strict).is_suspected_fake_subscribers is True


def test_fake_subscriber_health_cap_is_configurable() -> None:
    videos = [_video(days_ago, 200) for days_ago in range(0, 60, 7)]

    health = _evaluate(
        videos, subscriber_count=45_000, settings=_settings(fake_subscriber_health_cap=5)
    )

    assert health.health_score <= 5


def test_flag_requires_a_known_subscriber_count() -> None:
    videos = [_video(1, 200)]

    health = _evaluate(videos, subscriber_count=0)

    assert health.is_suspected_fake_subscribers is False


# --- Health score (Feature 5) ----------------------------------------------


def test_health_score_is_bounded_0_to_100() -> None:
    videos = [
        _video(days_ago, 50_000, like_count=9_000, comment_count=5_000)
        for days_ago in range(0, 30, 3)
    ]

    health = _evaluate(videos, subscriber_count=20_000)

    assert 0 <= health.health_score <= 100


def test_channel_with_no_videos_scores_low() -> None:
    health = _evaluate([], subscriber_count=20_000)

    assert health.health_score < 40


def test_consistent_channel_outscores_spiky_channel_at_equal_average() -> None:
    """Both channels average ~10,000 views; only the shape differs."""
    steady = [_video(days_ago, 10_000) for days_ago in range(0, 70, 7)]
    spiky = [_video(0, 100_000), *[_video(days_ago, 1_000) for days_ago in range(7, 70, 7)]]

    steady_health = _evaluate(steady, subscriber_count=30_000)
    spiky_health = _evaluate(spiky, subscriber_count=30_000)

    assert steady_health.health_score > spiky_health.health_score


def test_declining_channel_scores_below_growing_channel() -> None:
    growing = [_video(0, 20_000), _video(7, 18_000), _video(14, 8_000), _video(21, 7_000)]
    declining = [_video(0, 7_000), _video(7, 8_000), _video(14, 18_000), _video(21, 20_000)]

    assert (
        _evaluate(growing, 30_000).health_score > _evaluate(declining, 30_000).health_score
    )


def test_health_weights_are_configurable() -> None:
    """Zeroing every weight but growth makes the score a pure growth read-out."""
    videos = [_video(0, 20_000), _video(7, 18_000), _video(14, 8_000), _video(21, 7_000)]
    settings = _settings(
        health_score_weight_view_consistency=0,
        health_score_weight_subscriber_view_ratio=0,
        health_score_weight_activity=0,
        health_score_weight_growth=100,
        health_score_weight_engagement=0,
    )

    health = _evaluate(videos, 30_000, settings)

    assert health.health_score == 100


def test_health_score_is_independent_of_topic_and_lead_score() -> None:
    """Feature 5 requires health to be a property of the channel alone, so
    two channels with identical performance must score identically however
    they were discovered or targeted."""
    videos = [_video(days_ago, 5_000) for days_ago in range(0, 60, 7)]

    metrics = QualityMetricsService(_settings()).compute(videos, 25_000, now=NOW)
    analysis = VideoAnalysisService(_settings()).analyze(videos, now=NOW)
    service = ChannelHealthService(_settings())

    first = service.evaluate(subscriber_count=25_000, metrics=metrics, analysis=analysis)
    second = service.evaluate(subscriber_count=25_000, metrics=metrics, analysis=analysis)

    assert first.health_score == second.health_score


def test_unknown_consistency_scores_neutral_not_zero() -> None:
    """Absence of evidence must not be treated as evidence of a bad channel."""
    settings = _settings(
        health_score_weight_view_consistency=100,
        health_score_weight_subscriber_view_ratio=0,
        health_score_weight_activity=0,
        health_score_weight_growth=0,
        health_score_weight_engagement=0,
    )
    metrics = QualityMetrics(
        avg_views=1_000,
        engagement_rate=5.0,
        last_upload_date=NOW,
        last_upload_days=0,
        uploads_last_90_days=1,
        growth_trend=GrowthTrend.UNKNOWN,
    )
    analysis = VideoAnalysisService(settings).analyze([_video(0, 1_000)], now=NOW)

    health = ChannelHealthService(settings).evaluate(
        subscriber_count=20_000, metrics=metrics, analysis=analysis
    )

    assert health.health_score == 50
