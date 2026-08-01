from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from models.quota_usage import DiscoveryQuotaUsage


class QuotaRepository:
    """Database access for the application's self-tracked daily search-request
    usage counter."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_used(self, usage_date: date) -> int:
        result = await self._session.execute(
            select(DiscoveryQuotaUsage.search_requests_used).where(
                DiscoveryQuotaUsage.usage_date == usage_date
            )
        )
        value = result.scalar_one_or_none()
        return value or 0

    async def increment(self, usage_date: date, count: int = 1) -> int:
        """Atomically add ``count`` to today's usage row (creating it if
        needed) and return the new total."""
        statement = (
            insert(DiscoveryQuotaUsage)
            .values(usage_date=usage_date, search_requests_used=count)
            .on_conflict_do_update(
                index_elements=[DiscoveryQuotaUsage.usage_date],
                set_={
                    "search_requests_used": DiscoveryQuotaUsage.search_requests_used + count,
                },
            )
            .returning(DiscoveryQuotaUsage.search_requests_used)
        )
        result = await self._session.execute(statement)
        await self._session.flush()
        return int(result.scalar_one())
