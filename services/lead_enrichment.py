"""Derives lead-generation fields (contact email + social links) for a
YouTube channel from its description and, when a website is present, a
best-effort scan of that website.

This is the single place that combines email extraction, social link
extraction, and website enrichment, so both the synchronous API request
path (`api/youtube_routes.py`) and the background worker
(`services/profile_processor.py`) get identical behaviour without
duplicating logic.
"""

from __future__ import annotations

from dataclasses import dataclass

from config.settings import Settings
from models.creator import EmailSource
from services.website_enrichment import WebsiteEnrichmentService
from utils.email_extraction import extract_emails, select_primary_email
from utils.logging import get_logger
from utils.social_links import extract_social_links

logger = get_logger(__name__)


@dataclass(frozen=True)
class LeadEnrichmentResult:
    primary_email: str | None
    all_emails: str | None
    contact_email: str | None
    website_url: str | None
    instagram_url: str | None
    facebook_url: str | None
    linkedin_url: str | None
    twitter_url: str | None
    telegram_url: str | None
    discord_url: str | None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "primary_email": self.primary_email,
            "all_emails": self.all_emails,
            "contact_email": self.contact_email,
            "website_url": self.website_url,
            "instagram_url": self.instagram_url,
            "facebook_url": self.facebook_url,
            "linkedin_url": self.linkedin_url,
            "twitter_url": self.twitter_url,
            "telegram_url": self.telegram_url,
            "discord_url": self.discord_url,
        }


class LeadEnrichmentService:
    """Turns a channel description into contact + social fields.

    Email priority: if the creator's website yields a contact email, it wins;
    otherwise the best email found in the description is used. Failures in
    website enrichment never raise -- they just fall back to the
    description-derived email.
    """

    def __init__(
        self,
        settings: Settings,
        website_enrichment: WebsiteEnrichmentService | None = None,
    ) -> None:
        self._website_enrichment = website_enrichment or WebsiteEnrichmentService(settings)

    async def enrich(self, description: str | None) -> LeadEnrichmentResult:
        social_links = extract_social_links(description)
        description_emails = extract_emails(description)
        primary_email = select_primary_email(description_emails)
        all_emails = ", ".join(description_emails) if description_emails else None

        website_url = social_links["website_url"]
        contact_email = primary_email

        if website_url:
            website_email = await self._safe_website_lookup(website_url)
            if website_email:
                contact_email = website_email

        return LeadEnrichmentResult(
            primary_email=primary_email,
            all_emails=all_emails,
            contact_email=contact_email,
            website_url=website_url,
            instagram_url=social_links["instagram_url"],
            facebook_url=social_links["facebook_url"],
            linkedin_url=social_links["linkedin_url"],
            twitter_url=social_links["twitter_url"],
            telegram_url=social_links["telegram_url"],
            discord_url=social_links["discord_url"],
        )

    async def _safe_website_lookup(self, website_url: str) -> str | None:
        try:
            return await self._website_enrichment.find_contact_email(website_url)
        except Exception:
            logger.exception("Lead enrichment website lookup failed", website_url=website_url)
            return None


def email_source_from_enrichment(result: LeadEnrichmentResult) -> EmailSource | None:
    """Infers where an enrichment's ``contact_email`` came from, so every
    caller that persists a creator can tell ``CreatorRepository
    .mark_email_discovered`` the right source consistently. Returns ``None``
    when no email was found (nothing to mark)."""
    if not result.contact_email:
        return None
    email_from_website = result.website_url and result.contact_email != result.primary_email
    return EmailSource.WEBSITE if email_from_website else EmailSource.DESCRIPTION
