from sqlalchemy.ext.asyncio import AsyncSession

from database.repositories.creator_repository import CreatorRepository
from schemas.creator import CreatorCreate, CreatorFilters


class CreatorService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repository = CreatorRepository(session)

    async def upsert(self, payload: CreatorCreate) -> None:
        await self._repository.upsert(payload)
        await self._session.commit()

    async def list(self, filters: CreatorFilters):
        return await self._repository.list(filters)

    async def count(self, filters: CreatorFilters | None = None) -> int:
        return await self._repository.count(filters)
