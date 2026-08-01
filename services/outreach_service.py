"""Controlled, personalized outreach with a mandatory dry-run preview mode.

Eligibility (enforced in ``CreatorRepository.list_outreach_ready``):
``primary_email IS NOT NULL AND outreach_status = READY AND do_not_contact
IS FALSE``. Once a send succeeds a creator's status moves off ``READY``, so
it is never selected again by that query -- ``OutreachRepository
.has_successful_outreach`` is a second, independent check kept as defense in
depth against duplicate sends.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from database.repositories.outreach_repository import OutreachRepository
from models.creator import Creator, OutreachStatus
from models.outreach_log import OutreachLogStatus
from services.email_provider import EmailMessage, EmailProvider
from services.email_templates import EmailTemplateRenderer
from utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class OutreachPreview:
    channel_id: str
    title: str
    recipient_email: str
    subject: str
    body: str


@dataclass
class OutreachRunSummary:
    dry_run: bool
    previews: list[OutreachPreview] = field(default_factory=list)
    sent_count: int = 0
    failed_count: int = 0
    skipped_duplicate: int = 0

    def as_dict(self) -> dict:
        return {
            "dry_run": self.dry_run,
            "selected_count": len(self.previews),
            "sent_count": self.sent_count,
            "failed_count": self.failed_count,
            "skipped_duplicate": self.skipped_duplicate,
        }


class OutreachService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        provider: EmailProvider | None = None,
        creator_repository: CreatorRepository | None = None,
        outreach_repository: OutreachRepository | None = None,
        template_renderer: EmailTemplateRenderer | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._provider = provider
        self._creator_repository = creator_repository or CreatorRepository(session)
        self._outreach_repository = outreach_repository or OutreachRepository(session)
        self._template_renderer = template_renderer or EmailTemplateRenderer()

    def render_message(self, creator: Creator) -> EmailMessage:
        subject, body = self._template_renderer.render(
            name=creator.title, email=creator.primary_email or ""
        )
        return EmailMessage(to=creator.primary_email or "", subject=subject, body=body)

    async def run(self, limit: int, dry_run: bool) -> OutreachRunSummary:
        capped_limit = min(limit, self._settings.outreach_batch_limit)
        eligible = await self._creator_repository.list_outreach_ready(capped_limit)
        summary = OutreachRunSummary(dry_run=dry_run)

        for creator in eligible:
            if await self._outreach_repository.has_successful_outreach(creator.id):
                summary.skipped_duplicate += 1
                continue

            message = self.render_message(creator)
            summary.previews.append(
                OutreachPreview(
                    channel_id=creator.channel_id,
                    title=creator.title,
                    recipient_email=message.to,
                    subject=message.subject,
                    body=message.body,
                )
            )

            if dry_run:
                continue

            if self._provider is None:
                raise RuntimeError(
                    "An EmailProvider is required to send outreach outside --dry-run."
                )

            result = self._provider.send_email(message)
            creator.outreach_attempts += 1

            if result.success:
                creator.outreach_status = OutreachStatus.SENT
                creator.outreach_sent_at = datetime.now(UTC)
                await self._outreach_repository.record(
                    creator_id=creator.id,
                    recipient_email=message.to,
                    subject=message.subject,
                    status=OutreachLogStatus.SENT,
                    provider=self._provider.name,
                    provider_message_id=result.provider_message_id,
                )
                summary.sent_count += 1
            else:
                creator.outreach_status = OutreachStatus.FAILED
                await self._outreach_repository.record(
                    creator_id=creator.id,
                    recipient_email=message.to,
                    subject=message.subject,
                    status=OutreachLogStatus.FAILED,
                    provider=self._provider.name,
                    error_message=result.error_message,
                )
                summary.failed_count += 1

            await self._session.flush()

        if not dry_run:
            await self._session.commit()

        logger.info("Outreach run finished", **summary.as_dict())
        return summary
