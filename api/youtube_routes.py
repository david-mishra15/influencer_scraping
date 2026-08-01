from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from api.dependencies import db_session, settings
from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from models.creator import Creator
from services.creator_pipeline import CreatorDiscoveryPipeline
from services.creator_pipeline_v2 import (
    V2_DISCOVERY_SOURCE_CHANNEL_SEARCH,
    V2_DISCOVERY_SOURCE_VIDEO_SEARCH,
    CreatorDiscoveryPipelineV2,
)
from services.video_discovery import VideoFirstDiscoveryService
from services.youtube_discovery import YouTubeDiscoveryService
from utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/youtube", tags=["youtube"])


def _serialize_creator(creator: Creator) -> dict:
    return {
        "channel_id": creator.channel_id,
        "channel_url": creator.channel_url,
        "title": creator.title,
        "description": creator.description,
        "subscriber_count": creator.subscriber_count,
        "video_count": creator.video_count,
        "view_count": creator.view_count,
        "thumbnail": creator.thumbnail,
        "published_at": creator.published_at,
        "discovered_keyword": creator.keyword,
        "avg_views": creator.avg_views,
        "engagement_rate": creator.engagement_rate,
        "last_upload_date": creator.last_upload_date.isoformat() if creator.last_upload_date else None,
        "last_upload_days": creator.last_upload_days,
        "uploads_last_90_days": creator.uploads_last_90_days,
        "growth_trend": creator.growth_trend.value if creator.growth_trend else None,
        "lead_score": creator.lead_score,
        # --- V2 discovery intelligence ---
        # Always present in the payload; NULL for creators discovered under
        # V1, so existing consumers see the same keys they always did plus
        # additive ones they can ignore.
        "lead_score_version": creator.lead_score_version,
        "discovery_source": creator.discovery_source,
        "health_score": creator.health_score,
        "subscriber_view_ratio": creator.subscriber_view_ratio,
        "is_suspected_fake_subscribers": creator.is_suspected_fake_subscribers,
        "authority_score": creator.authority_score,
        "freshness_score": creator.freshness_score,
        "median_views": creator.median_views,
        "view_consistency": creator.view_consistency,
        "upload_frequency_per_month": creator.upload_frequency_per_month,
        "interaction_rate": creator.interaction_rate,
        "primary_topic": creator.primary_topic,
        "secondary_topic": creator.secondary_topic,
        "topic_confidence": creator.topic_confidence,
        "all_topics": creator.all_topics,
        "topic_match_score": creator.topic_match_score,
    }


@router.get("/search")
async def youtube_search(
    response: Response,
    keyword: str = Query(..., min_length=1),
    limit: int | None = Query(default=None, ge=1, le=50),
    page_token: str | None = Query(
        default=None, description="nextPageToken from a previous call, to continue discovery."
    ),
    desired_topic: str | None = Query(
        default=None,
        description=(
            "V2 only: prefer creators who actually publish about this topic "
            "rather than merely ranking for the keyword. Defaults to "
            "DESIRED_TOPIC."
        ),
    ),
    app_settings: Settings = Depends(settings),
    session: AsyncSession = Depends(db_session),
) -> list[dict]:
    max_channels = limit or app_settings.youtube_max_results
    repository = CreatorRepository(session)

    # V1 and V2 differ only in which search call is made and which pipeline
    # processes the result; the request/response contract is identical, so an
    # existing client sees no change beyond the additive V2 response fields.
    if app_settings.discovery_v2_enabled:
        video_service = VideoFirstDiscoveryService(app_settings)
        search_call = (
            video_service.search_video_channel_ids
            if app_settings.v2_video_first_active
            else video_service.search_channels_page
        )
        channel_ids, next_page_token = await run_in_threadpool(
            search_call, keyword, page_token, max_channels
        )
        pipeline: CreatorDiscoveryPipeline = CreatorDiscoveryPipelineV2(
            app_settings,
            youtube_discovery=video_service,
            creator_repository=repository,
            desired_topic=desired_topic,
            discovery_source=(
                V2_DISCOVERY_SOURCE_VIDEO_SEARCH
                if app_settings.v2_video_first_active
                else V2_DISCOVERY_SOURCE_CHANNEL_SEARCH
            ),
        )
    else:
        service = YouTubeDiscoveryService(app_settings)
        channel_ids, next_page_token = await run_in_threadpool(
            service.search_channels_page, keyword, page_token, max_channels
        )
        pipeline = CreatorDiscoveryPipeline(
            app_settings, youtube_discovery=service, creator_repository=repository
        )

    outcomes = await pipeline.process_channel_ids(channel_ids, keyword)
    await session.commit()

    saved_creators = [outcome.creator for outcome in outcomes if outcome.saved and outcome.creator]

    if next_page_token:
        response.headers["X-Next-Page-Token"] = next_page_token

    logger.info(
        "YouTube search persisted channels",
        keyword=keyword,
        discovered=len(channel_ids),
        saved=len(saved_creators),
        has_next_page=bool(next_page_token),
        v2_enabled=app_settings.discovery_v2_enabled,
    )
    return [_serialize_creator(creator) for creator in saved_creators]
