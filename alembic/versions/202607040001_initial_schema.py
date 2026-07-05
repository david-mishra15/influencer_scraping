"""initial schema

Revision ID: 202607040001
Revises:
Create Date: 2026-07-04 00:01:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "202607040001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    queue_status = sa.Enum(
        "pending",
        "processing",
        "completed",
        "failed",
        "skipped",
        name="queue_status",
    )
    queue_status.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "creators",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=120), nullable=False),
        sa.Column("profile_url", sa.String(length=500), nullable=False),
        sa.Column("followers", sa.Integer(), nullable=True),
        sa.Column("following", sa.Integer(), nullable=True),
        sa.Column("posts", sa.Integer(), nullable=True),
        sa.Column("bio", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=160), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("state", sa.String(length=120), nullable=True),
        sa.Column("country", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("website", sa.String(length=500), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("business_account", sa.Boolean(), nullable=False),
        sa.Column("language", sa.String(length=80), nullable=True),
        sa.Column("last_post", sa.Date(), nullable=True),
        sa.Column("last_scraped", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("followers IS NULL OR followers >= 0", name=op.f("ck_creators_followers_non_negative")),
        sa.CheckConstraint("following IS NULL OR following >= 0", name=op.f("ck_creators_following_non_negative")),
        sa.CheckConstraint("posts IS NULL OR posts >= 0", name=op.f("ck_creators_posts_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_creators")),
        sa.UniqueConstraint("profile_url", name=op.f("uq_creators_profile_url")),
        sa.UniqueConstraint("username", name=op.f("uq_creators_username")),
    )
    op.create_index("ix_creators_category", "creators", ["category"], unique=False)
    op.create_index("ix_creators_followers", "creators", ["followers"], unique=False)
    op.create_index("ix_creators_last_scraped", "creators", ["last_scraped"], unique=False)
    op.create_index("ix_creators_location", "creators", ["country", "state", "city"], unique=False)
    op.create_index("ix_creators_username_lower", "creators", ["username"], unique=False)

    op.create_table(
        "discovery_queue",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("profile_url", sa.String(length=500), nullable=False),
        sa.Column("source_query", sa.String(length=500), nullable=True),
        sa.Column("status", queue_status, nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_queue")),
        sa.UniqueConstraint("profile_url", name=op.f("uq_discovery_queue_profile_url")),
    )
    op.create_index("ix_discovery_queue_created_at", "discovery_queue", ["created_at"], unique=False)
    op.create_index("ix_discovery_queue_locked_at", "discovery_queue", ["locked_at"], unique=False)
    op.create_index(
        "ix_discovery_queue_status_retry",
        "discovery_queue",
        ["status", "next_retry_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_discovery_queue_status_retry", table_name="discovery_queue")
    op.drop_index("ix_discovery_queue_locked_at", table_name="discovery_queue")
    op.drop_index("ix_discovery_queue_created_at", table_name="discovery_queue")
    op.drop_table("discovery_queue")
    op.drop_index("ix_creators_username_lower", table_name="creators")
    op.drop_index("ix_creators_location", table_name="creators")
    op.drop_index("ix_creators_last_scraped", table_name="creators")
    op.drop_index("ix_creators_followers", table_name="creators")
    op.drop_index("ix_creators_category", table_name="creators")
    op.drop_table("creators")
    sa.Enum(name="queue_status").drop(op.get_bind(), checkfirst=True)
