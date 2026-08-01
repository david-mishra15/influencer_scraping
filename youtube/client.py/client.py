import requests

from config.settings import Settings
from utils.logging import get_logger

logger = get_logger(__name__)


class YouTubeClient:
    """Client for YouTube Data API v3."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def search_channels(
        self,
        query: str,
        max_results: int = 25,
    ) -> list[str]:
        """
        Returns channel IDs matching the query.
        """

        url = f"{self.settings.youtube_api_base}/search"

        response = requests.get(
            url,
            params={
                "part": "snippet",
                "type": "channel",
                "q": query,
                "regionCode": self.settings.youtube_region,
                "maxResults": max_results,
                "key": self.settings.youtube_api_key,
            },
            timeout=30,
        )

        response.raise_for_status()

        data = response.json()

        channel_ids = []

        for item in data.get("items", []):
            cid = item["id"]["channelId"]
            channel_ids.append(cid)

        logger.info(
            "YouTube search complete",
            query=query,
            found=len(channel_ids),
        )

        return channel_ids

    def get_channel_statistics(
        self,
        channel_ids: list[str],
    ) -> list[dict]:

        if not channel_ids:
            return []

        url = f"{self.settings.youtube_api_base}/channels"

        response = requests.get(
            url,
            params={
                "part": "snippet,statistics",
                "id": ",".join(channel_ids),
                "key": self.settings.youtube_api_key,
            },
            timeout=30,
        )

        response.raise_for_status()

        data = response.json()

        return data.get("items", [])