from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from models.creator import EmailSource, GrowthTrend, ManualReviewStatus, OutreachStatus


class CreatorBase(BaseModel):
    channel_id: str
    channel_url: str
    title: str
    description: str | None = None
    subscriber_count: int | None = None
    video_count: int | None = None
    view_count: int | None = None
    thumbnail: str | None = None
    published_at: str | None = None
    keyword: str | None = None
    country: str = "India"
    last_scraped: datetime | None = None

    # --- Lead generation fields ---
    primary_email: str | None = None
    all_emails: str | None = None
    contact_email: str | None = None
    website_url: str | None = None
    instagram_url: str | None = None
    facebook_url: str | None = None
    linkedin_url: str | None = None
    twitter_url: str | None = None
    telegram_url: str | None = None
    discord_url: str | None = None

    # --- Quality metrics / lead scoring ---
    avg_views: int | None = None
    engagement_rate: float | None = None
    last_upload_date: datetime | None = None
    last_upload_days: int | None = None
    uploads_last_90_days: int = 0
    growth_trend: GrowthTrend | None = None
    lead_score: int = 0

    # --- V2 discovery intelligence ---
    # Every field defaults to None/False, so a V1 caller that constructs a
    # CreatorCreate without them behaves exactly as before.
    median_views: int | None = None
    view_consistency: float | None = None
    upload_frequency_per_month: float | None = None
    avg_upload_gap_days: float | None = None
    max_upload_gap_days: int | None = None
    interaction_rate: float | None = None

    health_score: int | None = None
    subscriber_view_ratio: float | None = None
    is_suspected_fake_subscribers: bool = False

    primary_topic: str | None = None
    secondary_topic: str | None = None
    topic_confidence: float | None = None
    all_topics: str | None = None
    topic_match_score: float | None = None

    uploads_last_30_days: int | None = None
    uploads_last_365_days: int | None = None
    posting_consistency: float | None = None
    freshness_score: int | None = None

    channel_age_years: float | None = None
    avg_views_lifetime: int | None = None
    view_stability: float | None = None
    authority_score: int | None = None

    lead_score_version: int = 1
    discovery_source: str | None = None


class CreatorCreate(CreatorBase):
    channel_url: str | HttpUrl


class CreatorUpdate(BaseModel):
    channel_url: str | HttpUrl | None = None
    title: str | None = None
    description: str | None = None
    subscriber_count: int | None = None
    video_count: int | None = None
    view_count: int | None = None
    thumbnail: str | None = None
    published_at: str | None = None
    keyword: str | None = None
    country: str | None = None
    last_scraped: datetime | None = None

    primary_email: str | None = None
    all_emails: str | None = None
    contact_email: str | None = None
    website_url: str | None = None
    instagram_url: str | None = None
    facebook_url: str | None = None
    linkedin_url: str | None = None
    twitter_url: str | None = None
    telegram_url: str | None = None
    discord_url: str | None = None

    avg_views: int | None = None
    engagement_rate: float | None = None
    last_upload_date: datetime | None = None
    last_upload_days: int | None = None
    uploads_last_90_days: int | None = None
    growth_trend: GrowthTrend | None = None
    lead_score: int | None = None

    median_views: int | None = None
    view_consistency: float | None = None
    upload_frequency_per_month: float | None = None
    avg_upload_gap_days: float | None = None
    max_upload_gap_days: int | None = None
    interaction_rate: float | None = None
    health_score: int | None = None
    subscriber_view_ratio: float | None = None
    is_suspected_fake_subscribers: bool | None = None
    primary_topic: str | None = None
    secondary_topic: str | None = None
    topic_confidence: float | None = None
    all_topics: str | None = None
    topic_match_score: float | None = None
    uploads_last_30_days: int | None = None
    uploads_last_365_days: int | None = None
    posting_consistency: float | None = None
    freshness_score: int | None = None
    channel_age_years: float | None = None
    avg_views_lifetime: int | None = None
    view_stability: float | None = None
    authority_score: int | None = None
    lead_score_version: int | None = None
    discovery_source: str | None = None


class CreatorRead(CreatorBase):
    id: int
    created_at: datetime
    updated_at: datetime

    # --- Lead lifecycle / outreach fields (read-only; never accepted from
    # discovery payloads -- see CreatorRepository for how they're mutated) ---
    email_source: EmailSource | None = None
    email_verified: bool = False
    manual_review_status: ManualReviewStatus = ManualReviewStatus.PENDING
    manual_reviewed_at: datetime | None = None
    outreach_status: OutreachStatus = OutreachStatus.NOT_READY
    outreach_sent_at: datetime | None = None
    outreach_attempts: int = 0
    do_not_contact: bool = False

    model_config = ConfigDict(from_attributes=True)


class CreatorFilters(BaseModel):
    keyword: str | None = None
    country: str | None = None
    min_subscribers: int | None = Field(default=None, ge=0)
    max_subscribers: int | None = Field(default=None, ge=0)

    min_lead_score: int | None = Field(default=None, ge=0, le=100)
    min_engagement_rate: float | None = Field(default=None, ge=0)
    min_avg_views: int | None = Field(default=None, ge=0)
    growth_trend: GrowthTrend | None = None
    max_last_upload_days: int | None = Field(default=None, ge=0)
    min_uploads_last_90_days: int | None = Field(default=None, ge=0)

    # --- V2 filters (all optional; omitting them reproduces V1 behaviour) ---
    min_health_score: int | None = Field(default=None, ge=0, le=100)
    min_authority_score: int | None = Field(default=None, ge=0, le=100)
    min_freshness_score: int | None = Field(default=None, ge=0, le=100)
    primary_topic: str | None = None
    topic: str | None = Field(
        default=None,
        description="Matches primary, secondary or any detected topic.",
    )
    min_topic_match_score: float | None = Field(default=None, ge=0, le=100)
    exclude_suspected_fake_subscribers: bool = False
    discovery_source: str | None = None

    limit: int = Field(default=50, ge=1, le=500)
    offset: int = Field(default=0, ge=0)
