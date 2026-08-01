"""add discovery search jobs and quota usage

Revision ID: 202607040005
Revises: 202607040004
Create Date: 2026-07-12 00:05:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "202607040005"
down_revision: str | None = "202607040004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    search_job_status = sa.Enum(
        "pending",
        "processing",
        "completed",
        "failed",
        "quota_exhausted",
        name="search_job_status",
    )

    op.create_table(
        "discovery_search_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("query", sa.String(length=500), nullable=False),
        sa.Column("category", sa.String(length=200), nullable=True),
        sa.Column("city", sa.String(length=200), nullable=True),
        sa.Column("state", sa.String(length=200), nullable=True),
        sa.Column("status", search_job_status, nullable=False),
        sa.Column("next_page_token", sa.String(length=500), nullable=True),
        sa.Column("current_page", sa.Integer(), nullable=False),
        sa.Column("max_pages", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("discovered_count", sa.Integer(), nullable=False),
        sa.Column("saved_count", sa.Integer(), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_search_jobs")),
        sa.UniqueConstraint("query", name=op.f("uq_discovery_search_jobs_query")),
    )
    op.create_index(
        "ix_discovery_search_jobs_status", "discovery_search_jobs", ["status"], unique=False
    )
    op.create_index(
        "ix_discovery_search_jobs_category", "discovery_search_jobs", ["category"], unique=False
    )
    op.create_index(
        "ix_discovery_search_jobs_city", "discovery_search_jobs", ["city"], unique=False
    )
    op.create_index(
        "ix_discovery_search_jobs_created_at",
        "discovery_search_jobs",
        ["created_at"],
        unique=False,
    )

    op.create_table(
        "discovery_quota_usage",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("search_requests_used", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_quota_usage")),
        sa.UniqueConstraint("usage_date", name=op.f("uq_discovery_quota_usage_usage_date")),
    )


def downgrade() -> None:
    op.drop_table("discovery_quota_usage")

    op.drop_index("ix_discovery_search_jobs_created_at", table_name="discovery_search_jobs")
    op.drop_index("ix_discovery_search_jobs_city", table_name="discovery_search_jobs")
    op.drop_index("ix_discovery_search_jobs_category", table_name="discovery_search_jobs")
    op.drop_index("ix_discovery_search_jobs_status", table_name="discovery_search_jobs")
    op.drop_table("discovery_search_jobs")

    sa.Enum(name="search_job_status").drop(op.get_bind(), checkfirst=True)
