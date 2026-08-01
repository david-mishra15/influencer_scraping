"""add creator lead lifecycle fields and outreach logs

Revision ID: 202607040006
Revises: 202607040005
Create Date: 2026-07-15 00:06:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "202607040006"
down_revision: str | None = "202607040005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    email_source = postgresql.ENUM(
        "description", "website", "manual", name="email_source"
    )
    manual_review_status = postgresql.ENUM(
        "pending", "reviewed", "email_not_found", "not_required", name="manual_review_status"
    )
    outreach_status = postgresql.ENUM(
        "not_ready", "ready", "sent", "failed", "replied", "do_not_contact", name="outreach_status"
    )
    email_source.create(bind, checkfirst=True)
    manual_review_status.create(bind, checkfirst=True)
    outreach_status.create(bind, checkfirst=True)

    op.add_column("creators", sa.Column("email_source", email_source, nullable=True))
    op.add_column(
        "creators",
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "creators",
        sa.Column(
            "manual_review_status",
            manual_review_status,
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "creators", sa.Column("manual_reviewed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "creators",
        sa.Column(
            "outreach_status",
            outreach_status,
            nullable=False,
            server_default="not_ready",
        ),
    )
    op.add_column(
        "creators", sa.Column("outreach_sent_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "creators",
        sa.Column("outreach_attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "creators",
        sa.Column("do_not_contact", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    # Backfill: creators that already have a known email don't need manual
    # research, so they shouldn't sit in the PENDING manual-review queue.
    op.execute(
        "UPDATE creators SET manual_review_status = 'not_required' "
        "WHERE contact_email IS NOT NULL OR primary_email IS NOT NULL"
    )

    op.create_index(
        "ix_creators_manual_review_status", "creators", ["manual_review_status"], unique=False
    )
    op.create_index("ix_creators_outreach_status", "creators", ["outreach_status"], unique=False)
    op.create_index("ix_creators_do_not_contact", "creators", ["do_not_contact"], unique=False)

    outreach_log_status = sa.Enum("sent", "failed", name="outreach_log_status")
    op.create_table(
        "outreach_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("creator_id", sa.Integer(), nullable=False),
        sa.Column("recipient_email", sa.String(length=320), nullable=False),
        sa.Column("subject", sa.String(length=500), nullable=False),
        sa.Column("status", outreach_log_status, nullable=False),
        sa.Column("provider", sa.String(length=100), nullable=False),
        sa.Column("provider_message_id", sa.String(length=300), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["creator_id"], ["creators.id"], name=op.f("fk_outreach_logs_creator_id_creators"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outreach_logs")),
    )
    op.create_index("ix_outreach_logs_creator_id", "outreach_logs", ["creator_id"], unique=False)
    op.create_index("ix_outreach_logs_status", "outreach_logs", ["status"], unique=False)
    op.create_index("ix_outreach_logs_created_at", "outreach_logs", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_outreach_logs_created_at", table_name="outreach_logs")
    op.drop_index("ix_outreach_logs_status", table_name="outreach_logs")
    op.drop_index("ix_outreach_logs_creator_id", table_name="outreach_logs")
    op.drop_table("outreach_logs")
    sa.Enum(name="outreach_log_status").drop(op.get_bind(), checkfirst=True)

    op.drop_index("ix_creators_do_not_contact", table_name="creators")
    op.drop_index("ix_creators_outreach_status", table_name="creators")
    op.drop_index("ix_creators_manual_review_status", table_name="creators")

    op.drop_column("creators", "do_not_contact")
    op.drop_column("creators", "outreach_attempts")
    op.drop_column("creators", "outreach_sent_at")
    op.drop_column("creators", "outreach_status")
    op.drop_column("creators", "manual_reviewed_at")
    op.drop_column("creators", "manual_review_status")
    op.drop_column("creators", "email_verified")
    op.drop_column("creators", "email_source")

    bind = op.get_bind()
    postgresql.ENUM(name="outreach_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="manual_review_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="email_source").drop(bind, checkfirst=True)
