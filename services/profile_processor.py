from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from database.repositories.queue_repository import QueueRepository
from services.creator_pipeline import CreatorDiscoveryPipeline
from services.youtube_discovery import YouTubeDiscoveryService
from utils.logging import get_logger

logger = get_logger(__name__)


class ProfileProcessor:
    """Processes one queued YouTube channel ID through the shared discovery
    pipeline (fetch, quality filter, score, persist)."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        youtube_discovery: YouTubeDiscoveryService | None = None,
        queue_repository: QueueRepository | None = None,
        creator_repository: CreatorRepository | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._youtube_discovery = youtube_discovery or YouTubeDiscoveryService(settings)
        self._queue_repository = queue_repository or QueueRepository(session)
        self._creator_repository = creator_repository or CreatorRepository(session)
        self._pipeline = CreatorDiscoveryPipeline(
            settings,
            youtube_discovery=self._youtube_discovery,
            creator_repository=self._creator_repository,
        )

    async def process_next(self) -> bool:
        item = await self._queue_repository.dequeue()
        if item is None:
            logger.info("No queued channel available")
            await self._session.commit()
            return False

        try:
            outcomes = await self._pipeline.process_channel_ids(
                [item.channel_id], item.keyword or ""
            )
            outcome = outcomes[0] if outcomes else None

            if outcome is None:
                await self._queue_repository.mark_failed(
                    item, "channel not found or processing failed"
                )
                await self._session.commit()
                logger.info("Queued channel not found", channel_id=item.channel_id)
                return True

            if not outcome.saved:
                await self._queue_repository.mark_failed(
                    item, outcome.rejected_reason or "rejected"
                )
                await self._session.commit()
                logger.info(
                    "Queued channel rejected by filters",
                    channel_id=item.channel_id,
                    reason=outcome.rejected_reason,
                )
                return True

            await self._queue_repository.mark_completed(item)
            await self._session.commit()
            logger.info("Channel processed successfully", channel_id=item.channel_id)
            return True
        except Exception as exc:
            await self._queue_repository.retry(
                item, str(exc), self._settings.scrape_retry_backoff_seconds
            )
            await self._session.commit()
            logger.exception("Channel processing failed", channel_id=item.channel_id)
            return True
