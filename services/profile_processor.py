from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from database.repositories.queue_repository import QueueRepository
from scraper.client import InstagramProfileClient
from scraper.profile_parser import InstagramProfileParser
from schemas.creator import CreatorCreate
from services.discovery_config import DiscoveryConfigLoader
from services.validation import CreatorValidator
from utils.logging import get_logger

logger = get_logger(__name__)


class ProfileProcessor:
    """Processes one queued Instagram profile URL through fetch, parse, validate, and persist."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        client: InstagramProfileClient,
        parser: InstagramProfileParser,
        validator: CreatorValidator,
    ) -> None:
        self._session = session
        self._settings = settings
        self._client = client
        self._parser = parser
        self._validator = validator
        self._queue_repository = QueueRepository(session)
        self._creator_repository = CreatorRepository(session)

    async def process_next(self) -> bool:
        item = await self._queue_repository.dequeue()
        if item is None:
            logger.info("No queued profile available")
            await self._session.commit()
            return False

        try:
            html = self._client.fetch_profile_html(item.profile_url)
            parsed = self._parser.parse(html, item.profile_url)
            validation = self._validator.validate(parsed)
            if not validation.accepted:
                await self._queue_repository.mark_failed(item, validation.reason or "validation failed")
                await self._session.commit()
                logger.info(
                    "Profile rejected by validation",
                    profile_url=item.profile_url,
                    reason=validation.reason,
                )
                return True

            category, city, state = self._context_from_source_query(item.source_query)
            await self._creator_repository.upsert(
                CreatorCreate(
                    username=parsed.username,
                    profile_url=parsed.profile_url,
                    followers=parsed.followers,
                    following=parsed.following,
                    posts=parsed.posts,
                    bio=parsed.bio,
                    profile_image_url=parsed.profile_image_url,
                    category=category,
                    city=city,
                    state=state,
                    website=parsed.website,
                    verified=parsed.verified,
                    business_account=parsed.business_account,
                    country="India",
                    last_scraped=parsed.last_scraped,
                )
            )
            await self._queue_repository.mark_completed(item)
            await self._session.commit()
            logger.info("Profile processed successfully", profile_url=item.profile_url)
            return True
        except Exception as exc:
            await self._queue_repository.retry(item, str(exc), self._settings.scrape_retry_backoff_seconds)
            await self._session.commit()
            logger.exception("Profile processing failed", profile_url=item.profile_url)
            return True

    def _context_from_source_query(self, source_query: str | None) -> tuple[str | None, str | None, str | None]:
        if not source_query:
            return None, None, None

        category = None
        if '"' in source_query:
            parts = source_query.split('"')
            if len(parts) >= 3:
                category = parts[1]

        loader = DiscoveryConfigLoader(self._settings)
        city = next((value for value in loader.cities() if value.lower() in source_query.lower()), None)
        state = next((value for value in loader.states() if value.lower() in source_query.lower()), None)
        return category, city, state
