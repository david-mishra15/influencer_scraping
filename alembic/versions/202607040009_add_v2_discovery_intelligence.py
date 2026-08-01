"""add V2 discovery intelligence columns

Adds the Version 2 discovery-quality columns: deep video analysis, channel
health + fake-subscriber detection, topic classification/matching, creator
freshness, creator authority, and scoring provenance.

Backward compatibility: every added column is nullable, or carries a
server_default, so existing rows remain valid without a backfill and the V1
code paths (which never write these columns) keep working unchanged. No
existing column, constraint, index or enum is altered or dropped.

Revision ID: 202607040009
Revises: 202607040008
Create Date: 2026-07-30 00:09:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "202607040009"
down_revision: str | None = "202607040008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# (column_name, type, nullable, server_default)
_V2_COLUMNS: list[tuple[str, sa.types.TypeEngine, bool, str | None]] = [
    # Video quality analysis (Feature 3)
    ("median_views", sa.Integer(), True, None),
    ("view_consistency", sa.Float(), True, None),
    ("upload_frequency_per_month", sa.Float(), True, None),
    ("avg_upload_gap_days", sa.Float(), True, None),
    ("max_upload_gap_days", sa.Integer(), True, None),
    ("interaction_rate", sa.Float(), True, None),
    # Channel health + fake subscriber detection (Features 4 & 5)
    ("health_score", sa.Integer(), True, None),
    ("subscriber_view_ratio", sa.Float(), True, None),
    ("is_suspected_fake_subscribers", sa.Boolean(), False, sa.false()),
    # Topic classification / matching (Features 6, 7, 11)
    ("primary_topic", sa.String(length=120), True, None),
    ("secondary_topic", sa.String(length=120), True, None),
    ("topic_confidence", sa.Float(), True, None),
    ("all_topics", sa.Text(), True, None),
    ("topic_match_score", sa.Float(), True, None),
    # Creator freshness (Feature 8)
    ("uploads_last_30_days", sa.Integer(), True, None),
    ("uploads_last_365_days", sa.Integer(), True, None),
    ("posting_consistency", sa.Float(), True, None),
    ("freshness_score", sa.Integer(), True, None),
    # Creator authority (Feature 9)
    ("channel_age_years", sa.Float(), True, None),
    ("avg_views_lifetime", sa.Integer(), True, None),
    ("view_stability", sa.Float(), True, None),
    ("authority_score", sa.Integer(), True, None),
    # Scoring provenance (Feature 10) / discovery provenance (Feature 1)
    ("lead_score_version", sa.Integer(), False, "1"),
    ("discovery_source", sa.String(length=40), True, None),
]

# Names are given WITHOUT the "ck_creators_" prefix. Base.metadata carries a
# naming convention of "ck_%(table_name)s_%(constraint_name)s", which Alembic
# applies to these, so the emitted names come out as
# "ck_creators_health_score_between_0_and_100" -- exactly what the ORM model
# declares in Creator.__table_args__.
#
# Note: revisions 0003-0008 passed already-prefixed names here, so the
# constraints they created are actually named "ck_creators_ck_creators_...".
# Those are left alone -- renaming constraints on a live production table is
# not something a purely additive migration should do -- but new constraints
# should not repeat the mistake.
_V2_CHECK_CONSTRAINTS: list[tuple[str, str]] = [
    (
        "health_score_between_0_and_100",
        "health_score IS NULL OR (health_score >= 0 AND health_score <= 100)",
    ),
    (
        "authority_score_between_0_and_100",
        "authority_score IS NULL OR (authority_score >= 0 AND authority_score <= 100)",
    ),
    (
        "freshness_score_between_0_and_100",
        "freshness_score IS NULL OR (freshness_score >= 0 AND freshness_score <= 100)",
    ),
    (
        "topic_confidence_between_0_and_1",
        "topic_confidence IS NULL OR (topic_confidence >= 0 AND topic_confidence <= 1)",
    ),
    (
        "view_consistency_between_0_and_1",
        "view_consistency IS NULL OR (view_consistency >= 0 AND view_consistency <= 1)",
    ),
    (
        "median_views_non_negative",
        "median_views IS NULL OR median_views >= 0",
    ),
]

_V2_INDEXES: list[tuple[str, str]] = [
    ("ix_creators_health_score", "health_score"),
    ("ix_creators_authority_score", "authority_score"),
    ("ix_creators_freshness_score", "freshness_score"),
    ("ix_creators_primary_topic", "primary_topic"),
    ("ix_creators_topic_match_score", "topic_match_score"),
    ("ix_creators_is_suspected_fake_subscribers", "is_suspected_fake_subscribers"),
    ("ix_creators_discovery_source", "discovery_source"),
]


def upgrade() -> None:
    for name, column_type, nullable, server_default in _V2_COLUMNS:
        op.add_column(
            "creators",
            sa.Column(name, column_type, nullable=nullable, server_default=server_default),
        )

    for name, condition in _V2_CHECK_CONSTRAINTS:
        op.create_check_constraint(name, "creators", condition)

    for index_name, column_name in _V2_INDEXES:
        op.create_index(index_name, "creators", [column_name], unique=False)


def downgrade() -> None:
    for index_name, _ in reversed(_V2_INDEXES):
        op.drop_index(index_name, table_name="creators")

    for name, _ in reversed(_V2_CHECK_CONSTRAINTS):
        op.drop_constraint(name, "creators", type_="check")

    for name, _, _, _ in reversed(_V2_COLUMNS):
        op.drop_column("creators", name)
