"""add lead generation fields

Revision ID: 202607040004
Revises: 202607040003
Create Date: 2026-07-04 00:04:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "202607040004"
down_revision: str | None = "202607040003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("creators", sa.Column("primary_email", sa.String(length=320), nullable=True))
    op.add_column("creators", sa.Column("all_emails", sa.Text(), nullable=True))
    op.add_column("creators", sa.Column("contact_email", sa.String(length=320), nullable=True))
    op.add_column("creators", sa.Column("website_url", sa.String(length=500), nullable=True))
    op.add_column("creators", sa.Column("instagram_url", sa.String(length=500), nullable=True))
    op.add_column("creators", sa.Column("facebook_url", sa.String(length=500), nullable=True))
    op.add_column("creators", sa.Column("linkedin_url", sa.String(length=500), nullable=True))
    op.add_column("creators", sa.Column("twitter_url", sa.String(length=500), nullable=True))
    op.add_column("creators", sa.Column("telegram_url", sa.String(length=500), nullable=True))
    op.add_column("creators", sa.Column("discord_url", sa.String(length=500), nullable=True))

    op.create_index(
        "ix_creators_contact_email", "creators", ["contact_email"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_creators_contact_email", table_name="creators")

    op.drop_column("creators", "discord_url")
    op.drop_column("creators", "telegram_url")
    op.drop_column("creators", "twitter_url")
    op.drop_column("creators", "linkedin_url")
    op.drop_column("creators", "facebook_url")
    op.drop_column("creators", "instagram_url")
    op.drop_column("creators", "website_url")
    op.drop_column("creators", "contact_email")
    op.drop_column("creators", "all_emails")
    op.drop_column("creators", "primary_email")
