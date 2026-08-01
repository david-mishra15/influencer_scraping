from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI

from api.routes import router
from api.youtube_routes import router as youtube_router
from api.discovery_jobs_routes import router as discovery_jobs_router
from config.settings import get_settings
from utils.logging import configure_logging, get_logger

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logger.info("Application startup", app=settings.app_name, environment=settings.environment)
    yield
    logger.info("Application shutdown", app=settings.app_name)


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    return {"status": "ok", "environment": settings.environment}


app.include_router(router, prefix=settings.api_v1_prefix)
app.include_router(youtube_router, prefix=settings.api_v1_prefix)
app.include_router(discovery_jobs_router, prefix=settings.api_v1_prefix)
