"""Parses free-form text (typically a YouTube channel description) for
social profile links and a personal/business website.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

_URL_PATTERN = re.compile(r"(?:https?://|www\.)[^\s<>\"'\]\)]+", re.IGNORECASE)

_TRAILING_PUNCTUATION = ").,;:!?\u2019\u201d\"'"

_PLATFORM_HOSTS: dict[str, tuple[str, ...]] = {
    "instagram_url": ("instagram.com", "instagr.am"),
    "facebook_url": ("facebook.com", "fb.com", "fb.watch"),
    "linkedin_url": ("linkedin.com", "lnkd.in"),
    "twitter_url": ("twitter.com", "x.com"),
    "telegram_url": ("t.me", "telegram.me", "telegram.org"),
    "discord_url": ("discord.gg", "discord.com", "discordapp.com"),
}

# Hosts that should never be reported back as the creator's own website.
_NON_WEBSITE_HOSTS = (
    "youtube.com",
    "youtu.be",
    "google.com",
    "goo.gl",
)

SOCIAL_LINK_FIELDS: tuple[str, ...] = (
    "instagram_url",
    "facebook_url",
    "linkedin_url",
    "twitter_url",
    "telegram_url",
    "discord_url",
)


def extract_social_links(text: str | None) -> dict[str, str | None]:
    """Extract one URL per known platform, plus a generic `website_url`.

    The first matching URL per platform wins; later duplicates are ignored.
    A URL is treated as the creator's website only if it doesn't match any
    known social platform or video/redirect host.
    """
    result: dict[str, str | None] = {field: None for field in SOCIAL_LINK_FIELDS}
    result["website_url"] = None

    if not text:
        return result

    for raw_url in _URL_PATTERN.findall(text):
        url = _normalize_url(raw_url)
        if url is None:
            continue

        host = _host(url)
        if host is None:
            continue

        platform_field = _matching_platform_field(host)
        if platform_field is not None:
            if result[platform_field] is None:
                result[platform_field] = url
            continue

        if result["website_url"] is None and not _is_excluded_website_host(host):
            result["website_url"] = url

    return result


def _matching_platform_field(host: str) -> str | None:
    for field, hosts in _PLATFORM_HOSTS.items():
        if any(host == known or host.endswith(f".{known}") for known in hosts):
            return field
    return None


def _is_excluded_website_host(host: str) -> bool:
    return any(host == excluded or host.endswith(f".{excluded}") for excluded in _NON_WEBSITE_HOSTS)


def _normalize_url(raw_url: str) -> str | None:
    cleaned = raw_url.strip().rstrip(_TRAILING_PUNCTUATION)
    if not cleaned:
        return None

    if cleaned.lower().startswith("www."):
        cleaned = f"https://{cleaned}"

    if not cleaned.lower().startswith(("http://", "https://")):
        return None

    return cleaned


def _host(url: str) -> str | None:
    try:
        netloc = urlparse(url).netloc.lower()
    except ValueError:
        return None
    if not netloc:
        return None
    # Strip credentials/port if present.
    netloc = netloc.split("@")[-1].split(":")[0]
    return netloc[4:] if netloc.startswith("www.") else netloc
