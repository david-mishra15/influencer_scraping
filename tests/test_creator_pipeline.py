from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from config.settings import Settings
from models.creator import EmailSource
from services.creator_pipeline import CreatorDiscoveryPipeline

NOW = datetime(2026, 7, 17, tzinfo=UTC)


class FakeYouTubeDiscoveryService:
    def __init__(self, channels: dict[str, dict], videos: dict[str, list[dict]]) -> None:
        # channel_id -> raw channels.list item; channel_id -> video pool
        self._channels = channels
        self._videos = videos
        self.fetch_latest_videos_calls: list[str] = []

    def fetch_channel_details(self, channel_ids):
        return [
            self._channels[channel_id] for channel_id in channel_ids if channel_id in self._channels
        ]

    def fetch_latest_videos(self, uploads_playlist_id, max_results):
        self.fetch_latest_videos_calls.append(uploads_playlist_id)
        return self._videos.get(uploads_playlist_id, [])

    def _format_channel(self, channel, keyword):
        if channel.get("_rejected"):
            return None
        return {
            "channel_id": channel["id"],
            "channel_url": f"https://www.youtube.com/channel/{channel['id']}",
            "title": channel.get("title", channel["id"]),
            "description": channel.get("description"),
            "subscriber_count": channel.get("subscriber_count", 10_000),
            "video_count": channel.get("video_count", 50),
            "view_count": channel.get("view_count", 100_000),
            "thumbnail": None,
            "published_at": "2024-01-01T00:00:00Z",
            "discovered_keyword": keyword,
            "uploads_playlist_id": channel.get("uploads_playlist_id"),
        }


class FakeCreatorRepository:
    def __init__(self) -> None:
        self.store: dict[str, object] = {}
        self.email_discovered_calls: list[tuple[object, object]] = []

    async def get_by_channel_id(self, channel_id):
        return self.store.get(channel_id)

    async def upsert(self, payload):
        self.store[payload.channel_id] = payload
        return payload

    async def mark_email_discovered(self, creator, source) -> None:
        self.email_discovered_calls.append((creator, source))


def _video(days_ago: int, view_count: int) -> dict:
    return {
        "video_id": f"v-{days_ago}",
        "view_count": view_count,
        "published_at": NOW - timedelta(days=days_ago),
    }


def _good_videos() -> list[dict]:
    """Enough recent, high-view videos to clear the production default
    filters/lead-score threshold comfortably."""
    return [_video(i * 2, 50_000) for i in range(8)]


def _production_settings(**overrides) -> Settings:
    return Settings(**overrides)


def _build_pipeline(channels, videos, settings=None, creator_repository=None):
    youtube = FakeYouTubeDiscoveryService(channels, videos)
    repo = creator_repository or FakeCreatorRepository()
    pipeline = CreatorDiscoveryPipeline(
        settings or _production_settings(),
        youtube_discovery=youtube,
        creator_repository=repo,
    )
    return pipeline, youtube, repo


async def test_qualifying_channel_is_saved_with_metrics_and_lead_score() -> None:
    channels = {
        "UC1": {
            "id": "UC1",
            "title": "Great Channel",
            "subscriber_count": 20_000,
            "video_count": 100,
            "uploads_playlist_id": "UU1",
        }
    }
    videos = {"UU1": _good_videos()}
    pipeline, _, repo = _build_pipeline(channels, videos)

    outcomes = await pipeline.process_channel_ids(["UC1"], "tech")

    assert len(outcomes) == 1
    outcome = outcomes[0]
    assert outcome.saved is True
    assert outcome.is_new is True
    assert outcome.creator.lead_score > 0
    assert outcome.creator.avg_views == 50_000
    assert outcome.creator.uploads_last_90_days == 8
    assert "UC1" in repo.store


async def test_channel_below_quality_filters_is_not_saved() -> None:
    channels = {
        "UC1": {
            "id": "UC1",
            "subscriber_count": 20_000,
            "video_count": 100,
            "uploads_playlist_id": "UU1",
        }
    }
    videos = {"UU1": [_video(1, 10)]}  # far below MIN_AVERAGE_VIEWS
    pipeline, _, repo = _build_pipeline(channels, videos)

    outcomes = await pipeline.process_channel_ids(["UC1"], "tech")

    assert len(outcomes) == 1
    assert outcomes[0].saved is False
    assert outcomes[0].rejected_reason is not None
    assert outcomes[0].rejected_reason.startswith("filtered:")
    assert repo.store == {}


async def test_channel_below_lead_score_threshold_is_not_saved() -> None:
    channels = {
        "UC1": {
            "id": "UC1",
            "subscriber_count": 20_000,
            "video_count": 100,
            "uploads_playlist_id": "UU1",
        }
    }
    videos = {"UU1": _good_videos()}
    # A threshold above what even a strong channel can reach.
    settings = _production_settings(lead_score_threshold=101)
    pipeline, _, repo = _build_pipeline(channels, videos, settings=settings)

    outcomes = await pipeline.process_channel_ids(["UC1"], "tech")

    assert outcomes[0].saved is False
    assert outcomes[0].rejected_reason == "below_lead_score_threshold"
    assert repo.store == {}


async def test_channel_ineligible_at_format_stage_never_fetches_videos() -> None:
    channels = {"UC1": {"id": "UC1", "_rejected": True}}
    pipeline, youtube, repo = _build_pipeline(channels, videos={})

    outcomes = await pipeline.process_channel_ids(["UC1"], "tech")

    assert outcomes[0].saved is False
    assert outcomes[0].rejected_reason == "filtered:channel_ineligible"
    assert youtube.fetch_latest_videos_calls == []
    assert repo.store == {}


async def test_duplicate_channel_ids_in_the_same_batch_are_deduped() -> None:
    channels = {
        "UC1": {
            "id": "UC1",
            "subscriber_count": 20_000,
            "video_count": 100,
            "uploads_playlist_id": "UU1",
        }
    }
    videos = {"UU1": _good_videos()}
    pipeline, _, repo = _build_pipeline(channels, videos)

    # The fake's fetch_channel_details returns one raw item per requested
    # ID (mirroring a real API response that could repeat an ID across
    # overlapping search pages) -- the pipeline's own seen-set must still
    # only save it once.
    outcomes = await pipeline.process_channel_ids(["UC1", "UC1"], "tech")

    assert len(outcomes) == 1
    assert len(repo.store) == 1


async def test_existing_creator_is_updated_not_duplicated() -> None:
    channels = {
        "UC1": {
            "id": "UC1",
            "subscriber_count": 20_000,
            "video_count": 100,
            "uploads_playlist_id": "UU1",
        }
    }
    videos = {"UU1": _good_videos()}
    repo = FakeCreatorRepository()
    repo.store["UC1"] = object()
    pipeline, _, _ = _build_pipeline(channels, videos, creator_repository=repo)

    outcomes = await pipeline.process_channel_ids(["UC1"], "tech")

    assert outcomes[0].is_new is False
    assert len(repo.store) == 1


async def test_video_fetch_failure_degrades_gracefully_instead_of_crashing() -> None:
    class RaisingYouTubeDiscoveryService(FakeYouTubeDiscoveryService):
        def fetch_latest_videos(self, uploads_playlist_id, max_results):
            raise TimeoutError("simulated failure")

    channels = {
        "UC1": {
            "id": "UC1",
            "subscriber_count": 20_000,
            "video_count": 100,
            "uploads_playlist_id": "UU1",
        }
    }
    youtube = RaisingYouTubeDiscoveryService(channels, videos={})
    repo = FakeCreatorRepository()
    # Disable metric-based filters so the channel with no video data
    # (avg_views=None etc.) doesn't get rejected for an unrelated reason --
    # this test only cares that a video-fetch exception doesn't crash the
    # whole channel.
    settings = _production_settings(
        min_average_views=0,
        min_engagement_rate=0.0,
        max_last_upload_days=0,
        min_uploads_last_90_days=0,
        min_total_video_count=0,
        lead_score_threshold=0,
    )
    pipeline = CreatorDiscoveryPipeline(
        settings, youtube_discovery=youtube, creator_repository=repo
    )

    outcomes = await pipeline.process_channel_ids(["UC1"], "tech")

    assert outcomes[0].saved is True
    assert outcomes[0].creator.avg_views is None


async def test_channel_processing_failure_is_skipped_not_raised() -> None:
    channels = {
        "UC1": {
            "id": "UC1",
            "subscriber_count": 20_000,
            "video_count": 100,
            "uploads_playlist_id": "UU1",
        },
        "UC2": {
            "id": "UC2",
            "subscriber_count": 20_000,
            "video_count": 100,
            "uploads_playlist_id": "UU2",
        },
    }
    videos = {"UU1": _good_videos(), "UU2": _good_videos()}

    class FailingLeadEnrichment:
        async def enrich(self, description):
            raise ValueError("enrichment blew up")

    youtube = FakeYouTubeDiscoveryService(channels, videos)
    repo = FakeCreatorRepository()
    pipeline = CreatorDiscoveryPipeline(
        _production_settings(),
        youtube_discovery=youtube,
        creator_repository=repo,
        lead_enrichment=FailingLeadEnrichment(),
    )

    outcomes = await pipeline.process_channel_ids(["UC1", "UC2"], "tech")

    # Both channels failed enrichment and were skipped entirely (no outcome
    # recorded), but the batch call itself never raised.
    assert outcomes == []
    assert repo.store == {}


async def test_email_lifecycle_hook_fires_when_contact_email_is_found() -> None:
    channels = {
        "UC1": {
            "id": "UC1",
            "subscriber_count": 20_000,
            "video_count": 100,
            "uploads_playlist_id": "UU1",
            "description": "Reach us at hello@example.com",
        }
    }
    videos = {"UU1": _good_videos()}
    pipeline, _, repo = _build_pipeline(channels, videos)

    await pipeline.process_channel_ids(["UC1"], "tech")

    assert len(repo.email_discovered_calls) == 1
    creator, source = repo.email_discovered_calls[0]
    assert creator.channel_id == "UC1"
    assert source == EmailSource.DESCRIPTION


async def test_requires_session_or_creator_repository() -> None:
    with pytest.raises(ValueError):
        CreatorDiscoveryPipeline(_production_settings())


async def test_session_can_be_used_to_build_default_creator_repository() -> None:
    pipeline = CreatorDiscoveryPipeline(_production_settings(), session=AsyncMock())

    assert pipeline is not None
