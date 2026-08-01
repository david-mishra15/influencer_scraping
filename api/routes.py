from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from api.dependencies import db_session, settings
from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from models.creator import GrowthTrend
from schemas.creator import CreatorFilters, CreatorRead
from schemas.discovery import DiscoverySearchResponse
from schemas.stats import StatsResponse
from services.discovery import DiscoveryQueryGenerator, DiscoveryService, YouTubeSearchProvider
from services.discovery_config import DiscoveryConfigLoader
from services.export import CreatorLeadExportService, CsvExportService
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
    provider = YouTubeSearchProvider(app_settings)
    discovery_service = DiscoveryService(generator, provider)

    generated_queries = discovery_service.generate_queries(query_limit)
    if not execute:
        return DiscoverySearchResponse(
            generated_queries=generated_queries,
            discovered_channel_ids=[],
            enqueued_count=0,
        )

    channel_ids_by_query = await run_in_threadpool(
        discovery_service.discover_channel_ids,
        query_limit,
        results_per_query,
    )
    queue_service = QueueService(session, app_settings)
    enqueued_count = await queue_service.enqueue_many(channel_ids_by_query)
    discovered_channel_ids = list(
        dict.fromkeys(
            channel_id
            for channel_ids in channel_ids_by_query.values()
            for channel_id in channel_ids
        )
    )
    logger.info("Search endpoint completed", enqueued_count=enqueued_count)
    return DiscoverySearchResponse(
        generated_queries=generated_queries,
        discovered_channel_ids=discovered_channel_ids,
        enqueued_count=enqueued_count,
    )


@router.get("/influencers", response_model=list[CreatorRead], tags=["creators"])
async def influencers(
    keyword: str | None = None,
    country: str | None = None,
    min_subscribers: int | None = Query(default=None, ge=0),
    max_subscribers: int | None = Query(default=None, ge=0),
    min_lead_score: int | None = Query(default=None, ge=0, le=100),
    min_engagement_rate: float | None = Query(default=None, ge=0),
    min_avg_views: int | None = Query(default=None, ge=0),
    growth_trend: GrowthTrend | None = Query(default=None),
    max_last_upload_days: int | None = Query(default=None, ge=0),
    min_uploads_last_90_days: int | None = Query(default=None, ge=0),
    min_health_score: int | None = Query(default=None, ge=0, le=100),
    min_authority_score: int | None = Query(default=None, ge=0, le=100),
    min_freshness_score: int | None = Query(default=None, ge=0, le=100),
    primary_topic: str | None = Query(default=None),
    topic: str | None = Query(default=None),
    min_topic_match_score: float | None = Query(default=None, ge=0, le=100),
    exclude_suspected_fake_subscribers: bool = Query(default=False),
    discovery_source: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(db_session),
) -> list[CreatorRead]:
    filters = CreatorFilters(
        keyword=keyword,
        country=country,
        min_subscribers=min_subscribers,
        max_subscribers=max_subscribers,
        min_lead_score=min_lead_score,
        min_engagement_rate=min_engagement_rate,
        min_avg_views=min_avg_views,
        growth_trend=growth_trend,
        max_last_upload_days=max_last_upload_days,
        min_uploads_last_90_days=min_uploads_last_90_days,
        min_health_score=min_health_score,
        min_authority_score=min_authority_score,
        min_freshness_score=min_freshness_score,
        primary_topic=primary_topic,
        topic=topic,
        min_topic_match_score=min_topic_match_score,
        exclude_suspected_fake_subscribers=exclude_suspected_fake_subscribers,
        discovery_source=discovery_source,
        limit=limit,
        offset=offset,
    )
    creators = await CreatorRepository(session).list(filters)
    return [CreatorRead.model_validate(creator) for creator in creators]


@router.get("/creators/search", response_model=list[CreatorRead], tags=["creators"])
async def search_creators(
    keyword: str | None = Query(default=None, description="Matches channel title/description/tag."),
    country: str | None = Query(default=None),
    min_subscribers: int | None = Query(default=None, ge=0),
    max_subscribers: int | None = Query(default=None, ge=0),
    min_lead_score: int | None = Query(default=None, ge=0, le=100),
    min_engagement_rate: float | None = Query(default=None, ge=0),
    min_avg_views: int | None = Query(default=None, ge=0),
    growth_trend: GrowthTrend | None = Query(default=None),
    max_last_upload_days: int | None = Query(default=None, ge=0),
    min_uploads_last_90_days: int | None = Query(default=None, ge=0),
    min_health_score: int | None = Query(
        default=None, ge=0, le=100, description="V2: minimum channel health score."
    ),
    min_authority_score: int | None = Query(default=None, ge=0, le=100),
    min_freshness_score: int | None = Query(default=None, ge=0, le=100),
    primary_topic: str | None = Query(
        default=None, description="V2: exact match on the creator's primary topic."
    ),
    topic: str | None = Query(
        default=None, description="V2: matches primary, secondary or any detected topic."
    ),
    min_topic_match_score: float | None = Query(default=None, ge=0, le=100),
    exclude_suspected_fake_subscribers: bool = Query(
        default=False, description="V2: drop channels flagged by fake-subscriber detection."
    ),
    discovery_source: str | None = Query(
        default=None, description="V2: 'video_search' or 'channel_search'."
    ),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(db_session),
) -> list[CreatorRead]:
    """Search creators already stored in PostgreSQL (does not call the YouTube API)."""
    filters = CreatorFilters(
        keyword=keyword,
        country=country,
        min_subscribers=min_subscribers,
        max_subscribers=max_subscribers,
        min_lead_score=min_lead_score,
        min_engagement_rate=min_engagement_rate,
        min_avg_views=min_avg_views,
        growth_trend=growth_trend,
        max_last_upload_days=max_last_upload_days,
        min_uploads_last_90_days=min_uploads_last_90_days,
        min_health_score=min_health_score,
        min_authority_score=min_authority_score,
        min_freshness_score=min_freshness_score,
        primary_topic=primary_topic,
        topic=topic,
        min_topic_match_score=min_topic_match_score,
        exclude_suspected_fake_subscribers=exclude_suspected_fake_subscribers,
        discovery_source=discovery_source,
        limit=limit,
        offset=offset,
    )
    creators = await CreatorRepository(session).list(filters)
    return [CreatorRead.model_validate(creator) for creator in creators]


@router.get("/stats", response_model=StatsResponse, tags=["system"])
async def stats(session: AsyncSession = Depends(db_session)) -> StatsResponse:
    return await StatsService(session).stats()


@router.get("/export/csv", tags=["exports"])
@router.post("/export/csv", tags=["exports"])
async def export_csv(
    keyword: str | None = None,
    country: str | None = None,
    min_subscribers: int | None = Query(default=None, ge=0),
    max_subscribers: int | None = Query(default=None, ge=0),
    min_lead_score: int | None = Query(default=None, ge=0, le=100),
    min_engagement_rate: float | None = Query(default=None, ge=0),
    min_avg_views: int | None = Query(default=None, ge=0),
    growth_trend: GrowthTrend | None = Query(default=None),
    max_last_upload_days: int | None = Query(default=None, ge=0),
    min_uploads_last_90_days: int | None = Query(default=None, ge=0),
    min_health_score: int | None = Query(default=None, ge=0, le=100),
    min_authority_score: int | None = Query(default=None, ge=0, le=100),
    min_freshness_score: int | None = Query(default=None, ge=0, le=100),
    primary_topic: str | None = Query(default=None),
    topic: str | None = Query(default=None),
    min_topic_match_score: float | None = Query(default=None, ge=0, le=100),
    exclude_suspected_fake_subscribers: bool = Query(default=False),
    discovery_source: str | None = Query(default=None),
    include_v2_columns: bool = Query(
        default=False,
        description=(
            "Append the V2 discovery-intelligence columns. Off by default so "
            "the existing CSV contract is byte-for-byte unchanged."
        ),
    ),
    session: AsyncSession = Depends(db_session),
) -> Response:
    filters = CreatorFilters(
        keyword=keyword,
        country=country,
        min_subscribers=min_subscribers,
        max_subscribers=max_subscribers,
        min_lead_score=min_lead_score,
        min_engagement_rate=min_engagement_rate,
        min_avg_views=min_avg_views,
        growth_trend=growth_trend,
        max_last_upload_days=max_last_upload_days,
        min_uploads_last_90_days=min_uploads_last_90_days,
        min_health_score=min_health_score,
        min_authority_score=min_authority_score,
        min_freshness_score=min_freshness_score,
        primary_topic=primary_topic,
        topic=topic,
        min_topic_match_score=min_topic_match_score,
        exclude_suspected_fake_subscribers=exclude_suspected_fake_subscribers,
        discovery_source=discovery_source,
    )
    creators = await CreatorRepository(session).list_all(filters)
    content = (
        CreatorLeadExportService().export_v2(creators)
        if include_v2_columns
        else CsvExportService().export(creators)
    )
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="youtube-creators.csv"'},
    )
