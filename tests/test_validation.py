from config.settings import Settings
from services.youtube_discovery import YouTubeDiscoveryService


def test_youtube_discovery_accepts_channels_without_country_when_subscriber_range_matches() -> None:
    result = YouTubeDiscoveryService(Settings())._format_channel(
        {
            "id": "UC123",
            "snippet": {"title": "Tech Creator"},
            "statistics": {"subscriberCount": "12000"},
        },
        "tech",
    )

    assert result is not None


def test_youtube_discovery_rejects_non_indian_country_when_available() -> None:
    result = YouTubeDiscoveryService(Settings())._format_channel(
        {
            "id": "UC123",
            "snippet": {"title": "Paris Creator", "country": "FR"},
            "statistics": {"subscriberCount": "12000"},
        },
        "tech",
    )

    assert result is None
