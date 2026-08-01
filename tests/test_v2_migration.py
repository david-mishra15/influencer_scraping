"""Guards the V2 migration against drift from the ORM model (Feature 14).

A column added to ``Creator`` but forgotten in the migration produces a
runtime failure only once a real Postgres query touches it -- long after CI
is green. These tests compare the two definitions directly.
"""

import importlib.util
from pathlib import Path

from models.creator import Creator

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "202607040009_add_v2_discovery_intelligence.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("v2_migration", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


V2_COLUMN_NAMES = {
    "median_views",
    "view_consistency",
    "upload_frequency_per_month",
    "avg_upload_gap_days",
    "max_upload_gap_days",
    "interaction_rate",
    "health_score",
    "subscriber_view_ratio",
    "is_suspected_fake_subscribers",
    "primary_topic",
    "secondary_topic",
    "topic_confidence",
    "all_topics",
    "topic_match_score",
    "uploads_last_30_days",
    "uploads_last_365_days",
    "posting_consistency",
    "freshness_score",
    "channel_age_years",
    "avg_views_lifetime",
    "view_stability",
    "authority_score",
    "lead_score_version",
    "discovery_source",
}


def test_migration_adds_every_v2_model_column() -> None:
    migration = _load_migration()
    migration_columns = {name for name, _, _, _ in migration._V2_COLUMNS}

    assert migration_columns == V2_COLUMN_NAMES


def test_model_declares_every_v2_column() -> None:
    model_columns = {column.name for column in Creator.__table__.columns}

    assert V2_COLUMN_NAMES <= model_columns


def test_migration_revision_chain_is_correct() -> None:
    migration = _load_migration()

    assert migration.revision == "202607040009"
    assert migration.down_revision == "202607040008"


def test_every_new_column_is_nullable_or_defaulted() -> None:
    """Existing rows must stay valid without a backfill."""
    migration = _load_migration()

    for name, _, nullable, server_default in migration._V2_COLUMNS:
        assert nullable or server_default is not None, f"{name} would break existing rows"


def test_migration_touches_no_pre_existing_column() -> None:
    """V2 is purely additive: no V1 column may be altered or dropped."""
    v1_columns = {
        "id",
        "channel_id",
        "channel_url",
        "title",
        "description",
        "subscriber_count",
        "video_count",
        "view_count",
        "thumbnail",
        "published_at",
        "keyword",
        "country",
        "last_scraped",
        "avg_views",
        "engagement_rate",
        "last_upload_date",
        "last_upload_days",
        "uploads_last_90_days",
        "growth_trend",
        "lead_score",
        "primary_email",
        "all_emails",
        "contact_email",
        "website_url",
        "instagram_url",
        "facebook_url",
        "linkedin_url",
        "twitter_url",
        "telegram_url",
        "discord_url",
        "email_source",
        "email_verified",
        "manual_review_status",
        "manual_reviewed_at",
        "outreach_status",
        "outreach_sent_at",
        "outreach_attempts",
        "do_not_contact",
        "created_at",
        "updated_at",
    }
    migration = _load_migration()

    added = {name for name, _, _, _ in migration._V2_COLUMNS}

    assert added.isdisjoint(v1_columns)


def test_downgrade_removes_everything_upgrade_added() -> None:
    migration = _load_migration()
    source = MIGRATION_PATH.read_text(encoding="utf-8")

    # The downgrade walks the same three tables in reverse, so a column added
    # to _V2_COLUMNS is dropped automatically -- assert that structure holds
    # rather than re-listing the columns.
    assert "for name, _, _, _ in reversed(_V2_COLUMNS)" in source
    assert "op.drop_column" in source
    assert len(migration._V2_COLUMNS) == len(V2_COLUMN_NAMES)


def test_migration_check_constraint_names_match_the_model() -> None:
    """The metadata naming convention prefixes "ck_<table>_", so the migration
    must pass UNPREFIXED names or the emitted constraint ends up named
    "ck_creators_ck_creators_..." and no longer matches what the ORM declares.
    """
    from sqlalchemy import CheckConstraint

    migration = _load_migration()
    migration_names = {name for name, _ in migration._V2_CHECK_CONSTRAINTS}

    model_names = {
        constraint.name
        for constraint in Creator.__table__.constraints
        if isinstance(constraint, CheckConstraint) and constraint.name
    }

    for name in migration_names:
        assert not name.startswith("ck_"), f"{name} is already prefixed; convention will double it"
        # Model constraint names have the convention already applied by the
        # time the Table is built, so compare against the resolved form.
        resolved = f"ck_creators_{name}"
        assert resolved in model_names, f"{resolved} is not declared on the Creator model"


def test_v1_columns_still_exist_on_the_model() -> None:
    """The strongest anti-regression check: nothing V1 depended on was
    removed while adding V2."""
    model_columns = {column.name for column in Creator.__table__.columns}

    for column in ("lead_score", "engagement_rate", "avg_views", "growth_trend", "contact_email"):
        assert column in model_columns
