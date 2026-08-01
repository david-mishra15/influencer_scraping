"""Tests for video-first channel discovery (V2 Feature 1)."""

from config.settings import Settings
from services.video_discovery import VideoFirstDiscoveryService


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def _video_item(channel_id: str, video_id: str = "v1") -> dict:
    return {"id": {"videoId": video_id}, "snippet": {"channelId": channel_id}}


def _settings(**overrides) -> Settings:
    base = {"discovery_v2_enabled": True, "youtube_api_key": "test-key"}
    return Settings(**{**base, **overrides})


def test_search_extracts_unique_channel_ids_from_videos(monkeypatch) -> None:
    """Several videos from the same channel must collapse to one channel."""
    payload = {
        "items": [
            _video_item("UC-a", "v1"),
            _video_item("UC-b", "v2"),
            _video_item("UC-a", "v3"),
            _video_item("UC-c", "v4"),
            _video_item("UC-b", "v5"),
        ],
        "nextPageToken": "PAGE2",
    }
    monkeypatch.setattr(
        "services.video_discovery.requests.get", lambda *a, **k: _FakeResponse(payload)
    )
    service = VideoFirstDiscoveryService(_settings())

    channel_ids, next_page_token = service.search_video_channel_ids("upsc")

    assert channel_ids == ["UC-a", "UC-b", "UC-c"]
    assert next_page_token == "PAGE2"


def test_search_requests_type_video(monkeypatch) -> None:
    """The whole point of Feature 1: ask YouTube for videos, not channels."""
    captured: dict = {}

    def _capture(url, params=None, timeout=None):
        captured["url"] = url
        captured["params"] = params
        return _FakeResponse({"items": []})

    monkeypatch.setattr("services.video_discovery.requests.get", _capture)

    VideoFirstDiscoveryService(_settings()).search_video_channel_ids("upsc")

    assert captured["params"]["type"] == "video"
    assert captured["params"]["q"] == "upsc"
    assert captured["url"].endswith("/search")


def test_search_forwards_the_page_token(monkeypatch) -> None:
    captured: dict = {}

    def _capture(url, params=None, timeout=None):
        captured.update(params)
        return _FakeResponse({"items": []})

    monkeypatch.setattr("services.video_discovery.requests.get", _capture)

    VideoFirstDiscoveryService(_settings()).search_video_channel_ids("upsc", "TOKEN")

    assert captured["pageToken"] == "TOKEN"


def test_search_skips_items_without_a_channel_id(monkeypatch) -> None:
    payload = {"items": [{"snippet": {}}, _video_item("UC-a"), {"id": {"videoId": "x"}}]}
    monkeypatch.setattr(
        "services.video_discovery.requests.get", lambda *a, **k: _FakeResponse(payload)
    )

    channel_ids, _ = VideoFirstDiscoveryService(_settings()).search_video_channel_ids("upsc")

    assert channel_ids == ["UC-a"]


def test_collect_channel_ids_dedupes_across_queries_and_pages(monkeypatch) -> None:
    pages = {
        ("upsc", None): (["UC-a", "UC-b"], "P2"),
        ("upsc", "P2"): (["UC-b", "UC-c"], None),
        ("upsc hindi", None): (["UC-c", "UC-d"], None),
    }
    service = VideoFirstDiscoveryService(_settings())
    monkeypatch.setattr(
        service, "search_video_channel_ids", lambda q, token=None: pages[(q, token)]
    )

    collected = service.collect_channel_ids(["upsc", "upsc hindi"], max_pages_per_query=2)

    assert collected == ["UC-a", "UC-b", "UC-c", "UC-d"]


def test_collect_channel_ids_honours_the_exclude_set(monkeypatch) -> None:
    """Channels already in the database are dropped before any per-channel
    quota is spent on them."""
    service = VideoFirstDiscoveryService(_settings())
    monkeypatch.setattr(
        service, "search_video_channel_ids", lambda q, token=None: (["UC-a", "UC-b"], None)
    )

    collected = service.collect_channel_ids(["upsc"], exclude={"UC-a"})

    assert collected == ["UC-b"]


def test_collect_channel_ids_stops_at_the_channel_ceiling(monkeypatch) -> None:
    service = VideoFirstDiscoveryService(_settings())
    monkeypatch.setattr(
        service,
        "search_video_channel_ids",
        lambda q, token=None: ([f"UC-{i}" for i in range(10)], "NEXT"),
    )

    collected = service.collect_channel_ids(["upsc"], max_channels=4)

    assert len(collected) == 4


def test_collect_channel_ids_skips_a_failing_query(monkeypatch) -> None:
    """One bad query must never abort the whole sweep."""
    service = VideoFirstDiscoveryService(_settings())

    def _search(query, token=None):
        if query == "bad":
            raise RuntimeError("quota exceeded")
        return (["UC-ok"], None)

    monkeypatch.setattr(service, "search_video_channel_ids", _search)

    collected = service.collect_channel_ids(["bad", "good"])

    assert collected == ["UC-ok"]


def test_collect_channel_ids_meters_every_request(monkeypatch) -> None:
    """Quota accounting must count failed requests too -- YouTube charges for
    a request that raises after it was issued."""
    service = VideoFirstDiscoveryService(_settings())
    calls: list[int] = []

    def _search(query, token=None):
        if query == "bad":
            raise RuntimeError("boom")
        return (["UC-ok"], None)

    monkeypatch.setattr(service, "search_video_channel_ids", _search)

    service.collect_channel_ids(["bad", "good"], on_request=lambda: calls.append(1))

    assert len(calls) == 2


def test_video_first_service_inherits_v1_channel_search(monkeypatch) -> None:
    """It must stay a drop-in replacement for YouTubeDiscoveryService."""
    payload = {"items": [{"id": {"channelId": "UC-legacy"}}], "nextPageToken": None}
    monkeypatch.setattr(
        "services.youtube_discovery.requests.get", lambda *a, **k: _FakeResponse(payload)
    )

    channel_ids, _ = VideoFirstDiscoveryService(_settings()).search_channels_page("upsc")

    assert channel_ids == ["UC-legacy"]
