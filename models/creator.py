from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, ReprMixin, TimestampMixin


class Creator(Base, TimestampMixin, ReprMixin):
    __tablename__ = "creators"
    __repr_attrs__ = ("id", "username", "followers")

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    profile_url: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    followers: Mapped[int | None] = mapped_column(Integer)
    following: Mapped[int | None] = mapped_column(Integer)
    posts: Mapped[int | None] = mapped_column(Integer)
    bio: Mapped[str | None] = mapped_column(Text)
    profile_image_url: Mapped[str | None] = mapped_column(String(1000))
    category: Mapped[str | None] = mapped_column(String(160))
    city: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str] = mapped_column(String(120), nullable=False, default="India")
    email: Mapped[str | None] = mapped_column(String(320))
    website: Mapped[str | None] = mapped_column(String(500))
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    business_account: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    language: Mapped[str | None] = mapped_column(String(80))
    last_post: Mapped[date | None] = mapped_column(Date)
    last_scraped: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("followers IS NULL OR followers >= 0", name="followers_non_negative"),
        CheckConstraint("following IS NULL OR following >= 0", name="following_non_negative"),
        CheckConstraint("posts IS NULL OR posts >= 0", name="posts_non_negative"),
        Index("ix_creators_username_lower", "username"),
        Index("ix_creators_followers", "followers"),
        Index("ix_creators_location", "country", "state", "city"),
        Index("ix_creators_category", "category"),
        Index("ix_creators_last_scraped", "last_scraped"),
    )
