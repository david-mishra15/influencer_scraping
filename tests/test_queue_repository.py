from datetime import UTC, datetime
from unittest.mock import AsyncMock

from database.repositories.queue_repository import QueueRepository
from models.discovery_queue import DiscoveryQueueItem, QueueStatus


def _queue_item(attempts: int = 1, max_attempts: int = 3) -> DiscoveryQueueItem:
    return DiscoveryQueueItem(
        profile_url="https://www.instagram.com/creator/",
        status=QueueStatus.PROCESSING,
        attempts=attempts,
        max_attempts=max_attempts,
        locked_at=datetime.now(UTC),
    )


async def test_retry_requeues_when_attempts_remain() -> None:
    session = AsyncMock()
    item = _queue_item(attempts=1, max_attempts=3)

    await QueueRepository(session).retry(item, "temporary failure", backoff_seconds=60)

    assert item.status == QueueStatus.PENDING
    assert item.last_error == "temporary failure"
    assert item.next_retry_at is not None
    session.flush.assert_awaited()


async def test_retry_marks_failed_when_attempts_exhausted() -> None:
    session = AsyncMock()
    item = _queue_item(attempts=3, max_attempts=3)

    await QueueRepository(session).retry(item, "permanent failure", backoff_seconds=60)

    assert item.status == QueueStatus.FAILED
    assert item.last_error == "permanent failure"
    session.flush.assert_awaited()
