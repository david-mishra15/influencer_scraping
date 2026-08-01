from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.search_job import DiscoverySearchJob, SearchJobStatus


class SearchJobRepository:
    """Database access for persistent, resumable discovery search jobs.

    Mirrors the locking/claim pattern already used by ``QueueRepository`` so
    the automated runner can be safely invoked concurrently or repeatedly
    without double-processing a job or losing pagination progress.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_many(self, jobs: list[dict]) -> int:
        """Insert only the jobs whose ``query`` doesn't already exist.

        Running generation repeatedly is therefore idempotent: existing jobs
        (including ones that are already completed, failed, or in progress)
        are left untouched.
        """
        if not jobs:
            return 0

        queries = [job["query"] for job in jobs]
        result = await self._session.execute(
            select(DiscoverySearchJob.query).where(DiscoverySearchJob.query.in_(queries))
        )
        existing = set(result.scalars().all())

        created = 0
        for job in jobs:
            if job["query"] in existing:
                continue
            self._session.add(DiscoverySearchJob(**job))
            existing.add(job["query"])  # guard against duplicates within this same batch
            created += 1

        await self._session.flush()
        return created

    async def claim_next(self, queries: list[str] | None = None) -> DiscoverySearchJob | None:
        """Atomically claim the next resumable job (pending or paused due to
        quota exhaustion), locking the row so concurrent runners can't pick up
        the same job.

        When ``queries`` is given (targeted keyword discovery), only jobs
        whose ``query`` is in that list are eligible -- unrelated pending jobs
        from the broad category x city/state workflow are left untouched.
        """
        statement = (
            select(DiscoverySearchJob)
            .where(
                DiscoverySearchJob.status.in_(
                    [SearchJobStatus.PENDING, SearchJobStatus.QUOTA_EXHAUSTED]
                )
            )
            .order_by(DiscoverySearchJob.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if queries:
            statement = statement.where(DiscoverySearchJob.query.in_(queries))
        result = await self._session.execute(statement)
        job = result.scalar_one_or_none()
        if job is None:
            return None

        job.status = SearchJobStatus.PROCESSING
        job.attempts += 1
        job.last_run_at = datetime.now(UTC)
        await self._session.flush()
        return job

    async def save_progress(
        self,
        job: DiscoverySearchJob,
        *,
        next_page_token: str | None,
        current_page: int,
        discovered_delta: int = 0,
        saved_delta: int = 0,
    ) -> None:
        job.next_page_token = next_page_token
        job.current_page = current_page
        job.discovered_count += discovered_delta
        job.saved_count += saved_delta
        job.last_run_at = datetime.now(UTC)
        await self._session.flush()

    async def mark_completed(self, job: DiscoverySearchJob) -> None:
        job.status = SearchJobStatus.COMPLETED
        job.completed_at = datetime.now(UTC)
        job.error_message = None
        await self._session.flush()

    async def mark_pending(self, job: DiscoverySearchJob) -> None:
        """Pause a job so the next run resumes it from its saved cursor."""
        job.status = SearchJobStatus.PENDING
        await self._session.flush()

    async def mark_quota_exhausted(self, job: DiscoverySearchJob) -> None:
        job.status = SearchJobStatus.QUOTA_EXHAUSTED
        await self._session.flush()

    async def mark_failed(self, job: DiscoverySearchJob, error: str) -> None:
        job.status = SearchJobStatus.FAILED
        job.error_message = error[:2000]
        await self._session.flush()

    async def retry_or_fail(self, job: DiscoverySearchJob, error: str) -> None:
        """Used after an unrecoverable page-level error. Retries (pending,
        resumable from the same cursor) while attempts remain, otherwise fails
        the job permanently."""
        job.error_message = error[:2000]
        if job.attempts >= job.max_attempts:
            job.status = SearchJobStatus.FAILED
        else:
            job.status = SearchJobStatus.PENDING
        await self._session.flush()

    async def count_by_status(self, status: SearchJobStatus) -> int:
        result = await self._session.execute(
            select(func.count(DiscoverySearchJob.id)).where(DiscoverySearchJob.status == status)
        )
        return int(result.scalar_one())

    async def count_total(self) -> int:
        result = await self._session.execute(select(func.count(DiscoverySearchJob.id)))
        return int(result.scalar_one())

    async def list_jobs(
        self,
        status: SearchJobStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DiscoverySearchJob]:
        statement = select(DiscoverySearchJob).order_by(DiscoverySearchJob.created_at.desc())
        if status is not None:
            statement = statement.where(DiscoverySearchJob.status == status)
        statement = statement.offset(offset).limit(limit)
        result = await self._session.execute(statement)
        return list(result.scalars().all())
