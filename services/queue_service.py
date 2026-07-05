from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from database.repositories.queue_repository import QueueRepository
from models.discovery_queue import DiscoveryQueueItem
from scraper.url_utils import normalize_instagram_profile_url
from utils.logging import get_logger

logger = get_logger(__name__)


class QueueService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._repository = QueueRepository(session)
        self._creator_repository = CreatorRepository(session)

    async def enqueue(self, profile_url: str, source_query: str | None = None) -> bool:
        normalized = normalize_instagram_profile_url(profile_url)
        if normalized is None:
            logger.info("Rejected non-profile URL during enqueue", profile_url=profile_url)
            return False
        if await self._recently_processed(normalized):
            logger.info("Skipped recently processed profile", profile_url=normalized)
            return False
        inserted = await self._repository.enqueue(
            normalized,
            source_query,
            self._settings.scrape_max_retries,
        )
        await self._session.commit()
        logger.info("Queue enqueue completed", profile_url=normalized, inserted=inserted)
        return inserted

    async def enqueue_many(self, urls_by_query: dict[str, list[str]]) -> int:
        count = 0
        for query, urls in urls_by_query.items():
            for url in urls:
                normalized = normalize_instagram_profile_url(url)
                if normalized is None:
                    continue
                if await self._recently_processed(normalized):
                    continue
                inserted = await self._repository.enqueue(
                    normalized,
                    query,
                    self._settings.scrape_max_retries,
                )
                count += int(inserted)
        await self._session.commit()
        logger.info("Bulk enqueue completed", enqueued=count)
        return count

    async def dequeue(self) -> DiscoveryQueueItem | None:
        item = await self._repository.dequeue()
        await self._session.commit()
        return item

    async def mark_completed(self, item: DiscoveryQueueItem) -> None:
        await self._repository.mark_completed(item)
        await self._session.commit()

    async def mark_failed(self, item: DiscoveryQueueItem, error: str) -> None:
        await self._repository.mark_failed(item, error)
        await self._session.commit()

    async def retry(self, item: DiscoveryQueueItem, error: str) -> None:
        await self._repository.retry(item, error, self._settings.scrape_retry_backoff_seconds)
        await self._session.commit()

    async def _recently_processed(self, profile_url: str) -> bool:
        username = profile_url.rstrip("/").split("/")[-1]
        creator = await self._creator_repository.get_by_username(username)
        if creator is None or creator.last_scraped is None:
            return False
        last_scraped = creator.last_scraped
        if last_scraped.tzinfo is None:
            last_scraped = last_scraped.replace(tzinfo=UTC)
        cutoff = datetime.now(UTC) - timedelta(days=self._settings.scrape_profile_update_interval_days)
        return last_scraped >= cutoff
