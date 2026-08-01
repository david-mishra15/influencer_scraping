from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, ReprMixin, TimestampMixin


class SearchJobStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    QUOTA_EXHAUSTED = "quota_exhausted"


class DiscoverySearchJob(Base, TimestampMixin, ReprMixin):
    """A persistent, resumable discovery query.

    One row per generated ``{category} {city|state}`` search query. Tracks the
    YouTube ``nextPageToken`` cursor and current page so an automated runner can
    stop and resume pagination for a query across process restarts without ever
    re-requesting a page that was already processed.
    """

    __tablename__ = "discovery_search_jobs"
    __repr_attrs__ = ("id", "query", "status", "current_page")

    id: Mapped[int] = mapped_column(primary_key=True)
    query: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    category: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(200))
    state: Mapped[str | None] = mapped_column(String(200))

    status: Mapped[SearchJobStatus] = mapped_column(
        Enum(
            SearchJobStatus,
            name="search_job_status",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=SearchJobStatus.PENDING,
    )

    next_page_token: Mapped[str | None] = mapped_column(String(500))
    current_page: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=3)

    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)

    discovered_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    saved_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_discovery_search_jobs_status", "status"),
        Index("ix_discovery_search_jobs_category", "category"),
        Index("ix_discovery_search_jobs_city", "city"),
        Index("ix_discovery_search_jobs_created_at", "created_at"),
    )
