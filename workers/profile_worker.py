import asyncio

from config.settings import get_settings
from database.session import AsyncSessionFactory
from scraper.client import InstagramProfileClient
from scraper.profile_parser import InstagramProfileParser
from services.profile_processor import ProfileProcessor
from services.validation import CreatorValidator
from utils.logging import configure_logging, get_logger

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)


async def run_once() -> bool:
    async with AsyncSessionFactory() as session:
        processor = ProfileProcessor(
            session=session,
            settings=settings,
            client=InstagramProfileClient(settings),
            parser=InstagramProfileParser(),
            validator=CreatorValidator(settings),
        )
        return await processor.process_next()


async def run_forever(poll_interval_seconds: int = 10) -> None:
    logger.info("Profile worker started")
    while True:
        processed = await run_once()
        if not processed:
            await asyncio.sleep(poll_interval_seconds)


if __name__ == "__main__":
    asyncio.run(run_forever())
