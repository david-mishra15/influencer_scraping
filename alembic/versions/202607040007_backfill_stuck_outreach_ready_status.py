"""backfill outreach_status=ready for existing creators with an email

Revision ID: 202607040007
Revises: 202607040006
Create Date: 2026-07-17 00:07:00.000000

Data-only backfill. Migration 202607040006 added ``outreach_status`` with a
column-level default of ``not_ready`` and correctly backfilled
``manual_review_status``, but never advanced ``outreach_status`` for rows
that already had an email at that point -- and until this release, three
of the app's creator-persist call sites (``services/discovery_runner.py``,
``services/profile_processor.py``, ``api/youtube_routes.py``) wrote
``primary_email``/``contact_email`` via ``CreatorRepository.upsert`` without
ever calling ``CreatorRepository.mark_email_discovered``, so no code path
ever flipped those existing rows to READY. This migration is the one-time
catch-up; going forward the fixed call sites keep new/re-discovered emails
in sync automatically.

Safety:
 - Only touches rows currently ``outreach_status = 'not_ready'`` -- SENT,
   FAILED, REPLIED and DO_NOT_CONTACT rows are never touched (no downgrade
   possible, since we only ever move FROM not_ready).
 - Only touches rows with ``do_not_contact = false``.
 - ``email_source`` is filled only where it is currently NULL (never
   overwrites a source already recorded, e.g. MANUAL from a prior CSV
   import), inferred with the same heuristic used at discovery time:
   WEBSITE if the contact email differs from the description-derived
   primary email and a website is on file, otherwise DESCRIPTION.
 - ``email_verified`` is never touched -- no verification has actually
   occurred, so it must stay false.
 - ``manual_review_status`` is not touched by this migration at all.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "202607040007"
down_revision: str | None = "202607040006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A bare string literal assigned directly to an enum column gets an
    # implicit "unknown"-literal coercion from Postgres, but a literal used
    # inside a CASE/COALESCE expression does not: Postgres resolves the CASE
    # branches' type as `text` (since both are plain string literals), and
    # `COALESCE(email_source /* email_source enum */, <text>)` then fails
    # with "COALESCE types email_source and text cannot be matched". Casting
    # each literal to its actual Postgres enum type (created in 202607040006:
    # `email_source` = description/website/manual, `outreach_status` =
    # not_ready/ready/sent/failed/replied/do_not_contact) makes every branch
    # match the column's real type so the assignment type-checks.
    op.execute(
        """
        UPDATE creators
        SET
            outreach_status = 'ready'::outreach_status,
            email_source = COALESCE(
                email_source,
                CASE
                    WHEN website_url IS NOT NULL
                         AND contact_email IS NOT NULL
                         AND contact_email <> primary_email
                    THEN 'website'::email_source
                    ELSE 'description'::email_source
                END
            )
        WHERE primary_email IS NOT NULL
          AND outreach_status = 'not_ready'::outreach_status
          AND do_not_contact = false
        """
    )


def downgrade() -> None:
    # Not meaningfully reversible: after upgrade() runs there is no reliable
    # way to distinguish rows that were already 'ready'/had an email_source
    # for another reason from the ones this migration just backfilled.
    pass
