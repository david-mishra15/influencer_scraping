"""Tests for deep video analysis (V2 Feature 3) and creator freshness
(V2 Feature 8)."""

from datetime import UTC, datetime, timedelta

from config.settings import Settings
from services.video_analysis import (
    CreatorFreshnessService,
    VideoAnalysisService,
)

NOW = datetime(2026, 7, 30, tzinfo=UTC)


def _video(days_ago: int, view_count: int, **extra) -> dict:
    return {
        "video_id": f"v-{days_ago}-{view_count}",
        "view_count": view_count,
        "published_at": NOW - timedelta(days=days_ago),
        **extra,
    }


def _settings(**overrides) -> Settings:
    return Settings(**{"discovery_v2_enabled": True, **overrides})


# --- Video analysis (Feature 3) --------------------------------------------


def test_empty_video_pool_yields_all_none() -> None:
    analysis = VideoAnalysisService(_settings()).analyze([], now=NOW)

    assert analysis.sample_size == 0
    assert analysis.median_views is None
    assert analysis.view_consistency is None
    assert analysis.upload_frequency_per_month is None
    assert analysis.interaction_rate is None


def test_median_views_is_robust_to_a_single_viral_video() -> None:
    """The headline reason median is tracked alongside mean: one 1M-view
    outlier drags the mean far above what the channel typically does."""
    videos = [_video(i, 1000) for i in range(1, 5)] + [_video(5, 1_000_000)]

    analysis = VideoAnalysisService(_settings()).analyze(videos, now=NOW)

    assert analysis.median_views == 1000


def test_view_consistency_is_high_for_steady_performance() -> None:
    videos = [_video(i, 10_000) for i in range(1, 6)]

    analysis = VideoAnalysisService(_settings()).analyze(videos, now=NOW)

    assert analysis.view_consistency == 1.0


def test_view_consistency_is_low_for_spiky_performance() -> None:
    videos = [_video(1, 500_000), *[_video(i, 500) for i in range(2, 6)]]

    analysis = VideoAnalysisService(_settings()).analyze(videos, now=NOW)

    assert analysis.view_consistency is not None
    assert analysis.view_consistency < 0.2


def test_view_consistency_is_unknown_for_a_single_video() -> None:
    """One video has no spread to measure -- reporting 1.0 would be a lie."""
    analysis = VideoAnalysisService(_settings()).analyze([_video(1, 5_000)], now=NOW)

    assert analysis.view_consistency is None


def test_upload_frequency_reflects_a_weekly_cadence() -> None:
    videos = [_video(days_ago, 1000) for days_ago in range(0, 84, 7)]

    analysis = VideoAnalysisService(_settings()).analyze(videos, now=NOW)

    assert analysis.upload_frequency_per_month is not None
    assert 3.5 <= analysis.upload_frequency_per_month <= 5.0


def test_upload_gaps_are_measured() -> None:
    videos = [_video(0, 100), _video(10, 100), _video(70, 100)]

    analysis = VideoAnalysisService(_settings()).analyze(videos, now=NOW)

    assert analysis.max_upload_gap_days == 60
    assert analysis.avg_upload_gap_days == 35.0


def test_interaction_rate_uses_likes_and_comments() -> None:
    videos = [_video(1, 1000, like_count=80, comment_count=20)]

    analysis = VideoAnalysisService(_settings()).analyze(videos, now=NOW)

    assert analysis.interaction_rate == 10.0


def test_interaction_rate_is_none_when_creator_hides_likes_and_comments() -> None:
    """Hidden counts mean 'not measurable', which must never be scored as
    'zero engagement'."""
    videos = [_video(1, 1000), _video(2, 2000)]

    analysis = VideoAnalysisService(_settings()).analyze(videos, now=NOW)

    assert analysis.interaction_rate is None


def test_analysis_respects_the_configured_sample_size() -> None:
    videos = [_video(1, 100), _video(2, 100), _video(3, 999_999)]

    analysis = VideoAnalysisService(_settings(video_analysis_sample_size=2)).analyze(
        videos, now=NOW
    )

    assert analysis.sample_size == 2
    assert analysis.median_views == 100


def test_analysis_sorts_unordered_input() -> None:
    """Uploads-playlist ordering is not a documented YouTube guarantee."""
    videos = [_video(30, 100), _video(1, 500), _video(10, 300)]

    analysis = VideoAnalysisService(_settings(video_analysis_sample_size=2)).analyze(
        videos, now=NOW
    )

    # The two newest are the 500- and 300-view videos.
    assert analysis.median_views == 400


# --- Creator freshness (Feature 8) -----------------------------------------


def test_freshness_counts_uploads_in_each_window() -> None:
    videos = [_video(5, 100), _video(20, 100), _video(60, 100), _video(200, 100), _video(500, 100)]

    freshness = CreatorFreshnessService(_settings()).compute(videos, now=NOW)

    assert freshness.days_since_upload == 5
    assert freshness.uploads_last_30_days == 2
    assert freshness.uploads_last_90_days == 3
    assert freshness.uploads_last_365_days == 4


def test_freshness_is_zero_for_a_channel_with_no_videos() -> None:
    freshness = CreatorFreshnessService(_settings()).compute([], now=NOW)

    assert freshness.days_since_upload is None
    assert freshness.freshness_score == 0
    assert freshness.posting_consistency is None


def test_posting_consistency_is_high_for_a_regular_schedule() -> None:
    videos = [_video(days_ago, 100) for days_ago in (0, 7, 14, 21, 28)]

    freshness = CreatorFreshnessService(_settings()).compute(videos, now=NOW)

    assert freshness.posting_consistency == 1.0


def test_posting_consistency_is_low_for_burst_then_silence() -> None:
    videos = [_video(days_ago, 100) for days_ago in (0, 1, 2, 300)]

    freshness = CreatorFreshnessService(_settings()).compute(videos, now=NOW)

    assert freshness.posting_consistency is not None
    assert freshness.posting_consistency < 0.3


def test_posting_consistency_needs_at_least_three_uploads() -> None:
    freshness = CreatorFreshnessService(_settings()).compute(
        [_video(0, 100), _video(7, 100)], now=NOW
    )

    assert freshness.posting_consistency is None


def test_freshness_score_rewards_an_active_regular_channel() -> None:
    active = [_video(days_ago, 1000) for days_ago in range(0, 90, 7)]

    freshness = CreatorFreshnessService(_settings()).compute(active, now=NOW)

    assert freshness.freshness_score >= 80


def test_freshness_score_punishes_an_abandoned_channel() -> None:
    abandoned = [_video(days_ago, 1000) for days_ago in (400, 430, 460)]

    freshness = CreatorFreshnessService(_settings()).compute(abandoned, now=NOW)

    assert freshness.freshness_score <= 20
