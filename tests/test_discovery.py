from config.settings import Settings
from services.discovery import DiscoveryQueryGenerator
from services.discovery_config import DiscoveryConfigLoader
from services.youtube_discovery import YouTubeDiscoveryService


def test_query_generator_uses_config_files() -> None:
    generator = DiscoveryQueryGenerator(DiscoveryConfigLoader(Settings()))

    queries = generator.generate()

    assert "food blogger Mumbai" in queries
    assert "tech creator Bangalore" in queries
    assert len(queries) == len(set(queries))


def test_generate_jobs_matches_generate_and_tags_dimensions() -> None:
    generator = DiscoveryQueryGenerator(DiscoveryConfigLoader(Settings()))

    plain_queries = generator.generate()
    jobs = generator.generate_jobs()

    assert [job.query for job in jobs] == plain_queries

    city_job = next(job for job in jobs if job.query == "tech creator Bangalore")
    assert city_job.category == "tech creator"
    assert city_job.city == "Bangalore"
    assert city_job.state is None

    state_job = next(job for job in jobs if job.query == "tech creator Karnataka")
    assert state_job.category == "tech creator"
    assert state_job.state == "Karnataka"
    assert state_job.city is None

    assert len(jobs) == len({job.query for job in jobs})


def test_youtube_discovery_formats_matching_indian_creator() -> None:
    service = YouTubeDiscoveryService(Settings())

    channel = service._format_channel(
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
        },
        "tech",
    )

    assert channel == {
        "channel_id": "UC123",
        "channel_url": "https://www.youtube.com/channel/UC123",
        "title": "Tech India",
        "description": "Indian tech creator",
        "subscriber_count": 12000,
        "video_count": 90,
        "view_count": 500000,
        "thumbnail": "https://img.example/thumb.jpg",
        "published_at": "2024-01-01T00:00:00Z",
        "discovered_keyword": "tech",
        "uploads_playlist_id": None,
    }


def test_youtube_discovery_rejects_outside_subscriber_range() -> None:
    service = YouTubeDiscoveryService(Settings())

    channel = service._format_channel(
        {
            "id": "UC123",
            "snippet": {"title": "Tiny Channel", "country": "IN"},
            "statistics": {"subscriberCount": "4999"},
        },
        "tech",
    )

    assert channel is None
