from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.creator import Creator
from schemas.creator import CreatorCreate, CreatorFilters


class CreatorRepository:
    """Database access for creator records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_username(self, username: str) -> Creator | None:
        result = await self._session.execute(select(Creator).where(Creator.username == username))
        return result.scalar_one_or_none()

    async def upsert(self, payload: CreatorCreate) -> Creator:
        existing = await self.get_by_username(payload.username)
        data = payload.model_dump()
        data["profile_url"] = str(data["profile_url"])
        data["last_scraped"] = data.get("last_scraped") or datetime.now(UTC)

        if existing:
            for field, value in data.items():
                setattr(existing, field, value)
            await self._session.flush()
            return existing

        creator = Creator(**data)
        self._session.add(creator)
        await self._session.flush()
        return creator

    async def list(self, filters: CreatorFilters) -> list[Creator]:
        statement = self._filtered_statement(filters).offset(filters.offset).limit(filters.limit)
        result = await self._session.execute(statement)
        return list(result.scalars().all())

    async def count(self, filters: CreatorFilters | None = None) -> int:
        statement = select(func.count(Creator.id))
        if filters:
            filtered = self._filtered_statement(filters).subquery()
            statement = select(func.count()).select_from(filtered)
        result = await self._session.execute(statement)
        return int(result.scalar_one())

    async def count_verified(self) -> int:
        result = await self._session.execute(
            select(func.count(Creator.id)).where(Creator.verified.is_(True))
        )
        return int(result.scalar_one())

    def _filtered_statement(self, filters: CreatorFilters) -> Select[tuple[Creator]]:
        statement = select(Creator).order_by(Creator.followers.desc().nullslast(), Creator.username)
        conditions = []
        if filters.category:
            conditions.append(Creator.category.ilike(f"%{filters.category}%"))
        if filters.city:
            conditions.append(Creator.city.ilike(f"%{filters.city}%"))
        if filters.min_followers is not None:
            conditions.append(Creator.followers >= filters.min_followers)
        if filters.max_followers is not None:
            conditions.append(Creator.followers <= filters.max_followers)
        if filters.verified is not None:
            conditions.append(Creator.verified.is_(filters.verified))
        return statement.where(*conditions)

    async def usernames_for_urls(self, profile_urls: Sequence[str]) -> set[str]:
        usernames = [url.rstrip("/").split("/")[-1] for url in profile_urls]
        result = await self._session.execute(select(Creator.username).where(Creator.username.in_(usernames)))
        return set(result.scalars().all())
