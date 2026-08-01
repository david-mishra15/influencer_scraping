"""CSV-driven outreach test mode.

A second, isolated recipient source for ``scripts/run_outreach.py``: reads
``name,email`` rows from a CSV file and sends through the exact same
``EmailProvider`` and ``templates/`` files as the production, database-backed
``OutreachService`` -- but this module has no knowledge of PostgreSQL at all.
Its constructor doesn't even accept a session or repository, so there is no
way for CSV mode to read/write ``creators`` or ``outreach_logs``, or to
require/touch ``outreach_status``. Intended for local test sends (e.g. to
yourself or friends) before running the real workflow.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from services.email_provider import EmailMessage, EmailProvider
from services.email_templates import EmailTemplateRenderer
from utils.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class CsvRecipient:
    name: str
    email: str


@dataclass
class CsvOutreachPreview:
    name: str
    email: str
    subject: str
    body: str


@dataclass
class CsvOutreachSummary:
    dry_run: bool
    previews: list[CsvOutreachPreview] = field(default_factory=list)
    sent_count: int = 0
    failed_count: int = 0

    def as_dict(self) -> dict:
        return {
            "dry_run": self.dry_run,
            "selected_count": len(self.previews),
            "sent_count": self.sent_count,
            "failed_count": self.failed_count,
        }


def read_csv_recipients(path: Path) -> list[CsvRecipient]:
    """Reads ``name,email`` rows. This is the entire "recipient source" for
    CSV mode -- rows with no email are skipped; a blank name falls back to
    the email address."""
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        recipients = []
        for row in reader:
            email = (row.get("email") or "").strip()
            if not email:
                continue
            name = (row.get("name") or "").strip() or email
            recipients.append(CsvRecipient(name=name, email=email))
        return recipients


class CsvOutreachService:
    """Renders + sends to a fixed list of CSV recipients. Shares
    ``EmailProvider``/``EmailTemplateRenderer`` with ``OutreachService`` --
    everything after recipient selection (templates, SMTP sending) is the
    same code, just with no database repositories in the picture.
    """

    def __init__(
        self,
        provider: EmailProvider | None,
        template_renderer: EmailTemplateRenderer | None = None,
    ) -> None:
        self._provider = provider
        self._template_renderer = template_renderer or EmailTemplateRenderer()

    def run(self, recipients: list[CsvRecipient], dry_run: bool) -> CsvOutreachSummary:
        summary = CsvOutreachSummary(dry_run=dry_run)

        for recipient in recipients:
            subject, body = self._template_renderer.render(
                name=recipient.name, email=recipient.email
            )
            message = EmailMessage(to=recipient.email, subject=subject, body=body)
            summary.previews.append(
                CsvOutreachPreview(
                    name=recipient.name, email=recipient.email, subject=subject, body=body
                )
            )

            if dry_run:
                continue

            if self._provider is None:
                raise RuntimeError(
                    "An EmailProvider is required to send outreach outside --dry-run."
                )

            result = self._provider.send_email(message)
            if result.success:
                summary.sent_count += 1
            else:
                summary.failed_count += 1
                logger.warning(
                    "CSV outreach send failed",
                    recipient=recipient.email,
                    error=result.error_message,
                )

        logger.info("CSV outreach run finished", **summary.as_dict())
        return summary
