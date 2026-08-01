from config.settings import Settings


def test_database_urls_are_built_from_components() -> None:
    settings = Settings(
        postgres_host="db",
        postgres_port=5432,
        postgres_db="creators",
        postgres_user="user",
        postgres_password="secret",
    )

    assert settings.async_database_url == "postgresql+asyncpg://user:secret@db:5432/creators"
    assert settings.sync_database_url == "postgresql+psycopg://user:secret@db:5432/creators"


def test_log_level_is_normalized() -> None:
    settings = Settings(log_level="warning")

    assert settings.log_level == "WARNING"


def test_discovery_runner_settings_have_conservative_defaults() -> None:
    settings = Settings()

    assert settings.discovery_max_pages_per_query >= 1
    assert settings.discovery_max_search_requests_per_run >= 1
    assert settings.discovery_daily_search_request_budget >= 1


def test_discovery_runner_settings_are_configurable() -> None:
    settings = Settings(
        discovery_max_pages_per_query=7,
        discovery_max_search_requests_per_run=15,
        discovery_daily_search_request_budget=40,
    )

    assert settings.discovery_max_pages_per_query == 7
    assert settings.discovery_max_search_requests_per_run == 15
    assert settings.discovery_daily_search_request_budget == 40


def test_quality_metrics_settings_have_defaults() -> None:
    settings = Settings()

    assert settings.creator_latest_videos_count >= 1
    assert settings.creator_video_sample_size >= 1
    assert settings.min_average_views >= 0
    assert settings.min_engagement_rate >= 0
    assert settings.max_last_upload_days >= 0
    assert settings.min_uploads_last_90_days >= 0
    assert settings.min_total_video_count >= 0


def test_lead_scoring_settings_default_weights_sum_to_100() -> None:
    settings = Settings()

    total_weight = (
        settings.lead_score_weight_subscriber_quality
        + settings.lead_score_weight_average_views
        + settings.lead_score_weight_engagement
        + settings.lead_score_weight_recent_upload
        + settings.lead_score_weight_upload_frequency
        + settings.lead_score_weight_growth_trend
        + settings.lead_score_weight_video_count
    )

    assert total_weight == 100


def test_quality_and_scoring_settings_are_configurable() -> None:
    settings = Settings(
        min_average_views=1000,
        min_engagement_rate=2.5,
        max_last_upload_days=30,
        min_uploads_last_90_days=3,
        min_total_video_count=10,
        lead_score_threshold=60,
        lead_score_weight_subscriber_quality=50,
    )

    assert settings.min_average_views == 1000
    assert settings.min_engagement_rate == 2.5
    assert settings.max_last_upload_days == 30
    assert settings.min_uploads_last_90_days == 3
    assert settings.min_total_video_count == 10
    assert settings.lead_score_threshold == 60
    assert settings.lead_score_weight_subscriber_quality == 50
