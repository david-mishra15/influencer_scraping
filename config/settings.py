from functools import lru_cache
from pathlib import Path

from pydantic import Field, PostgresDsn, RedisDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Influencer Discovery Platform"
    environment: str = "local"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "influencer_discovery"
    postgres_user: str = "influencer"
    postgres_password: str = "influencer_password"
    database_pool_size: int = 10
    database_max_overflow: int = 20
    database_pool_timeout_seconds: int = 30

    redis_url: RedisDsn = Field(default="redis://localhost:6379/0")

    log_level: str = "INFO"
    log_dir: Path = Path("logs")
    log_retention_days: int = 30
    log_rotation_size: str = "10 MB"

    scrape_profile_update_interval_days: int = 30
    scrape_request_timeout_seconds: int = 30
    scrape_max_retries: int = 3
    scrape_retry_backoff_seconds: int = 60
    creator_min_followers: int = 5_000
    creator_max_followers: int = 40_000
    discovery_config_dir: Path = Path("config/discovery")
   
    google_search_url: str = "https://www.google.com/search"
    google_search_timeout_seconds: int = 15
    google_search_max_results: int = 20

    # ==========================
    # YouTube Data API
    # ==========================

    youtube_api_key: str = ""
    youtube_api_base: str = "https://www.googleapis.com/youtube/v3"

    youtube_region: str = "IN"
    youtube_max_results: int = 50

    creator_min_subscribers: int = 5_000
    creator_max_subscribers: int = 40_000

    # ==========================
    # Automated discovery runner
    # ==========================
    # Self-imposed safety limits for the automated, quota-aware discovery
    # runner. These do NOT reflect Google's actual remaining API quota (the
    # API does not expose that) -- they are conservative, configurable caps
    # the application enforces on itself.

    discovery_max_pages_per_query: int = 3
    discovery_max_search_requests_per_run: int = 20
    discovery_daily_search_request_budget: int = 100

    # ==========================
    # Creator quality metrics
    # ==========================
    # Every MIN_*/MAX_* threshold below follows a "0/unset disables that
    # filter" convention (enforced once, in QualityFilterService) so any
    # individual filter can be turned off via env var without a code change.

    creator_latest_videos_count: int = 10
    creator_video_sample_size: int = 50
    creator_upload_frequency_window_days: int = 90

    min_average_views: int = 500
    min_engagement_rate: float = 1.0
    max_last_upload_days: int = 90
    min_uploads_last_90_days: int = 1
    min_total_video_count: int = 5

    growth_trend_growth_ratio: float = 1.2
    growth_trend_decline_ratio: float = 0.8

    # ==========================
    # Lead scoring
    # ==========================

    lead_score_threshold: int = 40
    lead_score_target_multiplier: float = 3.0

    lead_score_weight_subscriber_quality: int = 15
    lead_score_weight_average_views: int = 25
    lead_score_weight_engagement: int = 25
    lead_score_weight_recent_upload: int = 10
    lead_score_weight_upload_frequency: int = 10
    lead_score_weight_growth_trend: int = 10
    lead_score_weight_video_count: int = 5

    lead_score_growth_trend_growing_score: int = 100
    lead_score_growth_trend_stable_score: int = 60
    lead_score_growth_trend_declining_score: int = 20
    lead_score_growth_trend_unknown_score: int = 50

    # ==========================
    # Version 2 discovery engine
    # ==========================
    # DISCOVERY_V2_ENABLED is the single master switch. Left at ``False`` the
    # application behaves exactly like Version 1: the V1 channel-search
    # pipeline runs, no V2 column is written, and no V2 threshold is
    # consulted. Flipping it to ``true`` turns on video-first discovery,
    # keyword expansion, deep video analysis, health/authority/freshness
    # scoring, topic classification and the V2 lead score. The three
    # sub-switches below are only consulted when the master switch is on, so
    # an operator can adopt V2 incrementally (e.g. deep analysis without
    # changing how the lead score is computed).

    discovery_v2_enabled: bool = False
    discovery_video_first_enabled: bool = True
    keyword_expansion_enabled: bool = True
    lead_score_v2_enabled: bool = True

    # --- Video-first discovery (V2 Feature 1) ---------------------------------
    # A ``type=video`` search costs the same 100 quota units as a
    # ``type=channel`` search but surfaces channels that never rank as a
    # channel result, which is where the discovery-quality gain comes from.

    video_search_max_results_per_page: int = 50
    video_search_max_pages_per_query: int = 2
    video_first_max_channels_per_run: int = 200

    # --- Semantic keyword expansion (V2 Feature 2) ----------------------------

    keyword_expansion_max_queries: int = 12
    keyword_expansion_config_file: str = "keyword_expansion.json"

    # --- Deep video analysis (V2 Feature 3) -----------------------------------

    video_analysis_sample_size: int = 30
    freshness_recent_window_days: int = 30
    freshness_medium_window_days: int = 90
    freshness_long_window_days: int = 365

    # --- Fake subscriber detection (V2 Feature 4) -----------------------------
    # A channel with many subscribers but almost no views on its recent
    # uploads is the classic bought-subscribers signature. Such a channel is
    # flagged and its health score is capped -- it is never silently deleted,
    # so an operator can still inspect it.

    fake_subscriber_detection_enabled: bool = True
    fake_subscriber_min_subscribers: int = 10_000
    fake_subscriber_view_ratio_threshold: float = 0.01
    fake_subscriber_health_cap: int = 20

    # --- Channel health score (V2 Feature 5) ----------------------------------
    # Independent of the lead score: health answers "is this channel real and
    # healthy?", lead score answers "is this a good lead for us?".
    # MIN_HEALTH_SCORE follows the project-wide "0 disables this filter"
    # convention, so enabling V2 does not start rejecting channels until an
    # operator opts in by raising it.

    min_health_score: int = 0

    health_score_weight_view_consistency: int = 25
    health_score_weight_subscriber_view_ratio: int = 25
    health_score_weight_activity: int = 20
    health_score_weight_growth: int = 15
    health_score_weight_engagement: int = 15

    health_target_subscriber_view_ratio: float = 0.10
    health_target_engagement_rate: float = 5.0

    # --- Topic classification / matching (V2 Features 6, 7, 11) ---------------
    # Classification is lexicon-based and fully deterministic: it reads the
    # topic taxonomy from ``{discovery_config_dir}/{topic_taxonomy_file}`` so
    # topics can be added or retuned without a code change, and it never
    # requires a network call or a model.

    topic_classification_enabled: bool = True
    topic_taxonomy_file: str = "topics.json"
    topic_min_confidence: float = 0.10
    topic_secondary_min_confidence: float = 0.10
    topic_max_topics: int = 5

    desired_topic: str = ""
    min_topic_match_score: float = 0.0

    # --- Creator authority (V2 Feature 9) -------------------------------------

    authority_target_channel_age_years: float = 5.0
    authority_target_video_count: int = 200
    authority_target_total_views: int = 5_000_000

    authority_weight_channel_age: int = 20
    authority_weight_video_count: int = 20
    authority_weight_total_views: int = 25
    authority_weight_average_views: int = 20
    authority_weight_view_stability: int = 15

    # --- Improved lead score (V2 Feature 10) ----------------------------------
    # Replaces the V1 "mostly engagement" weighting with a composite over the
    # V2 scoring dimensions. Only used when LEAD_SCORE_V2_ENABLED (and the
    # master switch) are on; the V1 weights above are left untouched so
    # turning V2 off restores the old score exactly.

    lead_score_v2_weight_health: int = 25
    lead_score_v2_weight_authority: int = 15
    lead_score_v2_weight_growth: int = 15
    lead_score_v2_weight_activity: int = 15
    lead_score_v2_weight_engagement: int = 10
    lead_score_v2_weight_topic_match: int = 20

    # --- Pipeline optimization (V2 Feature 12) --------------------------------
    # The quick screen runs on the channel-list response alone (already paid
    # for), rejecting hopeless channels before the 2 extra quota units per
    # channel that deep video analysis costs, and long before any email
    # enrichment network I/O.

    quick_screen_enabled: bool = True
    quick_screen_min_lifetime_avg_views: int = 100
    quick_screen_min_video_count: int = 3

    # ==========================
    # Outreach (email)
    # ==========================
    # Credentials are read from the environment only -- never hard-coded.
    # Leaving these blank keeps the outreach service usable in --dry-run mode
    # while making a real send fail fast with a clear configuration error.

    outreach_smtp_host: str = ""
    outreach_smtp_port: int = 587
    outreach_smtp_username: str = ""
    outreach_smtp_password: str = ""
    outreach_smtp_use_tls: bool = True
    outreach_from_email: str = ""
    outreach_from_name: str = "Creator Outreach"
    outreach_batch_limit: int = 20

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def async_database_url(self) -> str:
        return str(
            PostgresDsn.build(
                scheme="postgresql+asyncpg",
                username=self.postgres_user,
                password=self.postgres_password,
                host=self.postgres_host,
                port=self.postgres_port,
                path=self.postgres_db,
            )
        )

    @property
    def sync_database_url(self) -> str:
        return str(
            PostgresDsn.build(
                scheme="postgresql+psycopg",
                username=self.postgres_user,
                password=self.postgres_password,
                host=self.postgres_host,
                port=self.postgres_port,
                path=self.postgres_db,
            )
        )

    # --- Resolved V2 feature switches ---------------------------------------
    # Every V2 sub-switch is subordinate to the master switch, so there is
    # exactly one place that decides whether a V2 code path may run and no
    # caller can accidentally enable half of V2 by setting a sub-switch alone.

    @property
    def v2_video_first_active(self) -> bool:
        return self.discovery_v2_enabled and self.discovery_video_first_enabled

    @property
    def v2_keyword_expansion_active(self) -> bool:
        return self.discovery_v2_enabled and self.keyword_expansion_enabled

    @property
    def v2_lead_score_active(self) -> bool:
        return self.discovery_v2_enabled and self.lead_score_v2_enabled

    @property
    def v2_topic_classification_active(self) -> bool:
        return self.discovery_v2_enabled and self.topic_classification_enabled

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        allowed = {"TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"}
        normalized = value.upper()
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of: {', '.join(sorted(allowed))}")
        return normalized


@lru_cache
def get_settings() -> Settings:
    return Settings()
