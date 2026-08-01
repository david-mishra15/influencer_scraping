"""Email provider abstraction for outreach sending.

Kept deliberately small: one interface, one concrete SMTP implementation.
Credentials always come from ``Settings`` (environment variables) -- never
hard-coded. A Gmail-API/OAuth provider can be added later behind the same
``EmailProvider`` interface without touching ``OutreachService``.
"""

from __future__ import annotations

import smtplib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage as MimeEmailMessage

from config.settings import Settings
from utils.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    body: str


@dataclass(frozen=True)
class EmailSendResult:
    success: bool
    provider_message_id: str | None = None
    error_message: str | None = None


class EmailProvider(ABC):
    name: str

    @abstractmethod
    def send_email(self, message: EmailMessage) -> EmailSendResult:
        raise NotImplementedError


class SmtpEmailProvider(EmailProvider):
    """SMTP/TLS provider. Future providers (e.g. Gmail API with OAuth) can
    implement the same ``EmailProvider`` interface as an alternative."""

    name = "smtp"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def is_configured(self) -> bool:
        return bool(
            self._settings.outreach_smtp_host
            and self._settings.outreach_from_email
        )

    def send_email(self, message: EmailMessage) -> EmailSendResult:
        if not self.is_configured():
            return EmailSendResult(
                success=False,
                error_message=(
                    "SMTP outreach provider is not configured "
                    "(OUTREACH_SMTP_HOST/OUTREACH_FROM_EMAIL)."
                ),
            )

        mime_message = MimeEmailMessage()
        mime_message["Subject"] = message.subject
        mime_message["From"] = (
            f"{self._settings.outreach_from_name} <{self._settings.outreach_from_email}>"
        )
        mime_message["To"] = message.to
        mime_message.set_content(message.body)

        try:
            with smtplib.SMTP(
                self._settings.outreach_smtp_host, self._settings.outreach_smtp_port, timeout=30
            ) as smtp:
                if self._settings.outreach_smtp_use_tls:
                    smtp.starttls()
                if self._settings.outreach_smtp_username:
                    smtp.login(
                        self._settings.outreach_smtp_username,
                        self._settings.outreach_smtp_password,
                    )
                smtp.send_message(mime_message)
        except Exception as exc:  # noqa: BLE001 - any provider error becomes a recorded failure
            logger.exception("SMTP outreach send failed", recipient=message.to)
            return EmailSendResult(success=False, error_message=str(exc))

        return EmailSendResult(success=True)
