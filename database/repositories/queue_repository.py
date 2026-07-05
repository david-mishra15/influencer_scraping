from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.discovery_queue import DiscoveryQueueItem, QueueStatus


class QueueRepository:
    """Database access for the discovery queue."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def enqueue(self, profile_url: str, source_query: str | None, max_attempts: int) -> bool:
        existing = await self.get_by_url(profile_url)
        if existing:
            return False
        item = DiscoveryQueueItem(
            profile_url=profile_url,
            source_query=source_query,
            max_attempts=max_attempts,
            status=QueueStatus.PENDING,
        )
        self._session.add(item)
        await self._session.flush()
        return True

    async def get_by_url(self, profile_url: str) -> DiscoveryQueueItem | None:
        result = await self._session.execute(
            select(DiscoveryQueueItem).where(DiscoveryQueueItem.profile_url == profile_url)
        )
        return result.scalar_one_or_none()

    async def dequeue(self) -> DiscoveryQueueItem | None:
        now = datetime.now(UTC)
        statement = (
            select(DiscoveryQueueItem)
            .where(
                DiscoveryQueueItem.status == QueueStatus.PENDING,
                (DiscoveryQueueItem.next_retry_at.is_(None)) | (DiscoveryQueueItem.next_retry_at <= now),
            )
            .order_by(DiscoveryQueueItem.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        result = await self._session.execute(statement)
        item = result.scalar_one_or_none()
        if item is None:
            return None

        item.status = QueueStatus.PROCESSING
        item.locked_at = now
        item.attempts += 1
        await self._session.flush()
        return item

    async def mark_completed(self, item: DiscoveryQueueItem) -> None:
        item.status = QueueStatus.COMPLETED
        item.completed_at = datetime.now(UTC)
        item.locked_at = None
        item.last_error = None
        await self._session.flush()

    async def mark_failed(self, item: DiscoveryQueueItem, error: str) -> None:
        item.status = QueueStatus.FAILED
        item.locked_at = None
        item.last_error = error
        await self._session.flush()

    async def retry(self, item: DiscoveryQueueItem, error: str, backoff_seconds: int) -> None:
        if item.attempts >= item.max_attempts:
            await self.mark_failed(item, error)
            return
        item.status = QueueStatus.PENDING
        item.locked_at = None
        item.last_error = error
        item.next_retry_at = datetime.now(UTC) + timedelta(seconds=backoff_seconds)
        await self._session.flush()

    async def count_by_status(self, status: QueueStatus) -> int:
        result = await self._session.execute(
            select(func.count(DiscoveryQueueItem.id)).where(DiscoveryQueueItem.status == status)
        )
        return int(result.scalar_one())

    def pending_statement(self) -> Select[tuple[DiscoveryQueueItem]]:
        return select(DiscoveryQueueItem).where(DiscoveryQueueItem.status == QueueStatus.PENDING)
