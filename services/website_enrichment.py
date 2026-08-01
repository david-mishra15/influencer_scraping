"""Best-effort scan of a creator's own website for a contact email.

This is a small, reusable service (no framework-specific state) so it can be
called from an API request handler or from the background worker
(`ProfileProcessor`) without duplicating crawl logic in either place.
"""

from __future__ import annotations

import httpx
from bs4 import BeautifulSoup

from config.settings import Settings
from utils.email_extraction import extract_emails, select_primary_email
from utils.logging import get_logger

logger = get_logger(__name__)

_CONTACT_PATHS: tuple[str, ...] = ("/contact", "/contact-us", "/about", "/about-us")
_MAX_PAGES = 5
_MAX_TIMEOUT_SECONDS = 8.0

_USER_AGENT = "Mozilla/5.0 (compatible; LeadDiscoveryPlatform/0.1; +https://example.local)"


class WebsiteEnrichmentService:
    """Looks for a contact email on a creator's website.

    Crawls at most `_MAX_PAGES` pages: the homepage plus a handful of common
    contact/about paths. Uses `httpx` + BeautifulSoup only (never a browser
    automation tool), applies a short timeout per request, and always fails
    gracefully -- any network, HTTP, or parsing error simply results in no
    email being found rather than raising.
    """

    def __init__(self, settings: Settings) -> None:
        self._timeout = min(float(settings.scrape_request_timeout_seconds), _MAX_TIMEOUT_SECONDS)

    async def find_contact_email(self, website_url: str | None) -> str | None:
        if not website_url:
            return None

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=True,
                headers={"User-Agent": _USER_AGENT, "Accept-Language": "en-IN,en;q=0.9"},
            ) as client:
                return await self._crawl(client, website_url)
        except Exception:
            logger.exception("Website enrichment failed unexpectedly", website_url=website_url)
            return None

    async def _crawl(self, client: httpx.AsyncClient, website_url: str) -> str | None:
        pages_fetched = 0
        base = website_url.rstrip("/")

        urls_to_try = [website_url] + [f"{base}{path}" for path in _CONTACT_PATHS]

        for url in urls_to_try:
            if pages_fetched >= _MAX_PAGES:
                break

            html = await self._safe_get(client, url)
            pages_fetched += 1

            email = self._email_from_html(html)
            if email:
                logger.info("Website enrichment found contact email", url=url)
                return email

        return None

    async def _safe_get(self, client: httpx.AsyncClient, url: str) -> str | None:
        try:
            response = await client.get(url)
        except httpx.HTTPError as exc:
            logger.info("Website enrichment request failed", url=url, error=str(exc))
            return None

        if response.status_code >= 400:
            return None

        content_type = response.headers.get("content-type", "")
        if "html" not in content_type and content_type:
            return None

        return response.text

    def _email_from_html(self, html: str | None) -> str | None:
        if not html:
            return None

        try:
            soup = BeautifulSoup(html, "html.parser")
        except Exception:
            return None

        mailto_addresses = [
            href.split("mailto:", 1)[1].split("?")[0]
            for tag in soup.find_all("a", href=True)
            if (href := tag["href"]).lower().startswith("mailto:")
        ]

        candidates = extract_emails(" ".join(mailto_addresses))
        if not candidates:
            candidates = extract_emails(soup.get_text(" "))

        return select_primary_email(candidates)
