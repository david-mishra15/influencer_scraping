from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

import api.youtube_routes
from api.main import app


def test_health_check() -> None:
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_search_dry_run_generates_queries_without_provider_call() -> None:
    response = TestClient(app).get("/api/v1/search?execute=false&query_limit=2")

    assert response.status_code == 200
    body = response.json()
    assert len(body["generated_queries"]) == 2
    assert body["discovered_channel_ids"] == []
    assert body["enqueued_count"] == 0


def _fake_video_pool() -> list[dict]:
    """Generous view counts so channels comfortably clear the production
    default quality filters/lead-score threshold without per-test settings
    overrides."""
    now = datetime.now(UTC)
    return [
        {"video_id": f"v{i}", "view_count": 50_000, "published_at": now - timedelta(days=i * 2)}
        for i in range(5)
    ]


class _FakeYouTubeDiscoveryServiceBase:
    channel: dict = {}

    def __init__(self, settings) -> None:
        self.settings = settings

    def search_channels_page(self, keyword, page_token=None, max_results=None):
        assert keyword == "tech"
        return (["UC-fake"], "CAUQAA" if page_token is None else None)

    def fetch_channel_details(self, channel_ids):
        return [{"id": channel_id} for channel_id in channel_ids]

    def fetch_latest_videos(self, uploads_playlist_id, max_results):
        return _fake_video_pool()

    def _format_channel(self, channel, keyword):
        return {**self.channel, "channel_id": channel["id"], "discovered_keyword": keyword}


def test_youtube_search_endpoint_returns_discovered_channels(monkeypatch) -> None:
    class FakeYouTubeDiscoveryService(_FakeYouTubeDiscoveryServiceBase):
        channel = {
            "channel_url": "https://www.youtube.com/channel/UC123",
            "title": "Tech India",
            "subscriber_count": 12000,
            "thumbnail": "https://img.example/thumb.jpg",
            "video_count": 90,
            "view_count": 500000,
            "description": "Indian tech creator",
            "published_at": "2024-01-01T00:00:00Z",
            "uploads_playlist_id": "UUxyz",
        }

        def search_channels_page(self, keyword, page_token=None, max_results=None):
            assert keyword == "tech"
            assert page_token is None
            assert max_results == 1
            return (["UC123"], "CAUQAA")

        def fetch_channel_details(self, channel_ids):
            assert channel_ids == ["UC123"]
            return [{"id": "UC123"}]

    monkeypatch.setattr(
        api.youtube_routes,
        "YouTubeDiscoveryService",
        FakeYouTubeDiscoveryService,
    )

    class FakeCreatorRepository:
        saved: list[str] = []
        email_discovered_calls: list[tuple[str, object]] = []

        def __init__(self, session) -> None:
            self.session = session

        async def get_by_channel_id(self, channel_id):
            return None

        async def upsert(self, payload):
            FakeCreatorRepository.saved.append(payload.channel_id)
            return payload

        async def mark_email_discovered(self, creator, source) -> None:
            FakeCreatorRepository.email_discovered_calls.append((creator.channel_id, source))

    FakeCreatorRepository.saved = []
    FakeCreatorRepository.email_discovered_calls = []
    monkeypatch.setattr(api.youtube_routes, "CreatorRepository", FakeCreatorRepository)

    response = TestClient(app).get("/api/v1/youtube/search?keyword=tech&limit=1")

    assert response.status_code == 200
    assert response.json()[0]["channel_id"] == "UC123"
    assert response.json()[0]["lead_score"] >= 0
    assert response.headers["x-next-page-token"] == "CAUQAA"
    assert FakeCreatorRepository.saved == ["UC123"]
    # No email in the description -- the lifecycle hook must not fire.
    assert FakeCreatorRepository.email_discovered_calls == []


def test_youtube_search_endpoint_marks_email_discovered_when_found(monkeypatch) -> None:
    """The synchronous /youtube/search API path must invoke the same
    lifecycle hook as the resumable discovery-job runner -- this was the
    second of two gaps that left existing creators stuck at NOT_READY."""

    class FakeYouTubeDiscoveryService(_FakeYouTubeDiscoveryServiceBase):
        channel = {
            "channel_url": "https://www.youtube.com/channel/UC999",
            "title": "Tech India",
            "subscriber_count": 12000,
            "thumbnail": None,
            "video_count": 90,
            "view_count": 500000,
            "description": "Indian tech creator. Contact: contact@techindia.example",
            "published_at": "2024-01-01T00:00:00Z",
            "uploads_playlist_id": "UUxyz",
        }

        def search_channels_page(self, keyword, page_token=None, max_results=None):
            return (["UC999"], None)

        def fetch_channel_details(self, channel_ids):
            return [{"id": "UC999"}]

    monkeypatch.setattr(api.youtube_routes, "YouTubeDiscoveryService", FakeYouTubeDiscoveryService)

    from models.creator import EmailSource

    class FakeCreatorRepository:
        email_discovered_calls: list[tuple[str, object]] = []

        def __init__(self, session) -> None:
            self.session = session

        async def get_by_channel_id(self, channel_id):
            return None

        async def upsert(self, payload):
            return payload

        async def mark_email_discovered(self, creator, source) -> None:
            FakeCreatorRepository.email_discovered_calls.append((creator.channel_id, source))

    FakeCreatorRepository.email_discovered_calls = []
    monkeypatch.setattr(api.youtube_routes, "CreatorRepository", FakeCreatorRepository)

    response = TestClient(app).get("/api/v1/youtube/search?keyword=tech&limit=1")

    assert response.status_code == 200
    assert FakeCreatorRepository.email_discovered_calls == [("UC999", EmailSource.DESCRIPTION)]
