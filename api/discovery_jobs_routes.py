from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from api.dependencies import db_session, settings
from config.settings import Settings
from database.repositories.search_job_repository import SearchJobRepository
from models.search_job import SearchJobStatus
from schemas.discovery import GenerateJobsResponse, RunDiscoveryResponse, SearchJobRead
from schemas.stats import StatsResponse
from services.discovery_job_service import DiscoveryJobGenerator
from services.discovery_runner import DiscoveryRunner
from services.stats_service import StatsService
from utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/discovery", tags=["discovery-jobs"])


@router.post("/jobs/generate", response_model=GenerateJobsResponse)
async def generate_jobs(
    session: AsyncSession = Depends(db_session),
    app_settings: Settings = Depends(settings),
) -> GenerateJobsResponse:
    """Generate persistent discovery jobs from categories x cities/states.

    Idempotent: calling this repeatedly never creates duplicate jobs for a
    query that already exists.
    """
    generator = DiscoveryJobGenerator(session, app_settings)
    total_queries, created = await generator.generate_and_persist()
    return GenerateJobsResponse(
        total_queries=total_queries,
        newly_created=created,
        skipped_existing=total_queries - created,
    )


@router.post("/run", response_model=RunDiscoveryResponse)
async def run_discovery(
    max_requests: int | None = Query(
        default=None,
        ge=1,
        description="Override DISCOVERY_MAX_SEARCH_REQUESTS_PER_RUN for this call only.",
    ),
    session: AsyncSession = Depends(db_session),
    app_settings: Settings = Depends(settings),
) -> RunDiscoveryResponse:
    """Automatically process pending/resumable discovery jobs: paginates,
    saves progress after every page, enriches and persists creators through
    the existing pipeline, and stops cleanly at the configured safety limits.
    """
    runner = DiscoveryRunner(session, app_settings)
    summary = await runner.run(max_requests=max_requests)
    return RunDiscoveryResponse(**summary.as_dict())


@router.get("/jobs", response_model=list[SearchJobRead])
async def list_jobs(
    status_filter: SearchJobStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(db_session),
) -> list[SearchJobRead]:
    jobs = await SearchJobRepository(session).list_jobs(status_filter, limit, offset)
    return [SearchJobRead.model_validate(job) for job in jobs]


@router.get("/stats", response_model=StatsResponse)
async def discovery_stats(session: AsyncSession = Depends(db_session)) -> StatsResponse:
    """Same payload as the general ``/stats`` endpoint (total/pending/
    processing/completed/failed jobs, total creators, creators with a contact
    email) exposed under ``/discovery`` too, per the automation spec."""
    return await StatsService(session).stats()
