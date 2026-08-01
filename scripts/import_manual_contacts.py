"""Safe CSV import for manually-researched contact emails.

Round-trips with ``scripts/export_creators.py --manual-review``: export
creators without a known email, fill in the ``primary_email`` column by hand
where you found one, then import it back.

Usage:
    python -m scripts.import_manual_contacts --file exports/manual_review.csv
"""

import argparse
import asyncio
import csv
from dataclasses import dataclass
from pathlib import Path

from config.settings import get_settings
from database.repositories.creator_repository import CreatorRepository
from database.session import AsyncSessionFactory, engine
from models.creator import ManualReviewStatus
from utils.email_extraction import is_valid_email
from utils.logging import configure_logging, get_logger

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)

# Optional values a reviewer can type into the manual_review_status column
# to explicitly record "I looked and there is no email" without providing one.
_EMAIL_NOT_FOUND_MARKERS = {"email_not_found", "not found", "no email", "none"}


@dataclass
class ImportSummary:
    processed: int = 0
    updated: int = 0
    skipped: int = 0
    invalid: int = 0
    not_found: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "processed": self.processed,
            "updated": self.updated,
            "skipped": self.skipped,
            "invalid": self.invalid,
            "not_found": self.not_found,
        }


async def import_rows(rows: list[dict[str, str]], repository: CreatorRepository) -> ImportSummary:
    """Matches rows to creators by ``channel_id``, never inserts a new
    creator, never overwrites a valid DB value with a blank CSV cell, and
    rejects malformed emails outright. Only ``primary_email`` and
    manual-review status are ever touched -- every other exported column
    (title, channel_url, description, ...) is read-only context for the
    reviewer and is ignored on import.
    """
    summary = ImportSummary()

    for row in rows:
        summary.processed += 1
        channel_id = (row.get("channel_id") or "").strip()
        if not channel_id:
            summary.skipped += 1
            continue

        creator = await repository.get_by_channel_id(channel_id)
        if creator is None:
            summary.not_found += 1
            continue

        email = (row.get("primary_email") or "").strip()
        status_hint = (row.get("manual_review_status") or "").strip().lower()

        if not email:
            if status_hint in _EMAIL_NOT_FOUND_MARKERS:
                await repository.mark_manual_review_status(
                    creator, ManualReviewStatus.EMAIL_NOT_FOUND
                )
                summary.updated += 1
            else:
                summary.skipped += 1
            continue

        if not is_valid_email(email):
            summary.invalid += 1
            continue

        await repository.apply_manual_email(creator, email.lower())
        summary.updated += 1

    return summary


async def async_main(file_path: Path) -> ImportSummary:
    with file_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    try:
        async with AsyncSessionFactory() as session:
            repository = CreatorRepository(session)
            summary = await import_rows(rows, repository)
            await session.commit()
        return summary
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Import manually-researched contact emails")
    parser.add_argument("--file", type=str, required=True, help="Path to the manual-review CSV.")
    args = parser.parse_args()

    file_path = Path(args.file)
    if not file_path.exists():
        parser.error(f"File not found: {file_path}")

    summary = asyncio.run(async_main(file_path))

    print(
        "Import summary: "
        f"processed={summary.processed} updated={summary.updated} "
        f"skipped={summary.skipped} invalid={summary.invalid} not_found={summary.not_found}"
    )
    logger.info("Manual contact import completed", **summary.as_dict())


if __name__ == "__main__":
    main()
