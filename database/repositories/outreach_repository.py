from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.outreach_log import OutreachLog, OutreachLogStatus


class OutreachRepository:
    """Database access for the outreach send audit trail."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def has_successful_outreach(self, creator_id: int) -> bool:
        result = await self._session.execute(
            select(OutreachLog.id)
            .where(
                OutreachLog.creator_id == creator_id,
                OutreachLog.status == OutreachLogStatus.SENT,
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def record(
        self,
        *,
        creator_id: int,
        recipient_email: str,
        subject: str,
        status: OutreachLogStatus,
        provider: str,
        provider_message_id: str | None = None,
        error_message: str | None = None,
    ) -> OutreachLog:
        log = OutreachLog(
            creator_id=creator_id,
            recipient_email=recipient_email,
            subject=subject,
            status=status,
            provider=provider,
            provider_message_id=provider_message_id,
            sent_at=datetime.now(UTC) if status == OutreachLogStatus.SENT else None,
            error_message=error_message,
        )
        self._session.add(log)
        await self._session.flush()
        return log

    async def list_for_creator(self, creator_id: int) -> list[OutreachLog]:
        result = await self._session.execute(
            select(OutreachLog)
            .where(OutreachLog.creator_id == creator_id)
            .order_by(OutreachLog.created_at.desc())
        )
        return list(result.scalars().all())
