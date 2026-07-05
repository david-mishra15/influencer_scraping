from config.settings import Settings
from scraper.url_utils import normalize_instagram_profile_url
from services.discovery import DiscoveryQueryGenerator
from services.discovery_config import DiscoveryConfigLoader


def test_normalize_instagram_profile_url_accepts_profiles() -> None:
    assert (
        normalize_instagram_profile_url("https://instagram.com/example.creator?igsh=abc")
        == "https://www.instagram.com/example.creator/"
    )


def test_normalize_instagram_profile_url_rejects_content_urls() -> None:
    assert normalize_instagram_profile_url("https://www.instagram.com/p/ABC123/") is None
    assert normalize_instagram_profile_url("https://www.instagram.com/reel/ABC123/") is None
    assert normalize_instagram_profile_url("https://www.instagram.com/stories/example/1/") is None


def test_query_generator_uses_config_files() -> None:
    generator = DiscoveryQueryGenerator(DiscoveryConfigLoader(Settings()))

    queries = generator.generate()

    assert 'site:instagram.com "food blogger" Mumbai' in queries
    assert 'site:instagram.com "tech creator" Bangalore' in queries
    assert len(queries) == len(set(queries))
