"""Tests for creator authority scoring (V2 Feature 9)."""

from datetime import UTC, datetime

from config.settings import Settings
from services.creator_authority import CreatorAuthorityService

NOW = datetime(2026, 7, 30, tzinfo=UTC)


def _settings(**overrides) -> Settings:
    return Settings(**{"discovery_v2_enabled": True, **overrides})


def _compute(service: CreatorAuthorityService | None = None, **overrides):
    service = service or CreatorAuthorityService(_settings())
    payload = {
        "published_at": "2020-01-01T00:00:00Z",
        "video_count": 200,
        "total_view_count": 5_000_000,
        "recent_avg_views": 25_000,
        "now": NOW,
    }
    payload.update(overrides)
    return service.compute(**payload)


def test_channel_age_is_computed_in_years() -> None:
    authority = _compute(published_at="2021-07-30T00:00:00Z")

    assert authority.channel_age_years is not None
    assert 4.9 <= authority.channel_age_years <= 5.1


def test_missing_published_at_yields_unknown_age() -> None:
    assert _compute(published_at=None).channel_age_years is None


def test_malformed_published_at_yields_unknown_age() -> None:
    assert _compute(published_at="not-a-date").channel_age_years is None


def test_lifetime_average_views_is_total_over_video_count() -> None:
    authority = _compute(total_view_count=1_000_000, video_count=100)

    assert authority.avg_views_lifetime == 10_000


def test_lifetime_average_is_none_without_videos() -> None:
    assert _compute(video_count=0).avg_views_lifetime is None


def test_view_stability_is_one_when_recent_matches_lifetime() -> None:
    authority = _compute(total_view_count=1_000_000, video_count=100, recent_avg_views=10_000)

    assert authority.view_stability == 1.0


def test_view_stability_penalises_underperformance() -> None:
    authority = _compute(total_view_count=1_000_000, video_count=100, recent_avg_views=2_000)

    assert authority.view_stability is not None
    assert authority.view_stability < 0.3


def test_view_stability_is_symmetric_for_spikes() -> None:
    """A 2x spike and a 0.5x slump are equally *unstable* -- growth is
    credited separately by growth_trend, so a viral video must not inflate two
    scoring dimensions at once."""
    doubled = _compute(total_view_count=1_000_000, video_count=100, recent_avg_views=20_000)
    halved = _compute(total_view_count=1_000_000, video_count=100, recent_avg_views=5_000)

    assert doubled.view_stability == halved.view_stability


def test_established_channel_outscores_a_new_one() -> None:
    established = _compute(
        published_at="2016-01-01T00:00:00Z", video_count=800, total_view_count=20_000_000
    )
    new = _compute(
        published_at="2026-01-01T00:00:00Z", video_count=8, total_view_count=20_000
    )

    assert established.authority_score > new.authority_score


def test_authority_score_is_bounded_0_to_100() -> None:
    huge = _compute(
        published_at="2006-01-01T00:00:00Z",
        video_count=50_000,
        total_view_count=9_000_000_000,
        recent_avg_views=1_000_000,
    )

    assert 0 <= huge.authority_score <= 100


def test_empty_channel_scores_zero_authority() -> None:
    authority = _compute(
        published_at=None, video_count=None, total_view_count=None, recent_avg_views=None
    )

    assert authority.authority_score == 0


def test_authority_targets_are_configurable() -> None:
    """Halving the target makes the same channel look twice as authoritative
    on that dimension."""
    lenient = CreatorAuthorityService(
        _settings(
            authority_target_channel_age_years=2.0,
            authority_target_video_count=50,
            authority_target_total_views=1_000_000,
        )
    )
    strict = CreatorAuthorityService(
        _settings(
            authority_target_channel_age_years=20.0,
            authority_target_video_count=5_000,
            authority_target_total_views=500_000_000,
        )
    )

    assert _compute(lenient).authority_score > _compute(strict).authority_score


def test_authority_weights_are_configurable() -> None:
    """Zeroing every weight but video count makes the score a pure video-count
    read-out: 200 videos against a 200 target is full marks."""
    service = CreatorAuthorityService(
        _settings(
            authority_weight_channel_age=0,
            authority_weight_video_count=100,
            authority_weight_total_views=0,
            authority_weight_average_views=0,
            authority_weight_view_stability=0,
            authority_target_video_count=200,
        )
    )

    assert _compute(service, video_count=200).authority_score == 100
