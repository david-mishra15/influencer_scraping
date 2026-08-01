from sqlalchemy.ext.asyncio import AsyncSession

from database.repositories.creator_repository import CreatorRepository
from database.repositories.queue_repository import QueueRepository
from database.repositories.search_job_repository import SearchJobRepository
from models.discovery_queue import QueueStatus
from models.search_job import SearchJobStatus
from schemas.stats import StatsResponse


class StatsService:
    def __init__(self, session: AsyncSession) -> None:
        self._creator_repository = CreatorRepository(session)
        self._queue_repository = QueueRepository(session)
        self._search_job_repository = SearchJobRepository(session)

    async def stats(self) -> StatsResponse:
        return StatsResponse(
            total_creators=await self._creator_repository.count(),
            queued_pending=await self._queue_repository.count_by_status(QueueStatus.PENDING),
            queued_processing=await self._queue_repository.count_by_status(QueueStatus.PROCESSING),
            queued_completed=await self._queue_repository.count_by_status(QueueStatus.COMPLETED),
            queued_failed=await self._queue_repository.count_by_status(QueueStatus.FAILED),
            creators_with_email=await self._creator_repository.count_with_contact_email(),
            search_jobs_total=await self._search_job_repository.count_total(),
            search_jobs_pending=await self._search_job_repository.count_by_status(
                SearchJobStatus.PENDING
            ),
            search_jobs_processing=await self._search_job_repository.count_by_status(
                SearchJobStatus.PROCESSING
            ),
            search_jobs_completed=await self._search_job_repository.count_by_status(
                SearchJobStatus.COMPLETED
            ),
            search_jobs_failed=await self._search_job_repository.count_by_status(
                SearchJobStatus.FAILED
            ),
            search_jobs_quota_exhausted=await self._search_job_repository.count_by_status(
                SearchJobStatus.QUOTA_EXHAUSTED
            ),
        )
