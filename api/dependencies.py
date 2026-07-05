from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings, get_settings
from database.session import get_db_session


async def db_session() -> AsyncIterator[AsyncSession]:
    async for session in get_db_session():
        yield session


def settings() -> Settings:
    return get_settings()
