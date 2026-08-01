from sqlalchemy import UniqueConstraint

from models.creator import Creator, EmailSource, GrowthTrend, ManualReviewStatus, OutreachStatus
from models.discovery_queue import DiscoveryQueueItem, QueueStatus
from models.outreach_log import OutreachLog, OutreachLogStatus
from models.quota_usage import DiscoveryQuotaUsage
from models.search_job import DiscoverySearchJob, SearchJobStatus


def test_creator_has_duplicate_prevention() -> None:
    columns = {column.name: column for column in Creator.__table__.columns}

    assert columns["channel_id"].unique is True
    assert columns["channel_url"].unique is True
    assert "thumbnail" in columns


def test_creator_has_expected_indexes() -> None:
    index_names = {index.name for index in Creator.__table__.indexes}

    assert "ix_creators_subscriber_count" in index_names
    assert "ix_creators_keyword" in index_names
    assert "ix_creators_last_scraped" in index_names


def test_queue_item_channel_id_is_unique() -> None:
    columns = {column.name: column for column in DiscoveryQueueItem.__table__.columns}

    assert columns["channel_id"].unique is True
    assert not any(isinstance(constraint, UniqueConstraint) for constraint in DiscoveryQueueItem.__table__.constraints)


def test_queue_status_values_are_stable() -> None:
    assert QueueStatus.PENDING.value == "pending"
    assert QueueStatus.COMPLETED.value == "completed"


def test_search_job_query_is_unique_for_idempotent_generation() -> None:
    columns = {column.name: column for column in DiscoverySearchJob.__table__.columns}

    assert columns["query"].unique is True


def test_search_job_has_pagination_and_progress_columns() -> None:
    columns = {column.name for column in DiscoverySearchJob.__table__.columns}

    assert {
        "next_page_token",
        "current_page",
        "max_pages",
        "discovered_count",
        "saved_count",
        "last_run_at",
        "completed_at",
        "error_message",
    }.issubset(columns)


def test_search_job_status_values_include_quota_exhausted() -> None:
    assert SearchJobStatus.PENDING.value == "pending"
    assert SearchJobStatus.QUOTA_EXHAUSTED.value == "quota_exhausted"
    assert SearchJobStatus.COMPLETED.value == "completed"
    assert SearchJobStatus.FAILED.value == "failed"


def test_quota_usage_date_is_unique_per_day() -> None:
    columns = {column.name: column for column in DiscoveryQuotaUsage.__table__.columns}

    assert columns["usage_date"].unique is True


def test_creator_has_lead_lifecycle_columns() -> None:
    columns = {column.name for column in Creator.__table__.columns}

    assert {
        "email_source",
        "email_verified",
        "manual_review_status",
        "manual_reviewed_at",
        "outreach_status",
        "outreach_sent_at",
        "outreach_attempts",
        "do_not_contact",
    }.issubset(columns)
    # created_at / last_scraped already exist and cover first/last discovery
    # time, so they are deliberately not duplicated.
    assert "first_discovered_at" not in columns
    assert "last_discovered_at" not in columns


def test_creator_lifecycle_enum_values_are_stable() -> None:
    assert EmailSource.MANUAL.value == "manual"
    assert ManualReviewStatus.PENDING.value == "pending"
    assert ManualReviewStatus.NOT_REQUIRED.value == "not_required"
    assert OutreachStatus.READY.value == "ready"
    assert OutreachStatus.DO_NOT_CONTACT.value == "do_not_contact"


def test_creator_has_lifecycle_indexes() -> None:
    index_names = {index.name for index in Creator.__table__.indexes}

    assert "ix_creators_manual_review_status" in index_names
    assert "ix_creators_outreach_status" in index_names
    assert "ix_creators_do_not_contact" in index_names


def test_outreach_log_has_expected_columns_and_fk() -> None:
    columns = {column.name for column in OutreachLog.__table__.columns}

    assert {
        "creator_id",
        "recipient_email",
        "subject",
        "status",
        "provider",
        "provider_message_id",
        "sent_at",
        "error_message",
    }.issubset(columns)

    foreign_keys = {fk.column.table.name for fk in OutreachLog.__table__.foreign_keys}
    assert "creators" in foreign_keys


def test_outreach_log_status_values_are_stable() -> None:
    assert OutreachLogStatus.SENT.value == "sent"
    assert OutreachLogStatus.FAILED.value == "failed"


def test_creator_has_quality_scoring_columns() -> None:
    columns = {column.name for column in Creator.__table__.columns}

    assert {
        "avg_views",
        "engagement_rate",
        "last_upload_date",
        "last_upload_days",
        "uploads_last_90_days",
        "growth_trend",
        "lead_score",
    }.issubset(columns)
    # total_video_count from the spec maps onto the existing video_count
    # column -- no separate column was added.
    assert "total_video_count" not in columns


def test_creator_has_quality_scoring_indexes() -> None:
    index_names = {index.name for index in Creator.__table__.indexes}

    assert {
        "ix_creators_lead_score",
        "ix_creators_growth_trend",
        "ix_creators_last_upload_days",
        "ix_creators_uploads_last_90_days",
        "ix_creators_engagement_rate",
        "ix_creators_avg_views",
    }.issubset(index_names)


def test_growth_trend_enum_values_are_stable() -> None:
    assert GrowthTrend.GROWING.value == "growing"
    assert GrowthTrend.STABLE.value == "stable"
    assert GrowthTrend.DECLINING.value == "declining"
    assert GrowthTrend.UNKNOWN.value == "unknown"
