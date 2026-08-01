"""Utilities for pulling valid contact emails out of free-form text.

Used both when parsing a YouTube channel description and when scanning a
creator's own website for a contact address.
"""

from __future__ import annotations

import re

from email_validator import EmailNotValidError, validate_email

# Deliberately permissive on the local part (matches abc@gmail.com,
# contact@company.in, hello@startup.co, support@example.org, etc.) while
# still requiring a plausible domain with a real TLD. Final validity is
# always confirmed with `email_validator`, this regex only narrows candidates.
_EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9._%+\-]*[A-Za-z0-9])?"
    r"@"
    r"[A-Za-z0-9](?:[A-Za-z0-9.\-]*[A-Za-z0-9])?"
    r"\.[A-Za-z]{2,24}"
)

_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp")

# Local-part prefixes that indicate a "business" mailbox rather than a
# personal one; preferred when picking a single primary email.
_PRIORITY_PREFIXES = (
    "contact",
    "business",
    "collab",
    "collaboration",
    "partnership",
    "partnerships",
    "info",
    "hello",
    "support",
    "team",
    "sales",
    "press",
    "media",
)


def extract_emails(text: str | None) -> list[str]:
    """Return de-duplicated, validated emails found in `text`, in order found."""
    if not text:
        return []

    seen: set[str] = set()
    valid_emails: list[str] = []

    for match in _EMAIL_PATTERN.findall(text):
        candidate = match.strip().strip(".,;:!?()[]{}<>\"'").lower()
        if not candidate or candidate in seen:
            continue
        if not _is_valid_email(candidate):
            continue
        seen.add(candidate)
        valid_emails.append(candidate)

    return valid_emails


def select_primary_email(emails: list[str]) -> str | None:
    """Pick the most likely business/contact address from a list of emails."""
    if not emails:
        return None

    for prefix in _PRIORITY_PREFIXES:
        for email in emails:
            local_part = email.split("@", 1)[0]
            if local_part == prefix or local_part.startswith(f"{prefix}."):
                return email

    return emails[0]


def is_valid_email(candidate: str) -> bool:
    """Public validity check for a single already-extracted email string
    (e.g. one typed into a manual-review CSV), as opposed to `extract_emails`
    which scans free-form text for candidates."""
    return _is_valid_email(candidate.strip().lower())


def _is_valid_email(candidate: str) -> bool:
    if candidate.endswith(_IMAGE_EXTENSIONS):
        return False
    try:
        validate_email(candidate, check_deliverability=False)
    except EmailNotValidError:
        return False
    return True
