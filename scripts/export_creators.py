"""Filtered creator CSV exports for daily automation and manual review.

Writes to the existing ``exports/`` directory -- never requires a manual
PostgreSQL query. Complements (does not replace) the full-database
``/export/csv`` API export.

Usage:
    python -m scripts.export_creators --today
    python -m scripts.export_creators --today --with-email-only
    python -m scripts.export_creators --manual-review
    python -m scripts.export_creators --from-date 2026-07-01 --to-date 2026-07-15
    python -m scripts.export_creators --outreach-ready
"""

import argparse
import asyncio
from datetime import date, datetime
from pathlib import Path

from config.settings import get_settings
from database.repositories.creator_repository import CreatorRepository
from database.session import AsyncSessionFactory, engine
from services.export import CreatorLeadExportService
from utils.logging import configure_logging, get_logger

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)


def parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def default_output_path(args: argparse.Namespace) -> Path:
    exports_dir = Path("exports")
    if args.manual_review:
        return exports_dir / "manual_review.csv"

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if args.today:
        suffix = "today"
    elif args.from_date or args.to_date:
        suffix = f"{args.from_date or 'start'}_to_{args.to_date or 'end'}"
    elif args.with_email_only:
        suffix = "with_email"
    elif args.without_email_only:
        suffix = "without_email"
    elif args.outreach_ready:
        suffix = "outreach_ready"
    else:
        suffix = "full"
    return exports_dir / f"creators_{suffix}_{timestamp}.csv"


async def export(args: argparse.Namespace) -> Path:
    if args.today:
        from_date = to_date = date.today()
    else:
        from_date = parse_date(args.from_date) if args.from_date else None
        to_date = parse_date(args.to_date) if args.to_date else None
    with_email = True if args.with_email_only else (False if args.without_email_only else None)

    async with AsyncSessionFactory() as session:
        repository = CreatorRepository(session)
        creators = await repository.list_for_export(
            from_date=from_date,
            to_date=to_date,
            with_email=with_email,
            manual_review_pending=args.manual_review,
            outreach_ready=args.outreach_ready,
        )

    exporter = CreatorLeadExportService()
    content = (
        exporter.export_manual_review(creators)
        if args.manual_review
        else exporter.export_full(creators)
    )

    output_path = Path(args.output) if args.output else default_output_path(args)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")

    logger.info("Creator export written", path=str(output_path), row_count=len(creators))
    print(f"Wrote {len(creators)} creator(s) to {output_path}")
    return output_path


async def async_main(args: argparse.Namespace) -> None:
    try:
        await export(args)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Filtered creator CSV export")
    parser.add_argument("--today", action="store_true", help="Creators first discovered today.")
    parser.add_argument("--from-date", type=str, default=None, help="Range start (YYYY-MM-DD).")
    parser.add_argument("--to-date", type=str, default=None, help="Range end (YYYY-MM-DD).")
    parser.add_argument(
        "--with-email-only", action="store_true", help="Only creators with a known primary email."
    )
    parser.add_argument(
        "--without-email-only",
        action="store_true",
        help="Only creators without a known primary email.",
    )
    parser.add_argument(
        "--manual-review",
        action="store_true",
        help="Creators pending manual review (narrower column set for research + re-import).",
    )
    parser.add_argument(
        "--outreach-ready", action="store_true", help="Only creators ready for outreach."
    )
    parser.add_argument("--output", type=str, default=None, help="Override the output CSV path.")
    args = parser.parse_args()

    if args.today and (args.from_date or args.to_date):
        parser.error("--today cannot be combined with --from-date/--to-date.")
    if args.with_email_only and args.without_email_only:
        parser.error("--with-email-only and --without-email-only are mutually exclusive.")

    asyncio.run(async_main(args))


if __name__ == "__main__":
    main()
