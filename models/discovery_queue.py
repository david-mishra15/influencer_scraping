from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, ReprMixin, TimestampMixin


class QueueStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class DiscoveryQueueItem(Base, TimestampMixin, ReprMixin):
    __tablename__ = "discovery_queue"
    __repr_attrs__ = ("id", "profile_url", "status")

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_url: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    source_query: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[QueueStatus] = mapped_column(
        Enum(
            QueueStatus,
            name="queue_status",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=QueueStatus.PENDING,
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_discovery_queue_status_retry", "status", "next_retry_at"),
        Index("ix_discovery_queue_locked_at", "locked_at"),
        Index("ix_discovery_queue_created_at", "created_at"),
    )
