from datetime import datetime

import requests

from config.settings import Settings, get_settings


class YouTubeDiscoveryService:
    """Discover Indian YouTube creator channels using YouTube Data API v3."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def search_channels(self, keyword: str) -> list[str]:
        channel_ids, _ = self.search_channels_page(keyword)
        return channel_ids

    def search_channels_page(
        self,
        keyword: str,
        page_token: str | None = None,
        max_results: int | None = None,
    ) -> tuple[list[str], str | None]:
        """Search one page of channels, returning channel IDs and YouTube's nextPageToken."""

        params = {
            "part": "snippet",
            "type": "channel",
            "q": keyword,
            "regionCode": self.settings.youtube_region,
            "maxResults": min(max_results or self.settings.youtube_max_results, 50),
            "key": self.settings.youtube_api_key,
        }
        if page_token:
            params["pageToken"] = page_token

        response = requests.get(
            f"{self.settings.youtube_api_base}/search",
            params=params,
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()

        channel_ids: list[str] = []
        for item in payload.get("items", []):
            channel_id = item.get("id", {}).get("channelId")
            if channel_id and channel_id not in channel_ids:
                channel_ids.append(channel_id)

        return channel_ids, payload.get("nextPageToken")

    def fetch_channel_details(self, channel_ids: list[str]) -> list[dict]:
        """Fetches channel statistics/snippet plus ``contentDetails`` (the
        uploads-playlist ID needed by ``fetch_latest_videos``). Adding a
        ``part`` costs no extra YouTube API quota -- ``channels.list`` is
        always 1 unit regardless of how many parts are requested."""
        if not channel_ids:
            return []

        response = requests.get(
            f"{self.settings.youtube_api_base}/channels",
            params={
                "part": "statistics,snippet,contentDetails",
                "id": ",".join(channel_ids),
                "key": self.settings.youtube_api_key,
            },
            timeout=30,
        )
        response.raise_for_status()

        return response.json().get("items", [])

    def fetch_latest_videos(
        self, uploads_playlist_id: str | None, max_results: int
    ) -> list[dict]:
        """Fetches up to ``max_results`` of a channel's most recent uploads
        (view count + publish date) via its uploads playlist. Cheap: one
        ``playlistItems.list`` call + one batched ``videos.list`` call, both
        1 quota unit. Never raises -- an empty/missing playlist or any
        malformed video simply yields fewer/no results."""
        if not uploads_playlist_id:
            return []

        response = requests.get(
            f"{self.settings.youtube_api_base}/playlistItems",
            params={
                "part": "contentDetails",
                "playlistId": uploads_playlist_id,
                "maxResults": min(max_results, 50),
                "key": self.settings.youtube_api_key,
            },
            timeout=30,
        )
        response.raise_for_status()

        video_ids: list[str] = []
        for item in response.json().get("items", []):
            video_id = item.get("contentDetails", {}).get("videoId")
            if video_id and video_id not in video_ids:
                video_ids.append(video_id)

        if not video_ids:
            return []

        videos_response = requests.get(
            f"{self.settings.youtube_api_base}/videos",
            params={
                "part": "snippet,statistics",
                "id": ",".join(video_ids),
                "key": self.settings.youtube_api_key,
            },
            timeout=30,
        )
        videos_response.raise_for_status()

        videos: list[dict] = []
        for item in videos_response.json().get("items", []):
            snippet = item.get("snippet", {})
            statistics = item.get("statistics", {})
            published_at = self._parse_datetime(snippet.get("publishedAt"))
            if published_at is None:
                continue
            videos.append(
                {
                    "video_id": item.get("id"),
                    "view_count": self._to_int(statistics.get("viewCount")) or 0,
                    "published_at": published_at,
                    # Title/description/likes/comments were already being paid
                    # for in the ``part=snippet,statistics`` request above and
                    # then discarded. V2's topic classification and engagement
                    # analysis read them, so surfacing them here costs zero
                    # extra YouTube quota. Purely additive keys -- every V1
                    # consumer reads only the three fields above.
                    "title": snippet.get("title"),
                    "description": snippet.get("description"),
                    "like_count": self._to_int(statistics.get("likeCount")),
                    "comment_count": self._to_int(statistics.get("commentCount")),
                }
            )

        videos.sort(key=lambda video: video["published_at"], reverse=True)
        return videos

    def discover(
        self,
        keywords: list[str],
        max_channels_per_keyword: int = 50,
    ) -> list[dict]:
        discovered_channels: list[dict] = []
        seen_channel_ids: set[str] = set()

        for keyword in keywords:
            channel_ids = self.search_channels(keyword)[:max_channels_per_keyword]
            channels = self.fetch_channel_details(channel_ids)

            for channel in channels:
                formatted_channel = self._format_channel(
                    channel,
                    keyword,
                )

                if formatted_channel is None:
                    continue

                channel_id = formatted_channel["channel_id"]
                if channel_id in seen_channel_ids:
                    continue

                seen_channel_ids.add(channel_id)
                discovered_channels.append(formatted_channel)

        return discovered_channels

    def discover_page(
        self,
        keyword: str,
        page_token: str | None = None,
        max_channels: int | None = None,
    ) -> dict:
        """Discover a single page of channels for a keyword.

        Pass the returned ``next_page_token`` back in on the next call to
        continue discovery for the same keyword across many requests.
        """
        channel_ids, next_page_token = self.search_channels_page(keyword, page_token, max_channels)
        if max_channels is not None:
            channel_ids = channel_ids[:max_channels]

        channels = self.fetch_channel_details(channel_ids)

        formatted_channels: list[dict] = []
        seen_channel_ids: set[str] = set()
        for channel in channels:
            formatted_channel = self._format_channel(channel, keyword)
            if formatted_channel is None:
                continue

            channel_id = formatted_channel["channel_id"]
            if channel_id in seen_channel_ids:
                continue

            seen_channel_ids.add(channel_id)
            formatted_channels.append(formatted_channel)

        return {"channels": formatted_channels, "next_page_token": next_page_token}

    def _format_channel(
        self,
        channel: dict,
        keyword: str,
    ) -> dict | None:

        snippet = channel.get("snippet", {})
        statistics = channel.get("statistics", {})

        country = snippet.get("country")
        if country and country != "IN":
            return None

        subscriber_count = self._to_int(statistics.get("subscriberCount"))
        if subscriber_count is None:
            return None
        if subscriber_count < self.settings.creator_min_subscribers:
            return None
        if subscriber_count > self.settings.creator_max_subscribers:
            return None

        uploads_playlist_id = (
            channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
        )

        return {
            "channel_id": channel.get("id"),
            "channel_url": f"https://www.youtube.com/channel/{channel.get('id')}",
            "title": snippet.get("title"),
            "description": snippet.get("description"),
            "subscriber_count": subscriber_count,
            "video_count": self._to_int(statistics.get("videoCount")) or 0,
            "view_count": self._to_int(statistics.get("viewCount")) or 0,
            "thumbnail": self._thumbnail_url(snippet),
            "published_at": snippet.get("publishedAt"),
            "discovered_keyword": keyword,
            "uploads_playlist_id": uploads_playlist_id,
        }

    def _thumbnail_url(self, snippet: dict) -> str | None:
        thumbnails = snippet.get("thumbnails", {})
        for size in ("high", "medium", "default"):
            thumbnail = thumbnails.get(size, {})
            if thumbnail.get("url"):
                return thumbnail["url"]
        return None

    def _to_int(self, value: str | int | None) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def _parse_datetime(self, value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None