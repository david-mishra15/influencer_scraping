from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.creator import Creator, EmailSource, ManualReviewStatus, OutreachStatus
from schemas.creator import CreatorCreate, CreatorFilters


class CreatorRepository:
    """Database access for creator records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_channel_id(self, channel_id: str) -> Creator | None:
        result = await self._session.execute(select(Creator).where(Creator.channel_id == channel_id))
        return result.scalar_one_or_none()

    async def upsert(self, payload: CreatorCreate) -> Creator:
        existing = await self.get_by_channel_id(payload.channel_id)
        data = payload.model_dump()
        data["channel_url"] = str(data["channel_url"])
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

    async def list_all(self, filters: CreatorFilters | None = None) -> list[Creator]:
        """Return every matching creator, ignoring pagination. Used for full CSV exports."""
        statement = self._filtered_statement(filters) if filters else select(Creator)
        result = await self._session.execute(statement)
        return list(result.scalars().all())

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
        return 0

    async def count_with_contact_email(self) -> int:
        result = await self._session.execute(
            select(func.count(Creator.id)).where(Creator.contact_email.is_not(None))
        )
        return int(result.scalar_one())

    def _filtered_statement(self, filters: CreatorFilters) -> Select[tuple[Creator]]:
        statement = select(Creator).order_by(
            Creator.lead_score.desc(),
            Creator.subscriber_count.desc().nullslast(),
            Creator.title,
        )
        conditions = []
        if filters.keyword:
            term = f"%{filters.keyword}%"
            conditions.append(
                or_(
                    Creator.keyword.ilike(term),
                    Creator.title.ilike(term),
                    Creator.description.ilike(term),
                )
            )
        if filters.country:
            conditions.append(Creator.country == filters.country)
        if filters.min_subscribers is not None:
            conditions.append(Creator.subscriber_count >= filters.min_subscribers)
        if filters.max_subscribers is not None:
            conditions.append(Creator.subscriber_count <= filters.max_subscribers)
        if filters.min_lead_score is not None:
            conditions.append(Creator.lead_score >= filters.min_lead_score)
        if filters.min_engagement_rate is not None:
            conditions.append(Creator.engagement_rate >= filters.min_engagement_rate)
        if filters.min_avg_views is not None:
            conditions.append(Creator.avg_views >= filters.min_avg_views)
        if filters.growth_trend is not None:
            conditions.append(Creator.growth_trend == filters.growth_trend)
        if filters.max_last_upload_days is not None:
            conditions.append(Creator.last_upload_days <= filters.max_last_upload_days)
        if filters.min_uploads_last_90_days is not None:
            conditions.append(Creator.uploads_last_90_days >= filters.min_uploads_last_90_days)

        # --- V2 filters ---
        if filters.min_health_score is not None:
            conditions.append(Creator.health_score >= filters.min_health_score)
        if filters.min_authority_score is not None:
            conditions.append(Creator.authority_score >= filters.min_authority_score)
        if filters.min_freshness_score is not None:
            conditions.append(Creator.freshness_score >= filters.min_freshness_score)
        if filters.primary_topic:
            conditions.append(Creator.primary_topic == filters.primary_topic)
        if filters.topic:
            # Matches a creator whose primary OR secondary OR any detected
            # topic is the requested one, so multi-topic creators (Feature 7)
            # are findable by every domain they actually cover, not just their
            # strongest one.
            term = f"%{filters.topic}%"
            conditions.append(
                or_(
                    Creator.primary_topic.ilike(term),
                    Creator.secondary_topic.ilike(term),
                    Creator.all_topics.ilike(term),
                )
            )
        if filters.min_topic_match_score is not None:
            conditions.append(Creator.topic_match_score >= filters.min_topic_match_score)
        if filters.exclude_suspected_fake_subscribers:
            conditions.append(Creator.is_suspected_fake_subscribers.is_(False))
        if filters.discovery_source:
            conditions.append(Creator.discovery_source == filters.discovery_source)
        return statement.where(*conditions)

    async def channel_ids_for_urls(self, channel_urls: Sequence[str]) -> set[str]:
        result = await self._session.execute(
            select(Creator.channel_id).where(Creator.channel_url.in_(channel_urls))
        )
        return set(result.scalars().all())

    # --- Lead lifecycle -----------------------------------------------------
    # These mutate only the lifecycle columns below and are always called
    # directly (never through `upsert`, which fully overwrites a creator from
    # discovery-pipeline payloads and would otherwise wipe out manual review /
    # outreach progress on every re-discovery).

    async def mark_email_discovered(self, creator: Creator, source: EmailSource) -> None:
        """Advances manual-review/outreach status when discovery finds a
        contact email. Never downgrades a status already moved past its
        default (e.g. a creator a human already marked REVIEWED/SENT keeps
        that status even if re-discovered)."""
        creator.email_source = source
        if creator.manual_review_status == ManualReviewStatus.PENDING:
            creator.manual_review_status = ManualReviewStatus.NOT_REQUIRED
        if not creator.do_not_contact and creator.outreach_status == OutreachStatus.NOT_READY:
            creator.outreach_status = OutreachStatus.READY
        await self._session.flush()

    async def apply_manual_email(self, creator: Creator, email: str) -> None:
        """Records a manually-researched email from the CSV import workflow."""
        creator.primary_email = email
        creator.email_source = EmailSource.MANUAL
        creator.manual_review_status = ManualReviewStatus.REVIEWED
        creator.manual_reviewed_at = datetime.now(UTC)
        if not creator.do_not_contact and creator.outreach_status == OutreachStatus.NOT_READY:
            creator.outreach_status = OutreachStatus.READY
        await self._session.flush()

    async def mark_manual_review_status(self, creator: Creator, status: ManualReviewStatus) -> None:
        creator.manual_review_status = status
        creator.manual_reviewed_at = datetime.now(UTC)
        await self._session.flush()

    # --- Exports / outreach selection ---------------------------------------

    async def list_for_export(
        self,
        *,
        from_date: date | None = None,
        to_date: date | None = None,
        with_email: bool | None = None,
        manual_review_pending: bool = False,
        outreach_ready: bool = False,
    ) -> list[Creator]:
        statement = select(Creator).order_by(Creator.created_at.desc())
        conditions = []
        if from_date is not None:
            # created_at/updated_at are TIMESTAMP WITHOUT TIME ZONE (see
            # TimestampMixin) -- server_default=func.now() writes naive UTC,
            # so bounds must be naive too or asyncpg rejects the parameter.
            start = datetime.combine(from_date, time.min)
            conditions.append(Creator.created_at >= start)
        if to_date is not None:
            end = datetime.combine(to_date, time.min) + timedelta(days=1)
            conditions.append(Creator.created_at < end)
        if with_email is True:
            conditions.append(Creator.primary_email.is_not(None))
        elif with_email is False:
            conditions.append(Creator.primary_email.is_(None))
        if manual_review_pending:
            conditions.append(Creator.manual_review_status == ManualReviewStatus.PENDING)
        if outreach_ready:
            conditions.append(Creator.outreach_status == OutreachStatus.READY)
        if conditions:
            statement = statement.where(*conditions)
        result = await self._session.execute(statement)
        return list(result.scalars().all())

    async def list_outreach_ready(self, limit: int) -> list[Creator]:
        """Creators eligible for a real send: a known email, explicitly READY,
        not opted out. Once a send succeeds the status moves off READY, so a
        creator already emailed is never selected again by this query."""
        statement = (
            select(Creator)
            .where(
                Creator.primary_email.is_not(None),
                Creator.outreach_status == OutreachStatus.READY,
                Creator.do_not_contact.is_(False),
            )
            .order_by(Creator.created_at)
            .limit(limit)
        )
        result = await self._session.execute(statement)
        return list(result.scalars().all())
