from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database.repositories.quota_repository import QuotaRepository


class QuotaTracker:
    """Tracks the application's own estimated usage of expensive YouTube
    ``search.list`` requests against a configurable daily safety budget.

    This is NOT the same as Google's actual quota balance -- the YouTube Data
    API does not expose remaining-quota information. This tracker only
    estimates the application's own request volume so the automated runner
    can stop cleanly before it burns through a conservative, self-imposed
    daily limit. ``channels.list`` statistics lookups are intentionally not
    counted here, since only ``search.list`` calls are expensive (100 quota
    units vs. ~1 for a channels lookup).
    """

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._repository = QuotaRepository(session)
        self._settings = settings

    async def used_today(self) -> int:
        return await self._repository.get_used(date.today())

    async def remaining_today(self) -> int:
        used = await self.used_today()
        return max(self._settings.discovery_daily_search_request_budget - used, 0)

    async def has_budget(self) -> bool:
        return await self.remaining_today() > 0

    async def record_usage(self, count: int = 1) -> int:
        return await self._repository.increment(date.today(), count)
