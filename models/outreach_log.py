from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, ReprMixin, TimestampMixin


class OutreachLogStatus(StrEnum):
    SENT = "sent"
    FAILED = "failed"


class OutreachLog(Base, TimestampMixin, ReprMixin):
    """Audit trail of every outreach send attempt.

    One row per attempt (not per creator), so a creator can be looked up for
    "has this creator already been emailed / when / with which address / did
    it succeed" without relying solely on the mutable ``creators`` row.
    """

    __tablename__ = "outreach_logs"
    __repr_attrs__ = ("id", "creator_id", "status")

    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = mapped_column(
        ForeignKey("creators.id", ondelete="CASCADE"), nullable=False
    )
    recipient_email: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[OutreachLogStatus] = mapped_column(
        Enum(
            OutreachLogStatus,
            name="outreach_log_status",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(300))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_outreach_logs_creator_id", "creator_id"),
        Index("ix_outreach_logs_status", "status"),
        Index("ix_outreach_logs_created_at", "created_at"),
    )
