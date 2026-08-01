"""Video-first channel discovery (V2 Feature 1).

V1 asked YouTube for *channels* matching a keyword. That ranks a handful of
big, well-optimized channel pages and misses the long tail entirely. V2 asks
for *videos* instead, then derives the channel set from who published them:
one search page returns up to 50 videos which typically resolve to 30-45
distinct channels, and those channels are the ones actually publishing on the
topic right now.

A ``type=video`` search costs exactly the same 100 quota units as the
``type=channel`` search it replaces, so the reach gain is free.

``VideoFirstDiscoveryService`` subclasses ``YouTubeDiscoveryService`` rather
than wrapping it, so it is a drop-in substitute anywhere the V1 service is
expected (``CreatorDiscoveryPipeline``, ``DiscoveryRunner``) and inherits
``fetch_channel_details`` / ``fetch_latest_videos`` / ``_format_channel``
unchanged -- there is still exactly one implementation of each.
"""

from __future__ import annotations

import requests

from services.youtube_discovery import YouTubeDiscoveryService
from utils.logging import get_logger

logger = get_logger(__name__)


class VideoFirstDiscoveryService(YouTubeDiscoveryService):
    """Searches videos and returns the distinct channels behind them."""

    def search_video_channel_ids(
        self,
        query: str,
        page_token: str | None = None,
        max_results: int | None = None,
    ) -> tuple[list[str], str | None]:
        """One page of ``type=video`` search, reduced to distinct channel IDs.

        Returns ``(channel_ids, next_page_token)`` with the same shape as
        ``search_channels_page`` so the two are interchangeable at every call
        site. Channel IDs keep YouTube's relevance ordering and are
        de-duplicated within the page (a channel with three videos in the
        results is one channel, not three).
        """
        limit = max_results or self.settings.video_search_max_results_per_page
        params = {
            "part": "snippet",
            "type": "video",
            "q": query,
            "regionCode": self.settings.youtube_region,
            "maxResults": min(limit, 50),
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
        video_count = 0
        for item in payload.get("items", []):
            video_count += 1
            channel_id = item.get("snippet", {}).get("channelId")
            if channel_id and channel_id not in channel_ids:
                channel_ids.append(channel_id)

        logger.info(
            "Video search page processed",
            query=query,
            videos_returned=video_count,
            unique_channels=len(channel_ids),
        )
        return channel_ids, payload.get("nextPageToken")

    def collect_channel_ids(
        self,
        queries: list[str],
        *,
        max_pages_per_query: int | None = None,
        max_channels: int | None = None,
        exclude: set[str] | None = None,
        on_request: object = None,
    ) -> list[str]:
        """Sweeps several (already expanded) queries and returns the union of
        the channels behind their videos, de-duplicated across every query and
        page -- this is the "collect hundreds of videos, extract unique
        channel IDs, remove duplicates" stage of the V2 architecture.

        ``exclude`` lets a caller drop channels already known to the database
        before any per-channel quota is spent. ``on_request`` is invoked with
        no arguments after each search request so a caller can meter quota
        against its own budget; a query that raises is logged and skipped so
        one bad query never aborts the sweep.
        """
        pages = max_pages_per_query or self.settings.video_search_max_pages_per_query
        ceiling = max_channels or self.settings.video_first_max_channels_per_run
        already_seen = set(exclude or set())

        collected: list[str] = []
        for query in queries:
            page_token: str | None = None
            for _ in range(max(pages, 0)):
                if len(collected) >= ceiling:
                    logger.info(
                        "Video-first channel ceiling reached; stopping sweep",
                        collected=len(collected),
                        ceiling=ceiling,
                    )
                    return collected
                try:
                    channel_ids, page_token = self.search_video_channel_ids(query, page_token)
                except Exception as exc:  # noqa: BLE001 - one bad query must not abort the sweep
                    logger.warning(
                        "Video search query failed; skipping", query=query, error=str(exc)
                    )
                    break
                finally:
                    if callable(on_request):
                        on_request()

                for channel_id in channel_ids:
                    if channel_id in already_seen:
                        continue
                    already_seen.add(channel_id)
                    collected.append(channel_id)
                    if len(collected) >= ceiling:
                        break

                if not page_token:
                    break

        logger.info(
            "Video-first sweep complete",
            queries=len(queries),
            unique_channels=len(collected),
        )
        return collected[:ceiling]
