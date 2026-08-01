from unittest.mock import AsyncMock, MagicMock

from database.repositories.search_job_repository import SearchJobRepository
from models.search_job import DiscoverySearchJob, SearchJobStatus


def _job(
    query: str = "tech creator delhi",
    status: SearchJobStatus = SearchJobStatus.PROCESSING,
    current_page: int = 2,
    max_pages: int = 5,
    attempts: int = 1,
    max_attempts: int = 3,
) -> DiscoverySearchJob:
    return DiscoverySearchJob(
        query=query,
        status=status,
        current_page=current_page,
        max_pages=max_pages,
        attempts=attempts,
        max_attempts=max_attempts,
    )


async def test_create_many_skips_queries_that_already_exist() -> None:
    session = AsyncMock()
    execute_result = MagicMock()
    execute_result.scalars.return_value.all.return_value = ["tech creator delhi"]
    session.execute.return_value = execute_result

    repository = SearchJobRepository(session)
    created = await repository.create_many(
        [
            {"query": "tech creator delhi", "category": "tech creator", "city": "Delhi"},
            {"query": "tech creator mumbai", "category": "tech creator", "city": "Mumbai"},
        ]
    )

    assert created == 1
    session.add.assert_called_once()
    session.flush.assert_awaited()


async def test_claim_next_restricts_to_given_queries() -> None:
    session = AsyncMock()
    matching_job = _job(query="ssc exam", status=SearchJobStatus.PENDING, attempts=0)
    execute_result = MagicMock()
    execute_result.scalar_one_or_none.return_value = matching_job
    session.execute.return_value = execute_result

    job = await SearchJobRepository(session).claim_next(queries=["ssc exam", "banking exam"])

    assert job is matching_job
    rendered = str(session.execute.call_args.args[0])
    assert "discovery_search_jobs.query IN" in rendered


async def test_claim_next_without_queries_does_not_filter_by_query() -> None:
    session = AsyncMock()
    execute_result = MagicMock()
    execute_result.scalar_one_or_none.return_value = None
    session.execute.return_value = execute_result

    await SearchJobRepository(session).claim_next()

    rendered = str(session.execute.call_args.args[0])
    assert "discovery_search_jobs.query IN" not in rendered


async def test_create_many_with_no_jobs_short_circuits() -> None:
    session = AsyncMock()

    created = await SearchJobRepository(session).create_many([])

    assert created == 0
    session.execute.assert_not_awaited()


async def test_save_progress_persists_cursor_and_deltas() -> None:
    session = AsyncMock()
    job = _job(current_page=3, max_pages=10)
    job.discovered_count = 20
    job.saved_count = 4

    await SearchJobRepository(session).save_progress(
        job,
        next_page_token="CAUQAA",
        current_page=4,
        discovered_delta=10,
        saved_delta=2,
    )

    assert job.next_page_token == "CAUQAA"
    assert job.current_page == 4
    assert job.discovered_count == 30
    assert job.saved_count == 6
    assert job.last_run_at is not None
    session.flush.assert_awaited()


async def test_mark_completed_sets_status_and_clears_error() -> None:
    session = AsyncMock()
    job = _job(status=SearchJobStatus.PROCESSING)
    job.error_message = "previous transient failure"

    await SearchJobRepository(session).mark_completed(job)

    assert job.status == SearchJobStatus.COMPLETED
    assert job.completed_at is not None
    assert job.error_message is None


async def test_mark_quota_exhausted_pauses_job_for_resume() -> None:
    session = AsyncMock()
    job = _job(status=SearchJobStatus.PROCESSING)

    await SearchJobRepository(session).mark_quota_exhausted(job)

    assert job.status == SearchJobStatus.QUOTA_EXHAUSTED


async def test_retry_or_fail_retries_while_attempts_remain() -> None:
    session = AsyncMock()
    job = _job(attempts=1, max_attempts=3)

    await SearchJobRepository(session).retry_or_fail(job, "temporary timeout")

    assert job.status == SearchJobStatus.PENDING
    assert job.error_message == "temporary timeout"


async def test_retry_or_fail_fails_permanently_once_attempts_exhausted() -> None:
    session = AsyncMock()
    job = _job(attempts=3, max_attempts=3)

    await SearchJobRepository(session).retry_or_fail(job, "invalid page token")

    assert job.status == SearchJobStatus.FAILED
    assert job.error_message == "invalid page token"
