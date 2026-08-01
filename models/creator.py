from datetime import datetime
from enum import StrEnum

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, ReprMixin, TimestampMixin


class EmailSource(StrEnum):
    DESCRIPTION = "description"
    WEBSITE = "website"
    MANUAL = "manual"


class GrowthTrend(StrEnum):
    GROWING = "growing"
    STABLE = "stable"
    DECLINING = "declining"
    UNKNOWN = "unknown"


class ManualReviewStatus(StrEnum):
    PENDING = "pending"
    REVIEWED = "reviewed"
    EMAIL_NOT_FOUND = "email_not_found"
    NOT_REQUIRED = "not_required"


class OutreachStatus(StrEnum):
    NOT_READY = "not_ready"
    READY = "ready"
    SENT = "sent"
    FAILED = "failed"
    REPLIED = "replied"
    DO_NOT_CONTACT = "do_not_contact"


class Creator(Base, TimestampMixin, ReprMixin):
    __tablename__ = "creators"
    __repr_attrs__ = ("id", "channel_id", "subscriber_count")

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    channel_url: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    subscriber_count: Mapped[int | None] = mapped_column(Integer)
    video_count: Mapped[int | None] = mapped_column(Integer)
    view_count: Mapped[int | None] = mapped_column(Integer)
    thumbnail: Mapped[str | None] = mapped_column(String(1000))
    published_at: Mapped[str | None] = mapped_column(String(80))
    keyword: Mapped[str | None] = mapped_column(String(300))
    country: Mapped[str] = mapped_column(String(120), nullable=False, default="India")
    last_scraped: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # --- Quality metrics / lead scoring -----------------------------------------
    avg_views: Mapped[int | None] = mapped_column(Integer)
    engagement_rate: Mapped[float | None] = mapped_column(Float)
    last_upload_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_upload_days: Mapped[int | None] = mapped_column(Integer)
    uploads_last_90_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    growth_trend: Mapped[GrowthTrend | None] = mapped_column(
        Enum(
            GrowthTrend,
            name="growth_trend",
            values_callable=lambda enum: [item.value for item in enum],
        )
    )
    lead_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # --- V2 discovery intelligence ----------------------------------------------
    # Every column here is nullable (or defaulted) and written only by the V2
    # pipeline. Rows discovered under V1 simply leave them NULL, so enabling
    # V2 never invalidates existing data and disabling it never breaks a row.

    # Video quality analysis (V2 Feature 3)
    median_views: Mapped[int | None] = mapped_column(Integer)
    view_consistency: Mapped[float | None] = mapped_column(Float)
    upload_frequency_per_month: Mapped[float | None] = mapped_column(Float)
    avg_upload_gap_days: Mapped[float | None] = mapped_column(Float)
    max_upload_gap_days: Mapped[int | None] = mapped_column(Integer)
    interaction_rate: Mapped[float | None] = mapped_column(Float)

    # Channel health + fake subscriber detection (V2 Features 4 & 5)
    health_score: Mapped[int | None] = mapped_column(Integer)
    subscriber_view_ratio: Mapped[float | None] = mapped_column(Float)
    is_suspected_fake_subscribers: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    # Topic classification / multi-topic / matching (V2 Features 6, 7, 11)
    primary_topic: Mapped[str | None] = mapped_column(String(120))
    secondary_topic: Mapped[str | None] = mapped_column(String(120))
    topic_confidence: Mapped[float | None] = mapped_column(Float)
    all_topics: Mapped[str | None] = mapped_column(Text)
    topic_match_score: Mapped[float | None] = mapped_column(Float)

    # Creator freshness (V2 Feature 8) -- `last_upload_days` already covers
    # "days since upload" and `uploads_last_90_days` the 90-day window, so
    # neither is duplicated here.
    uploads_last_30_days: Mapped[int | None] = mapped_column(Integer)
    uploads_last_365_days: Mapped[int | None] = mapped_column(Integer)
    posting_consistency: Mapped[float | None] = mapped_column(Float)
    freshness_score: Mapped[int | None] = mapped_column(Integer)

    # Creator authority (V2 Feature 9) -- `video_count` and `view_count`
    # already hold total videos/views.
    channel_age_years: Mapped[float | None] = mapped_column(Float)
    avg_views_lifetime: Mapped[int | None] = mapped_column(Integer)
    view_stability: Mapped[float | None] = mapped_column(Float)
    authority_score: Mapped[int | None] = mapped_column(Integer)

    # Provenance / scoring version. `lead_score` stays the single canonical
    # score column so every existing filter, export and ordering keeps
    # working; this records which formula produced the stored value.
    lead_score_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    discovery_source: Mapped[str | None] = mapped_column(String(40))

    # --- Lead generation fields -------------------------------------------------
    primary_email: Mapped[str | None] = mapped_column(String(320))
    all_emails: Mapped[str | None] = mapped_column(Text)
    contact_email: Mapped[str | None] = mapped_column(String(320))
    website_url: Mapped[str | None] = mapped_column(String(500))
    instagram_url: Mapped[str | None] = mapped_column(String(500))
    facebook_url: Mapped[str | None] = mapped_column(String(500))
    linkedin_url: Mapped[str | None] = mapped_column(String(500))
    twitter_url: Mapped[str | None] = mapped_column(String(500))
    telegram_url: Mapped[str | None] = mapped_column(String(500))
    discord_url: Mapped[str | None] = mapped_column(String(500))

    # --- Lead lifecycle / outreach fields ---------------------------------------
    # ``created_at`` already reliably marks first discovery and ``last_scraped``
    # already marks last discovery/update, so neither is duplicated here.
    email_source: Mapped[EmailSource | None] = mapped_column(
        Enum(
            EmailSource,
            name="email_source",
            values_callable=lambda enum: [item.value for item in enum],
        )
    )
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    manual_review_status: Mapped[ManualReviewStatus] = mapped_column(
        Enum(
            ManualReviewStatus,
            name="manual_review_status",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=ManualReviewStatus.PENDING,
    )
    manual_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    outreach_status: Mapped[OutreachStatus] = mapped_column(
        Enum(
            OutreachStatus,
            name="outreach_status",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=OutreachStatus.NOT_READY,
    )
    outreach_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outreach_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    do_not_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (
        CheckConstraint(
            "subscriber_count IS NULL OR subscriber_count >= 0",
            name="subscriber_count_non_negative",
        ),
        CheckConstraint("video_count IS NULL OR video_count >= 0", name="video_count_non_negative"),
        CheckConstraint("view_count IS NULL OR view_count >= 0", name="view_count_non_negative"),
        CheckConstraint("avg_views IS NULL OR avg_views >= 0", name="avg_views_non_negative"),
        CheckConstraint(
            "engagement_rate IS NULL OR engagement_rate >= 0", name="engagement_rate_non_negative"
        ),
        CheckConstraint(
            "uploads_last_90_days >= 0", name="uploads_last_90_days_non_negative"
        ),
        CheckConstraint(
            "lead_score >= 0 AND lead_score <= 100", name="lead_score_between_0_and_100"
        ),
        # --- V2 constraints ---
        CheckConstraint(
            "health_score IS NULL OR (health_score >= 0 AND health_score <= 100)",
            name="health_score_between_0_and_100",
        ),
        CheckConstraint(
            "authority_score IS NULL OR (authority_score >= 0 AND authority_score <= 100)",
            name="authority_score_between_0_and_100",
        ),
        CheckConstraint(
            "freshness_score IS NULL OR (freshness_score >= 0 AND freshness_score <= 100)",
            name="freshness_score_between_0_and_100",
        ),
        CheckConstraint(
            "topic_confidence IS NULL OR (topic_confidence >= 0 AND topic_confidence <= 1)",
            name="topic_confidence_between_0_and_1",
        ),
        CheckConstraint(
            "view_consistency IS NULL OR (view_consistency >= 0 AND view_consistency <= 1)",
            name="view_consistency_between_0_and_1",
        ),
        CheckConstraint(
            "median_views IS NULL OR median_views >= 0", name="median_views_non_negative"
        ),
        Index("ix_creators_channel_id", "channel_id"),
        Index("ix_creators_subscriber_count", "subscriber_count"),
        Index("ix_creators_keyword", "keyword"),
        Index("ix_creators_last_scraped", "last_scraped"),
        Index("ix_creators_contact_email", "contact_email"),
        Index("ix_creators_manual_review_status", "manual_review_status"),
        Index("ix_creators_outreach_status", "outreach_status"),
        Index("ix_creators_do_not_contact", "do_not_contact"),
        Index("ix_creators_lead_score", "lead_score"),
        Index("ix_creators_growth_trend", "growth_trend"),
        Index("ix_creators_last_upload_days", "last_upload_days"),
        Index("ix_creators_uploads_last_90_days", "uploads_last_90_days"),
        Index("ix_creators_engagement_rate", "engagement_rate"),
        Index("ix_creators_avg_views", "avg_views"),
        # V2 indexes cover the columns the new filters and exports sort and
        # filter on -- health, topic and freshness are the V2 equivalents of
        # what lead_score/engagement_rate are for V1.
        Index("ix_creators_health_score", "health_score"),
        Index("ix_creators_authority_score", "authority_score"),
        Index("ix_creators_freshness_score", "freshness_score"),
        Index("ix_creators_primary_topic", "primary_topic"),
        Index("ix_creators_topic_match_score", "topic_match_score"),
        Index("ix_creators_is_suspected_fake_subscribers", "is_suspected_fake_subscribers"),
        Index("ix_creators_discovery_source", "discovery_source"),
    )
