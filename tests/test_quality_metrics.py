from datetime import UTC, datetime, timedelta

from config.settings import Settings
from models.creator import GrowthTrend
from services.quality_metrics import QualityMetricsService

NOW = datetime(2026, 7, 17, tzinfo=UTC)


def _video(days_ago: int, view_count: int, video_id: str | None = None) -> dict:
    return {
        "video_id": video_id or f"v-{days_ago}-{view_count}",
        "view_count": view_count,
        "published_at": NOW - timedelta(days=days_ago),
    }


def test_compute_returns_all_none_for_channel_with_no_videos() -> None:
    service = QualityMetricsService(Settings())

    metrics = service.compute([], subscriber_count=10_000, now=NOW)

    assert metrics.avg_views is None
    assert metrics.engagement_rate is None
    assert metrics.last_upload_date is None
    assert metrics.last_upload_days is None
    assert metrics.uploads_last_90_days == 0
    assert metrics.growth_trend == GrowthTrend.UNKNOWN


def test_avg_views_uses_configured_latest_videos_count() -> None:
    settings = Settings(creator_latest_videos_count=2)
    service = QualityMetricsService(settings)
    videos = [_video(1, 1000), _video(2, 2000), _video(3, 9000)]

    metrics = service.compute(videos, subscriber_count=10_000, now=NOW)

    # Only the 2 most recent videos (1000, 2000) are averaged -- the older
    # 9000-view video is excluded.
    assert metrics.avg_views == 1500


def test_engagement_rate_is_avg_views_over_subscribers_as_percent() -> None:
    service = QualityMetricsService(Settings(creator_latest_videos_count=1))

    metrics = service.compute([_video(1, 5000)], subscriber_count=10_000, now=NOW)

    assert metrics.engagement_rate == 50.0


def test_engagement_rate_is_none_without_subscriber_count() -> None:
    service = QualityMetricsService(Settings())

    metrics = service.compute([_video(1, 5000)], subscriber_count=None, now=NOW)

    assert metrics.engagement_rate is None


def test_engagement_rate_is_none_when_subscriber_count_is_zero() -> None:
    service = QualityMetricsService(Settings())

    metrics = service.compute([_video(1, 5000)], subscriber_count=0, now=NOW)

    assert metrics.engagement_rate is None


def test_last_upload_date_and_days_use_the_newest_video() -> None:
    service = QualityMetricsService(Settings())
    videos = [_video(30, 100), _video(5, 200)]

    metrics = service.compute(videos, subscriber_count=10_000, now=NOW)

    assert metrics.last_upload_date == NOW - timedelta(days=5)
    assert metrics.last_upload_days == 5


def test_uploads_last_90_days_counts_the_full_fetched_pool_not_just_the_sample() -> None:
    settings = Settings(creator_latest_videos_count=2, creator_upload_frequency_window_days=90)
    service = QualityMetricsService(settings)
    videos = [_video(10, 100), _video(20, 100), _video(30, 100), _video(200, 100)]

    metrics = service.compute(videos, subscriber_count=10_000, now=NOW)

    # 3 videos are within the 90-day window; the 200-day-old one is not --
    # even though only 2 videos feed the avg_views sample.
    assert metrics.uploads_last_90_days == 3


def test_growth_trend_is_unknown_with_fewer_than_four_videos() -> None:
    service = QualityMetricsService(Settings())
    videos = [_video(1, 100), _video(2, 100), _video(3, 100)]

    metrics = service.compute(videos, subscriber_count=10_000, now=NOW)

    assert metrics.growth_trend == GrowthTrend.UNKNOWN


def test_growth_trend_is_growing_when_recent_views_far_exceed_older_views() -> None:
    settings = Settings(growth_trend_growth_ratio=1.2, growth_trend_decline_ratio=0.8)
    service = QualityMetricsService(settings)
    videos = [_video(1, 10_000), _video(2, 10_000), _video(30, 1_000), _video(31, 1_000)]

    metrics = service.compute(videos, subscriber_count=100_000, now=NOW)

    assert metrics.growth_trend == GrowthTrend.GROWING


def test_growth_trend_is_declining_when_recent_views_far_below_older_views() -> None:
    settings = Settings(growth_trend_growth_ratio=1.2, growth_trend_decline_ratio=0.8)
    service = QualityMetricsService(settings)
    videos = [_video(1, 1_000), _video(2, 1_000), _video(30, 10_000), _video(31, 10_000)]

    metrics = service.compute(videos, subscriber_count=100_000, now=NOW)

    assert metrics.growth_trend == GrowthTrend.DECLINING


def test_growth_trend_is_stable_when_views_are_roughly_flat() -> None:
    settings = Settings(growth_trend_growth_ratio=1.2, growth_trend_decline_ratio=0.8)
    service = QualityMetricsService(settings)
    videos = [_video(1, 5_000), _video(2, 5_100), _video(30, 5_000), _video(31, 4_900)]

    metrics = service.compute(videos, subscriber_count=100_000, now=NOW)

    assert metrics.growth_trend == GrowthTrend.STABLE


def test_compute_sorts_videos_regardless_of_input_order() -> None:
    service = QualityMetricsService(Settings(creator_latest_videos_count=1))
    videos = [_video(30, 100), _video(1, 999)]  # oldest passed first

    metrics = service.compute(videos, subscriber_count=10_000, now=NOW)

    assert metrics.avg_views == 999
    assert metrics.last_upload_days == 1
