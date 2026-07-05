from sqlalchemy.ext.asyncio import AsyncSession

from database.repositories.creator_repository import CreatorRepository
from database.repositories.queue_repository import QueueRepository
from models.discovery_queue import QueueStatus
from schemas.stats import StatsResponse


class StatsService:
    def __init__(self, session: AsyncSession) -> None:
        self._creator_repository = CreatorRepository(session)
        self._queue_repository = QueueRepository(session)

    async def stats(self) -> StatsResponse:
        return StatsResponse(
            total_influencers=await self._creator_repository.count(),
            verified_influencers=await self._creator_repository.count_verified(),
            queued_pending=await self._queue_repository.count_by_status(QueueStatus.PENDING),
            queued_processing=await self._queue_repository.count_by_status(QueueStatus.PROCESSING),
            queued_completed=await self._queue_repository.count_by_status(QueueStatus.COMPLETED),
            queued_failed=await self._queue_repository.count_by_status(QueueStatus.FAILED),
        )
