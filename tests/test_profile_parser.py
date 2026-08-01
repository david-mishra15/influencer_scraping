from unittest.mock import AsyncMock

from config.settings import Settings
from models.creator import EmailSource
from models.discovery_queue import DiscoveryQueueItem, QueueStatus
from services.profile_processor import ProfileProcessor


class FakeQueueRepository:
    def __init__(self, item: DiscoveryQueueItem) -> None:
        self.item = item
        self.completed = False

    async def dequeue(self) -> DiscoveryQueueItem:
        return self.item

    async def mark_completed(self, item: DiscoveryQueueItem) -> None:
        assert item is self.item
        self.completed = True


class FakeCreatorRepository:
    def __init__(self) -> None:
        self.payload = None
        self.email_discovered_calls: list[tuple[object, object]] = []

    async def get_by_channel_id(self, channel_id):
        return None

    async def upsert(self, payload):
        self.payload = payload
        return payload

    async def mark_email_discovered(self, creator, source) -> None:
        self.email_discovered_calls.append((creator, source))


class FakeYouTubeDiscovery:
    def fetch_channel_details(self, channel_ids: list[str]) -> list[dict]:
        assert channel_ids == ["UC123"]
        return [
            {
                "id": "UC123",
                "snippet": {
                    "title": "Tech India",
                    "description": "Indian tech creator",
                    "country": "IN",
                    "publishedAt": "2024-01-01T00:00:00Z",
                    "thumbnails": {"high": {"url": "https://img.example/thumb.jpg"}},
                },
                "statistics": {
                    "subscriberCount": "12000",
                    "videoCount": "90",
                    "viewCount": "500000",
                },
            }
        ]

    def fetch_latest_videos(self, uploads_playlist_id, max_results):
        return []

    def _format_channel(self, channel: dict, keyword: str) -> dict | None:
        return {
            "channel_id": channel["id"],
            "channel_url": "https://www.youtube.com/channel/UC123",
            "title": channel["snippet"]["title"],
            "description": channel["snippet"]["description"],
            "subscriber_count": 12000,
            "video_count": 90,
            "view_count": 500000,
            "thumbnail": "https://img.example/thumb.jpg",
            "published_at": "2024-01-01T00:00:00Z",
            "discovered_keyword": keyword,
            "uploads_playlist_id": None,
        }


def _lenient_settings() -> Settings:
    # These tests exercise queue mechanics, not quality scoring -- disable
    # every new quality filter/threshold so the fixture channel (no real
    # video stats) is never rejected for unrelated reasons.
    return Settings(
        min_average_views=0,
        min_engagement_rate=0.0,
        max_last_upload_days=0,
        min_uploads_last_90_days=0,
        min_total_video_count=0,
        lead_score_threshold=0,
    )


async def test_profile_processor_persists_youtube_channel() -> None:
    item = DiscoveryQueueItem(channel_id="UC123", keyword="tech", status=QueueStatus.PENDING)
    queue_repository = FakeQueueRepository(item)
    creator_repository = FakeCreatorRepository()
    processor = ProfileProcessor(
        session=AsyncMock(),
        settings=_lenient_settings(),
        youtube_discovery=FakeYouTubeDiscovery(),
        queue_repository=queue_repository,
        creator_repository=creator_repository,
    )

    processed = await processor.process_next()

    assert processed is True
    assert queue_repository.completed is True
    assert creator_repository.payload.channel_id == "UC123"
    assert creator_repository.payload.keyword == "tech"
    # No email in the description -- the lifecycle hook must not fire.
    assert creator_repository.email_discovered_calls == []


class FakeYouTubeDiscoveryWithEmail(FakeYouTubeDiscovery):
    def _format_channel(self, channel: dict, keyword: str) -> dict | None:
        formatted = super()._format_channel(channel, keyword)
        formatted["description"] = "Indian tech creator. Contact: contact@techindia.example"
        return formatted


async def test_profile_processor_marks_email_discovered_when_found() -> None:
    """The queue-based worker pipeline must invoke the same lifecycle hook as
    the resumable discovery-job runner -- this is the exact gap that left
    existing creators stuck at outreach_status=NOT_READY."""
    item = DiscoveryQueueItem(channel_id="UC123", keyword="tech", status=QueueStatus.PENDING)
    queue_repository = FakeQueueRepository(item)
    creator_repository = FakeCreatorRepository()
    processor = ProfileProcessor(
        session=AsyncMock(),
        settings=_lenient_settings(),
        youtube_discovery=FakeYouTubeDiscoveryWithEmail(),
        queue_repository=queue_repository,
        creator_repository=creator_repository,
    )

    await processor.process_next()

    assert len(creator_repository.email_discovered_calls) == 1
    saved_creator, source = creator_repository.email_discovered_calls[0]
    assert saved_creator.channel_id == "UC123"
    assert source == EmailSource.DESCRIPTION
