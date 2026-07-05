from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from api.dependencies import db_session, settings
from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from schemas.creator import CreatorFilters, CreatorRead
from schemas.discovery import DiscoverySearchResponse
from schemas.stats import StatsResponse
from services.discovery import DiscoveryQueryGenerator, DiscoveryService, GoogleSearchProvider
from services.discovery_config import DiscoveryConfigLoader
from services.export import CsvExportService
from services.queue_service import QueueService
from services.stats_service import StatsService
from utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter()


@router.get("/search", response_model=DiscoverySearchResponse, tags=["discovery"])
async def search(
    execute: bool = Query(default=False, description="Run provider searches and enqueue results."),
    query_limit: int = Query(default=10, ge=1, le=100),
    results_per_query: int = Query(default=10, ge=1, le=50),
    session: AsyncSession = Depends(db_session),
    app_settings: Settings = Depends(settings),
) -> DiscoverySearchResponse:
    loader = DiscoveryConfigLoader(app_settings)
    generator = DiscoveryQueryGenerator(loader)
    provider = GoogleSearchProvider(app_settings)
    discovery_service = DiscoveryService(generator, provider)

    generated_queries = discovery_service.generate_queries(query_limit)
    if not execute:
        return DiscoverySearchResponse(
            generated_queries=generated_queries,
            discovered_urls=[],
            enqueued_count=0,
        )

    urls_by_query = await run_in_threadpool(
        discovery_service.discover_urls,
        query_limit,
        results_per_query,
    )
    queue_service = QueueService(session, app_settings)
    enqueued_count = await queue_service.enqueue_many(urls_by_query)
    discovered_urls = list(dict.fromkeys(url for urls in urls_by_query.values() for url in urls))
    logger.info("Search endpoint completed", enqueued_count=enqueued_count)
    return DiscoverySearchResponse(
        generated_queries=generated_queries,
        discovered_urls=discovered_urls,
        enqueued_count=enqueued_count,
    )


@router.get("/influencers", response_model=list[CreatorRead], tags=["influencers"])
async def influencers(
    category: str | None = None,
    city: str | None = None,
    min_followers: int | None = Query(default=None, ge=0),
    max_followers: int | None = Query(default=None, ge=0),
    verified: bool | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(db_session),
) -> list[CreatorRead]:
    filters = CreatorFilters(
        category=category,
        city=city,
        min_followers=min_followers,
        max_followers=max_followers,
        verified=verified,
        limit=limit,
        offset=offset,
    )
    creators = await CreatorRepository(session).list(filters)
    return [CreatorRead.model_validate(creator) for creator in creators]


@router.get("/stats", response_model=StatsResponse, tags=["system"])
async def stats(session: AsyncSession = Depends(db_session)) -> StatsResponse:
    return await StatsService(session).stats()


@router.post("/export/csv", tags=["exports"])
async def export_csv(
    category: str | None = None,
    city: str | None = None,
    min_followers: int | None = Query(default=None, ge=0),
    max_followers: int | None = Query(default=None, ge=0),
    verified: bool | None = None,
    session: AsyncSession = Depends(db_session),
) -> Response:
    filters = CreatorFilters(
        category=category,
        city=city,
        min_followers=min_followers,
        max_followers=max_followers,
        verified=verified,
        limit=500,
    )
    creators = await CreatorRepository(session).list(filters)
    content = CsvExportService().export(creators)
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="influencers.csv"'},
    )
