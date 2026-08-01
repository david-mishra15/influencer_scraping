from datetime import date as date_type

from sqlalchemy import Date, Integer
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, ReprMixin, TimestampMixin


class DiscoveryQuotaUsage(Base, TimestampMixin, ReprMixin):
    """Tracks the application's own estimated daily usage of expensive YouTube
    ``search.list`` requests.

    This is a self-imposed safety budget, not a reflection of Google's actual
    remaining API quota (which the API does not expose). One row per calendar
    date; ``search_requests_used`` is incremented atomically before/after each
    search request the automated runner makes.
    """

    __tablename__ = "discovery_quota_usage"
    __repr_attrs__ = ("id", "usage_date", "search_requests_used")

    id: Mapped[int] = mapped_column(primary_key=True)
    usage_date: Mapped[date_type] = mapped_column(Date, nullable=False, unique=True)
    search_requests_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
