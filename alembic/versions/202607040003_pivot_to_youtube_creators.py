"""pivot to youtube creators

Revision ID: 202607040003
Revises: 202607040002
Create Date: 2026-07-04 00:03:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "202607040003"
down_revision: str | None = "202607040002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("creators", sa.Column("channel_id", sa.String(length=120), nullable=True))
    op.add_column("creators", sa.Column("channel_url", sa.String(length=500), nullable=True))
    op.add_column("creators", sa.Column("title", sa.String(length=300), nullable=True))
    op.add_column("creators", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("creators", sa.Column("subscriber_count", sa.Integer(), nullable=True))
    op.add_column("creators", sa.Column("video_count", sa.Integer(), nullable=True))
    op.add_column("creators", sa.Column("view_count", sa.Integer(), nullable=True))
    op.add_column("creators", sa.Column("thumbnail", sa.String(length=1000), nullable=True))
    op.add_column("creators", sa.Column("published_at", sa.String(length=80), nullable=True))
    op.add_column("creators", sa.Column("keyword", sa.String(length=300), nullable=True))

    op.create_unique_constraint(op.f("uq_creators_channel_id"), "creators", ["channel_id"])
    op.create_unique_constraint(op.f("uq_creators_channel_url"), "creators", ["channel_url"])
    op.create_check_constraint(
        op.f("ck_creators_subscriber_count_non_negative"),
        "creators",
        "subscriber_count IS NULL OR subscriber_count >= 0",
    )
    op.create_check_constraint(
        op.f("ck_creators_video_count_non_negative"),
        "creators",
        "video_count IS NULL OR video_count >= 0",
    )
    op.create_check_constraint(
        op.f("ck_creators_view_count_non_negative"),
        "creators",
        "view_count IS NULL OR view_count >= 0",
    )
    op.create_index("ix_creators_channel_id", "creators", ["channel_id"], unique=False)
    op.create_index("ix_creators_subscriber_count", "creators", ["subscriber_count"], unique=False)
    op.create_index("ix_creators_keyword", "creators", ["keyword"], unique=False)

    op.drop_index("ix_creators_category", table_name="creators")
    op.drop_index("ix_creators_followers", table_name="creators")
    op.drop_index("ix_creators_location", table_name="creators")
    op.drop_index("ix_creators_username_lower", table_name="creators")
    op.drop_constraint(op.f("uq_creators_profile_url"), "creators", type_="unique")
    op.drop_constraint(op.f("uq_creators_username"), "creators", type_="unique")
    op.drop_constraint(op.f("ck_creators_followers_non_negative"), "creators", type_="check")
    op.drop_constraint(op.f("ck_creators_following_non_negative"), "creators", type_="check")
    op.drop_constraint(op.f("ck_creators_posts_non_negative"), "creators", type_="check")
    op.drop_column("creators", "last_post")
    op.drop_column("creators", "language")
    op.drop_column("creators", "business_account")
    op.drop_column("creators", "verified")
    op.drop_column("creators", "website")
    op.drop_column("creators", "email")
    op.drop_column("creators", "state")
    op.drop_column("creators", "city")
    op.drop_column("creators", "category")
    op.drop_column("creators", "profile_image_url")
    op.drop_column("creators", "bio")
    op.drop_column("creators", "posts")
    op.drop_column("creators", "following")
    op.drop_column("creators", "followers")
    op.drop_column("creators", "profile_url")
    op.drop_column("creators", "username")

    op.add_column("discovery_queue", sa.Column("channel_id", sa.String(length=120), nullable=True))
    op.add_column("discovery_queue", sa.Column("keyword", sa.String(length=500), nullable=True))
    op.create_unique_constraint(op.f("uq_discovery_queue_channel_id"), "discovery_queue", ["channel_id"])
    op.drop_constraint(op.f("uq_discovery_queue_profile_url"), "discovery_queue", type_="unique")
    op.drop_column("discovery_queue", "source_query")
    op.drop_column("discovery_queue", "profile_url")


def downgrade() -> None:
    op.add_column("discovery_queue", sa.Column("profile_url", sa.String(length=500), nullable=True))
    op.add_column("discovery_queue", sa.Column("source_query", sa.String(length=500), nullable=True))
    op.create_unique_constraint(op.f("uq_discovery_queue_profile_url"), "discovery_queue", ["profile_url"])
    op.drop_constraint(op.f("uq_discovery_queue_channel_id"), "discovery_queue", type_="unique")
    op.drop_column("discovery_queue", "keyword")
    op.drop_column("discovery_queue", "channel_id")

    op.add_column("creators", sa.Column("username", sa.String(length=120), nullable=True))
    op.add_column("creators", sa.Column("profile_url", sa.String(length=500), nullable=True))
    op.add_column("creators", sa.Column("followers", sa.Integer(), nullable=True))
    op.add_column("creators", sa.Column("following", sa.Integer(), nullable=True))
    op.add_column("creators", sa.Column("posts", sa.Integer(), nullable=True))
    op.add_column("creators", sa.Column("bio", sa.Text(), nullable=True))
    op.add_column("creators", sa.Column("profile_image_url", sa.String(length=1000), nullable=True))
    op.add_column("creators", sa.Column("category", sa.String(length=160), nullable=True))
    op.add_column("creators", sa.Column("city", sa.String(length=120), nullable=True))
    op.add_column("creators", sa.Column("state", sa.String(length=120), nullable=True))
    op.add_column("creators", sa.Column("email", sa.String(length=320), nullable=True))
    op.add_column("creators", sa.Column("website", sa.String(length=500), nullable=True))
    op.add_column("creators", sa.Column("verified", sa.Boolean(), nullable=True))
    op.add_column("creators", sa.Column("business_account", sa.Boolean(), nullable=True))
    op.add_column("creators", sa.Column("language", sa.String(length=80), nullable=True))
    op.add_column("creators", sa.Column("last_post", sa.Date(), nullable=True))
    op.create_unique_constraint(op.f("uq_creators_username"), "creators", ["username"])
    op.create_unique_constraint(op.f("uq_creators_profile_url"), "creators", ["profile_url"])
    op.create_check_constraint(
        op.f("ck_creators_followers_non_negative"),
        "creators",
        "followers IS NULL OR followers >= 0",
    )
    op.create_check_constraint(
        op.f("ck_creators_following_non_negative"),
        "creators",
        "following IS NULL OR following >= 0",
    )
    op.create_check_constraint(
        op.f("ck_creators_posts_non_negative"),
        "creators",
        "posts IS NULL OR posts >= 0",
    )
    op.create_index("ix_creators_username_lower", "creators", ["username"], unique=False)
    op.create_index("ix_creators_location", "creators", ["country", "state", "city"], unique=False)
    op.create_index("ix_creators_followers", "creators", ["followers"], unique=False)
    op.create_index("ix_creators_category", "creators", ["category"], unique=False)
    op.drop_index("ix_creators_keyword", table_name="creators")
    op.drop_index("ix_creators_subscriber_count", table_name="creators")
    op.drop_index("ix_creators_channel_id", table_name="creators")
    op.drop_constraint(op.f("ck_creators_view_count_non_negative"), "creators", type_="check")
    op.drop_constraint(op.f("ck_creators_video_count_non_negative"), "creators", type_="check")
    op.drop_constraint(op.f("ck_creators_subscriber_count_non_negative"), "creators", type_="check")
    op.drop_constraint(op.f("uq_creators_channel_url"), "creators", type_="unique")
    op.drop_constraint(op.f("uq_creators_channel_id"), "creators", type_="unique")
    op.drop_column("creators", "keyword")
    op.drop_column("creators", "published_at")
    op.drop_column("creators", "thumbnail")
    op.drop_column("creators", "view_count")
    op.drop_column("creators", "video_count")
    op.drop_column("creators", "subscriber_count")
    op.drop_column("creators", "description")
    op.drop_column("creators", "title")
    op.drop_column("creators", "channel_url")
    op.drop_column("creators", "channel_id")
