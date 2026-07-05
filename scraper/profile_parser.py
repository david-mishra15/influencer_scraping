import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from bs4 import BeautifulSoup

from scraper.url_utils import normalize_instagram_profile_url


@dataclass(frozen=True)
class ParsedProfile:
    username: str
    profile_url: str
    followers: int | None
    following: int | None
    posts: int | None
    bio: str | None
    profile_image_url: str | None
    website: str | None
    verified: bool
    business_account: bool
    last_scraped: datetime


def parse_count(value: str | int | None) -> int | None:
    """Parse Instagram-style compact counts such as 12.4K or 1M."""
    if value is None:
        return None
    if isinstance(value, int):
        return value

    compact = value.replace(",", "").strip().lower()
    match = re.search(r"(?P<number>\d+(?:\.\d+)?)\s*(?P<suffix>[km]?)", compact)
    if not match:
        return None

    number = float(match.group("number"))
    suffix = match.group("suffix")
    multiplier = {"": 1, "k": 1_000, "m": 1_000_000}[suffix]
    return int(number * multiplier)


class InstagramProfileParser:
    """Extracts public profile metadata from an Instagram profile HTML document."""

    def parse(self, html: str, profile_url: str) -> ParsedProfile:
        normalized_url = normalize_instagram_profile_url(profile_url)
        if normalized_url is None:
            raise ValueError("Profile URL is not a valid Instagram profile URL")

        soup = BeautifulSoup(html, "html.parser")
        username = normalized_url.rstrip("/").split("/")[-1]
        description = self._meta_content(soup, "description") or ""
        title = soup.title.string if soup.title and soup.title.string else ""
        json_ld = self._json_ld(soup)

        return ParsedProfile(
            username=username,
            profile_url=normalized_url,
            followers=self._followers_from_description(description),
            following=self._label_count(description, "Following"),
            posts=self._label_count(description, "Posts"),
            bio=self._bio_from_description(description),
            profile_image_url=self._profile_image(soup, json_ld),
            website=self._website(json_ld),
            verified="verified" in title.lower() or '"is_verified":true' in html.lower(),
            business_account='"is_business_account":true' in html.lower(),
            last_scraped=datetime.now(UTC),
        )

    def _meta_content(self, soup: BeautifulSoup, name: str) -> str | None:
        tag = soup.find("meta", attrs={"name": name})
        if tag and isinstance(tag.get("content"), str):
            return tag["content"]
        property_tag = soup.find("meta", attrs={"property": f"og:{name}"})
        if property_tag and isinstance(property_tag.get("content"), str):
            return property_tag["content"]
        return None

    def _json_ld(self, soup: BeautifulSoup) -> dict[str, object]:
        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            try:
                data = json.loads(script.string or "{}")
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                return data
        return {}

    def _followers_from_description(self, description: str) -> int | None:
        return self._label_count(description, "Followers")

    def _label_count(self, description: str, label: str) -> int | None:
        match = re.search(rf"([\d,.]+[KkMm]?)\s+{re.escape(label)}", description)
        return parse_count(match.group(1)) if match else None

    def _bio_from_description(self, description: str) -> str | None:
        parts = description.split(" - ", maxsplit=1)
        if len(parts) != 2:
            return None
        bio = parts[1].strip().strip('"')
        return bio or None

    def _profile_image(self, soup: BeautifulSoup, json_ld: dict[str, object]) -> str | None:
        image = json_ld.get("image")
        if isinstance(image, str):
            return image
        tag = soup.find("meta", attrs={"property": "og:image"})
        if tag and isinstance(tag.get("content"), str):
            return tag["content"]
        return None

    def _website(self, json_ld: dict[str, object]) -> str | None:
        url = json_ld.get("url")
        return url if isinstance(url, str) and "instagram.com" not in url else None
