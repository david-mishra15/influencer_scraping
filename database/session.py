from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from config.settings import get_settings
from utils.logging import get_logger

logger = get_logger(__name__)

settings = get_settings()

engine: AsyncEngine = create_async_engine(
    settings.async_database_url,
    pool_size=settings.database_pool_size,
    max_overflow=settings.database_max_overflow,
    pool_timeout=settings.database_pool_timeout_seconds,
    pool_pre_ping=True,
)

# This engine is bound once, at import time, to whatever Settings() resolved
# in *this* process (get_settings() is cached process-wide with no
# invalidation -- see config/settings.py). If this process's working
# directory or environment differs from wherever migrations were run (env_file
# in Settings.model_config is a CWD-relative path), it silently binds to a
# different database with no error until a query touches a column that
# database doesn't have. Logging the resolved target -- never the password --
# makes that divergence a one-line log check instead of an untraceable
# UndefinedColumnError.
logger.info(
    "Database engine created",
    host=settings.postgres_host,
    port=settings.postgres_port,
    database=settings.postgres_db,
)

AsyncSessionFactory = async_sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionFactory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
