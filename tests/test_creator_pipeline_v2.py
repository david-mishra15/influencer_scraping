"""Tests for the V2 discovery pipeline (Feature 12).

The central guarantee under test is stage *ordering*: a channel that will be
rejected must be rejected before anything expensive is spent on it. These
tests assert on what the pipeline actually called, not just on its verdict.
"""

from datetime import UTC, datetime, timedelta

import pytest

from config.settings import Settings
from services.creator_pipeline_v2 import CreatorDiscoveryPipelineV2

NOW = datetime.now(UTC)


def _settings(**overrides) -> Settings:
    base = {
        "discovery_v2_enabled": True,
        "creator_min_subscribers": 5_000,
        "creator_max_subscribers": 40_000,
        "lead_score_threshold": 0,
        "youtube_api_key": "test-key",
    }
    return Settings(**{**base, **overrides})


def _healthy_videos(count: int = 12) -> list[dict]:
    return [
        {
            "video_id": f"v{i}",
            "view_count": 4_000,
            "published_at": NOW - timedelta(days=i * 7),
            "title": "UPSC prelims strategy and mains answer writing",
            "description": "IAS civil services preparation",
            "like_count": 300,
            "comment_count": 60,
        }
        for i in range(count)
    ]


def _channel(**overrides) -> dict:
    payload = {
        "id": "UC-test",
        "snippet": {
            "title": "UPSC Academy",
            "description": "We teach UPSC. contact@example.com",
            "country": "IN",
            "publishedAt": "2019-01-01T00:00:00Z",
            "thumbnails": {"high": {"url": "https://img.example/t.jpg"}},
        },
        "statistics": {
            "subscriberCount": "20000",
            "videoCount": "300",
            "viewCount": "6000000",
        },
        "contentDetails": {"relatedPlaylists": {"uploads": "UU-test"}},
    }
    payload.update(overrides)
    return payload


class _SpyDiscovery:
    """Records which YouTube calls the pipeline actually made."""

    def __init__(self, settings, channels=None, videos=None) -> None:
        self.settings = settings
        self._channels = channels if channels is not None else [_channel()]
        self._videos = videos if videos is not None else _healthy_videos()
        self.fetch_details_calls = 0
        self.fetch_videos_calls = 0

    def fetch_channel_details(self, channel_ids):
        self.fetch_details_calls += 1
        return self._channels

    def fetch_latest_videos(self, playlist_id, max_results):
        self.fetch_videos_calls += 1
        return self._videos

    def _format_channel(self, channel, keyword):
        from services.youtube_discovery import YouTubeDiscoveryService

        return YouTubeDiscoveryService(self.settings)._format_channel(channel, keyword)


class _SpyEnrichment:
    def __init__(self) -> None:
        self.calls = 0

    async def enrich(self, description):
        self.calls += 1
        from services.lead_enrichment import LeadEnrichmentResult

        return LeadEnrichmentResult(
            primary_email="contact@example.com",
            all_emails="contact@example.com",
            contact_email="contact@example.com",
            website_url=None,
            instagram_url=None,
            facebook_url=None,
            linkedin_url=None,
            twitter_url=None,
            telegram_url=None,
            discord_url=None,
        )


class _FakeRepository:
    def __init__(self) -> None:
        self.saved: list = []

    async def get_by_channel_id(self, channel_id):
        return None

    async def upsert(self, payload):
        self.saved.append(payload)

        class _Creator:
            contact_email = payload.contact_email
            channel_id = payload.channel_id
            lead_score = payload.lead_score

        return _Creator()

    async def mark_email_discovered(self, creator, source):
        return None


def _pipeline(settings, discovery, enrichment, repository, **kwargs):
    return CreatorDiscoveryPipelineV2(
        settings,
        youtube_discovery=discovery,
        lead_enrichment=enrichment,
        creator_repository=repository,
        **kwargs,
    )


@pytest.mark.asyncio
async def test_good_channel_is_saved_with_v2_fields() -> None:
    settings = _settings()
    discovery = _SpyDiscovery(settings)
    repository = _FakeRepository()

    pipeline = _pipeline(settings, discovery, _SpyEnrichment(), repository)
    outcomes = await pipeline.process_channel_ids(["UC-test"], "upsc")

    assert outcomes[0].saved is True
    payload = repository.saved[0]
    assert payload.health_score is not None
    assert payload.authority_score is not None
    assert payload.freshness_score is not None
    assert payload.primary_topic == "UPSC"
    assert payload.lead_score_version == 2
    assert payload.discovery_source == "video_search"
    # V1 columns are still written, by the V1 metrics service.
    assert payload.avg_views is not None
    assert payload.uploads_last_90_days > 0


@pytest.mark.asyncio
async def test_quick_screen_rejects_before_fetching_videos() -> None:
    """Feature 12's whole point: no video fetch for a hopeless channel."""
    settings = _settings()
    starved = _channel(
        statistics={"subscriberCount": "20000", "videoCount": "1", "viewCount": "10"}
    )
    discovery = _SpyDiscovery(settings, channels=[starved])
    enrichment = _SpyEnrichment()

    outcomes = await _pipeline(
        settings, discovery, enrichment, _FakeRepository()
    ).process_channel_ids(["UC-test"], "upsc")

    assert outcomes[0].saved is False
    assert "quick_screen" in (outcomes[0].rejected_reason or "")
    assert discovery.fetch_videos_calls == 0
    assert enrichment.calls == 0


@pytest.mark.asyncio
async def test_ineligible_channel_costs_no_video_fetch() -> None:
    settings = _settings()
    too_small = _channel(
        statistics={"subscriberCount": "10", "videoCount": "300", "viewCount": "6000000"}
    )
    discovery = _SpyDiscovery(settings, channels=[too_small])

    outcomes = await _pipeline(
        settings, discovery, _SpyEnrichment(), _FakeRepository()
    ).process_channel_ids(["UC-test"], "upsc")

    assert outcomes[0].rejected_reason == "filtered:channel_ineligible"
    assert discovery.fetch_videos_calls == 0


@pytest.mark.asyncio
async def test_enrichment_is_skipped_for_a_channel_below_the_lead_threshold() -> None:
    """Email enrichment is network I/O and must run only for survivors."""
    settings = _settings(lead_score_threshold=100)
    discovery = _SpyDiscovery(settings)
    enrichment = _SpyEnrichment()

    outcomes = await _pipeline(
        settings, discovery, enrichment, _FakeRepository()
    ).process_channel_ids(["UC-test"], "upsc")

    assert outcomes[0].saved is False
    assert outcomes[0].rejected_reason == "below_lead_score_threshold"
    assert enrichment.calls == 0


@pytest.mark.asyncio
async def test_enrichment_is_skipped_when_the_health_gate_rejects() -> None:
    settings = _settings(min_health_score=100)
    discovery = _SpyDiscovery(settings)
    enrichment = _SpyEnrichment()

    outcomes = await _pipeline(
        settings, discovery, enrichment, _FakeRepository()
    ).process_channel_ids(["UC-test"], "upsc")

    assert outcomes[0].saved is False
    assert "health_score_below_minimum" in (outcomes[0].rejected_reason or "")
    assert enrichment.calls == 0


@pytest.mark.asyncio
async def test_off_topic_creator_is_rejected_when_topic_matching_is_required() -> None:
    """Feature 11 end-to-end: a channel that ranks for the keyword but does
    not publish the desired topic is dropped."""
    settings = _settings(min_topic_match_score=80)
    discovery = _SpyDiscovery(settings)

    outcomes = await _pipeline(
        settings,
        discovery,
        _SpyEnrichment(),
        _FakeRepository(),
        desired_topic="MBA",
    ).process_channel_ids(["UC-test"], "upsc")

    assert outcomes[0].saved is False
    assert "topic_match_below_minimum" in (outcomes[0].rejected_reason or "")


@pytest.mark.asyncio
async def test_on_topic_creator_passes_the_same_gate() -> None:
    settings = _settings(min_topic_match_score=50)
    discovery = _SpyDiscovery(settings)
    repository = _FakeRepository()

    outcomes = await _pipeline(
        settings, discovery, _SpyEnrichment(), repository, desired_topic="UPSC"
    ).process_channel_ids(["UC-test"], "upsc")

    assert outcomes[0].saved is True
    assert repository.saved[0].topic_match_score is not None
    assert repository.saved[0].topic_match_score >= 50


@pytest.mark.asyncio
async def test_duplicate_channel_ids_are_processed_once() -> None:
    settings = _settings()
    discovery = _SpyDiscovery(settings, channels=[_channel(), _channel()])

    outcomes = await _pipeline(
        settings, discovery, _SpyEnrichment(), _FakeRepository()
    ).process_channel_ids(["UC-test", "UC-test"], "upsc")

    assert len([outcome for outcome in outcomes if outcome.saved]) == 1


@pytest.mark.asyncio
async def test_v2_pipeline_falls_back_to_v1_score_when_v2_scoring_is_off() -> None:
    settings = _settings(lead_score_v2_enabled=False)
    discovery = _SpyDiscovery(settings)
    repository = _FakeRepository()

    await _pipeline(settings, discovery, _SpyEnrichment(), repository).process_channel_ids(
        ["UC-test"], "upsc"
    )

    assert repository.saved[0].lead_score_version == 1
    # Deep analysis still ran and is still persisted.
    assert repository.saved[0].health_score is not None


@pytest.mark.asyncio
async def test_a_failing_video_lookup_does_not_kill_the_channel() -> None:
    settings = _settings(min_average_views=0, min_engagement_rate=0, max_last_upload_days=0,
                         min_uploads_last_90_days=0, min_total_video_count=0)

    class _BrokenVideos(_SpyDiscovery):
        def fetch_latest_videos(self, playlist_id, max_results):
            raise RuntimeError("playlist unavailable")

    discovery = _BrokenVideos(settings)

    outcomes = await _pipeline(
        settings, discovery, _SpyEnrichment(), _FakeRepository()
    ).process_channel_ids(["UC-test"], "upsc")

    # Degrades to an empty video pool rather than raising.
    assert outcomes[0] is not None
