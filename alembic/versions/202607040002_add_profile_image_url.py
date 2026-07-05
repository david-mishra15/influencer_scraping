"""add profile image url

Revision ID: 202607040002
Revises: 202607040001
Create Date: 2026-07-04 00:02:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "202607040002"
down_revision: str | None = "202607040001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("creators", sa.Column("profile_image_url", sa.String(length=1000), nullable=True))


def downgrade() -> None:
    op.drop_column("creators", "profile_image_url")
