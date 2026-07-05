import requests

from config.settings import Settings
from utils.logging import get_logger

logger = get_logger(__name__)


class InstagramProfileClient:
    """Small HTTP client for fetching publicly reachable profile pages."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def fetch_profile_html(self, profile_url: str) -> str:
        logger.info("Fetching Instagram profile", profile_url=profile_url)
        response = requests.get(
            profile_url,
            timeout=self._settings.scrape_request_timeout_seconds,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (compatible; InfluencerDiscoveryPlatform/0.1; "
                    "+https://example.local)"
                ),
                "Accept-Language": "en-IN,en;q=0.9",
            },
        )
        response.raise_for_status()
        return response.text
