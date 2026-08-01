"""Controlled, batch-limited outreach sending with a mandatory dry-run mode.

Usage:
    python -m scripts.run_outreach --limit 20 --dry-run
    python -m scripts.run_outreach --limit 20

``--dry-run`` selects eligible creators and renders the subject/body for
each one without sending anything or changing any status. Real sending
requires SMTP credentials (OUTREACH_SMTP_HOST / OUTREACH_FROM_EMAIL) to be
configured; without them the run fails fast with a clear error instead of
silently doing nothing.

CSV test mode -- an additional, isolated recipient source for local test
sends. Never touches PostgreSQL: no creator/outreach_logs reads or writes,
no outreach_status. Sends through the exact same SMTP provider and
templates/ files as the production workflow above.

    python -m scripts.run_outreach --csv test_data/friends.csv --dry-run
    python -m scripts.run_outreach --csv test_data/friends.csv
"""

import argparse
import asyncio
import sys
from pathlib import Path

from config.settings import get_settings
from database.session import AsyncSessionFactory, engine
from services.csv_outreach import CsvOutreachService, read_csv_recipients
from services.email_provider import SmtpEmailProvider
from services.outreach_service import OutreachService
from utils.logging import configure_logging, get_logger

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)

# Template copy (e.g. the "\U0001f680" in outreach_subject.txt) may contain
# non-ASCII characters. Windows consoles often default stdout to a legacy
# code page (cp1252) that can't encode them, crashing the print() calls
# below even though the same run succeeds inside the Linux Docker container.
# Force UTF-8 so preview/summary output works regardless of host console.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _build_provider(dry_run: bool) -> SmtpEmailProvider | None:
    """Shared by both the database and CSV workflows so there is exactly one
    place that constructs/validates the SMTP provider."""
    if dry_run:
        return None
    provider = SmtpEmailProvider(settings)
    if not provider.is_configured():
        raise SystemExit(
            "Outreach SMTP provider is not configured. Set OUTREACH_SMTP_HOST and "
            "OUTREACH_FROM_EMAIL, or pass --dry-run to preview without sending."
        )
    return provider


async def run_database_mode(limit: int, dry_run: bool) -> None:
    provider = _build_provider(dry_run)
    async with AsyncSessionFactory() as session:
        service = OutreachService(session, settings, provider=provider)
        summary = await service.run(limit=limit, dry_run=dry_run)

        if dry_run:
            print(f"[DRY RUN] {len(summary.previews)} creator(s) would be emailed:")
            for preview in summary.previews:
                print(f"  - {preview.title} <{preview.recipient_email}> :: {preview.subject}")
        else:
            print(
                f"Outreach run finished: sent={summary.sent_count} "
                f"failed={summary.failed_count} skipped_duplicate={summary.skipped_duplicate}"
            )


async def run_csv_mode(csv_path: Path, dry_run: bool) -> None:
    provider = _build_provider(dry_run)
    recipients = read_csv_recipients(csv_path)
    service = CsvOutreachService(provider=provider)
    summary = service.run(recipients, dry_run=dry_run)

    if dry_run:
        print(f"[CSV DRY RUN] {len(summary.previews)} recipient(s) would be emailed:")
        for preview in summary.previews:
            print(f"  - {preview.name} <{preview.email}> :: {preview.subject}")
    else:
        print(f"CSV outreach run finished: sent={summary.sent_count} failed={summary.failed_count}")


async def async_main(limit: int, dry_run: bool, csv_path: str | None) -> None:
    try:
        if csv_path is not None:
            # CSV mode never opens a database session at all.
            await run_csv_mode(Path(csv_path), dry_run)
            return

        await run_database_mode(limit, dry_run)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Controlled email outreach runner")
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Max creators to consider this run (capped by config). Ignored in --csv mode.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Select and render outreach without sending anything or changing any status.",
    )
    parser.add_argument(
        "--csv",
        type=str,
        default=None,
        help=(
            "Send a CSV test batch (name,email columns) instead of querying the database. "
            "No creator/outreach_logs tables are touched in this mode."
        ),
    )
    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be at least 1.")
    if args.csv is not None and not Path(args.csv).exists():
        parser.error(f"File not found: {args.csv}")

    asyncio.run(async_main(args.limit, args.dry_run, args.csv))


if __name__ == "__main__":
    main()
