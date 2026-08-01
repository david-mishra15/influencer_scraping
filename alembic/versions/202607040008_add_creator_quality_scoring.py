"""add creator quality metrics and lead scoring columns

Revision ID: 202607040008
Revises: 202607040007
Create Date: 2026-07-17 00:08:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "202607040008"
down_revision: str | None = "202607040007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    growth_trend = postgresql.ENUM(
        "growing", "stable", "declining", "unknown", name="growth_trend"
    )
    growth_trend.create(bind, checkfirst=True)

    op.add_column("creators", sa.Column("avg_views", sa.Integer(), nullable=True))
    op.add_column("creators", sa.Column("engagement_rate", sa.Float(), nullable=True))
    op.add_column(
        "creators", sa.Column("last_upload_date", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("creators", sa.Column("last_upload_days", sa.Integer(), nullable=True))
    op.add_column(
        "creators",
        sa.Column("uploads_last_90_days", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("creators", sa.Column("growth_trend", growth_trend, nullable=True))
    op.add_column(
        "creators", sa.Column("lead_score", sa.Integer(), nullable=False, server_default="0")
    )

    op.create_check_constraint(
        "ck_creators_avg_views_non_negative", "creators", "avg_views IS NULL OR avg_views >= 0"
    )
    op.create_check_constraint(
        "ck_creators_engagement_rate_non_negative",
        "creators",
        "engagement_rate IS NULL OR engagement_rate >= 0",
    )
    op.create_check_constraint(
        "ck_creators_uploads_last_90_days_non_negative",
        "creators",
        "uploads_last_90_days >= 0",
    )
    op.create_check_constraint(
        "ck_creators_lead_score_between_0_and_100",
        "creators",
        "lead_score >= 0 AND lead_score <= 100",
    )

    op.create_index("ix_creators_lead_score", "creators", ["lead_score"], unique=False)
    op.create_index("ix_creators_growth_trend", "creators", ["growth_trend"], unique=False)
    op.create_index(
        "ix_creators_last_upload_days", "creators", ["last_upload_days"], unique=False
    )
    op.create_index(
        "ix_creators_uploads_last_90_days", "creators", ["uploads_last_90_days"], unique=False
    )
    op.create_index(
        "ix_creators_engagement_rate", "creators", ["engagement_rate"], unique=False
    )
    op.create_index("ix_creators_avg_views", "creators", ["avg_views"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_creators_avg_views", table_name="creators")
    op.drop_index("ix_creators_engagement_rate", table_name="creators")
    op.drop_index("ix_creators_uploads_last_90_days", table_name="creators")
    op.drop_index("ix_creators_last_upload_days", table_name="creators")
    op.drop_index("ix_creators_growth_trend", table_name="creators")
    op.drop_index("ix_creators_lead_score", table_name="creators")

    op.drop_constraint("ck_creators_lead_score_between_0_and_100", "creators", type_="check")
    op.drop_constraint(
        "ck_creators_uploads_last_90_days_non_negative", "creators", type_="check"
    )
    op.drop_constraint("ck_creators_engagement_rate_non_negative", "creators", type_="check")
    op.drop_constraint("ck_creators_avg_views_non_negative", "creators", type_="check")

    op.drop_column("creators", "lead_score")
    op.drop_column("creators", "growth_trend")
    op.drop_column("creators", "uploads_last_90_days")
    op.drop_column("creators", "last_upload_days")
    op.drop_column("creators", "last_upload_date")
    op.drop_column("creators", "engagement_rate")
    op.drop_column("creators", "avg_views")

    bind = op.get_bind()
    postgresql.ENUM(name="growth_trend").drop(bind, checkfirst=True)
