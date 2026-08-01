from unittest.mock import AsyncMock

from database.repositories.creator_repository import CreatorRepository
from models.creator import Creator, EmailSource, ManualReviewStatus, OutreachStatus
from services.lead_enrichment import LeadEnrichmentResult, email_source_from_enrichment


def _creator(**overrides) -> Creator:
    base = {
        "channel_id": "UC1",
        "channel_url": "https://www.youtube.com/channel/UC1",
        "title": "Tech India",
        "manual_review_status": ManualReviewStatus.PENDING,
        "outreach_status": OutreachStatus.NOT_READY,
        "do_not_contact": False,
    }
    base.update(overrides)
    return Creator(**base)


async def test_mark_email_discovered_upgrades_pending_creator() -> None:
    creator = _creator()
    repository = CreatorRepository(AsyncMock())

    await repository.mark_email_discovered(creator, EmailSource.DESCRIPTION)

    assert creator.email_source == EmailSource.DESCRIPTION
    assert creator.manual_review_status == ManualReviewStatus.NOT_REQUIRED
    assert creator.outreach_status == OutreachStatus.READY


async def test_mark_email_discovered_does_not_downgrade_advanced_status() -> None:
    """A creator a human already REVIEWED and already SENT outreach to must
    keep that status even if a routine re-discovery finds the same email
    again."""
    creator = _creator(
        manual_review_status=ManualReviewStatus.REVIEWED,
        outreach_status=OutreachStatus.SENT,
    )
    repository = CreatorRepository(AsyncMock())

    await repository.mark_email_discovered(creator, EmailSource.WEBSITE)

    assert creator.manual_review_status == ManualReviewStatus.REVIEWED
    assert creator.outreach_status == OutreachStatus.SENT


async def test_mark_email_discovered_respects_do_not_contact() -> None:
    creator = _creator(do_not_contact=True)
    repository = CreatorRepository(AsyncMock())

    await repository.mark_email_discovered(creator, EmailSource.DESCRIPTION)

    assert creator.outreach_status == OutreachStatus.NOT_READY


async def test_apply_manual_email_sets_fields_and_marks_reviewed() -> None:
    creator = _creator()
    repository = CreatorRepository(AsyncMock())

    await repository.apply_manual_email(creator, "hello@example.com")

    assert creator.primary_email == "hello@example.com"
    assert creator.email_source == EmailSource.MANUAL
    assert creator.manual_review_status == ManualReviewStatus.REVIEWED
    assert creator.manual_reviewed_at is not None
    assert creator.outreach_status == OutreachStatus.READY


async def test_apply_manual_email_respects_do_not_contact() -> None:
    creator = _creator(do_not_contact=True)
    repository = CreatorRepository(AsyncMock())

    await repository.apply_manual_email(creator, "hello@example.com")

    assert creator.outreach_status == OutreachStatus.NOT_READY


async def test_mark_manual_review_status_sets_status_and_timestamp() -> None:
    creator = _creator()
    repository = CreatorRepository(AsyncMock())

    await repository.mark_manual_review_status(creator, ManualReviewStatus.EMAIL_NOT_FOUND)

    assert creator.manual_review_status == ManualReviewStatus.EMAIL_NOT_FOUND
    assert creator.manual_reviewed_at is not None


def _enrichment(**overrides) -> LeadEnrichmentResult:
    base = {
        "primary_email": None,
        "all_emails": None,
        "contact_email": None,
        "website_url": None,
        "instagram_url": None,
        "facebook_url": None,
        "linkedin_url": None,
        "twitter_url": None,
        "telegram_url": None,
        "discord_url": None,
    }
    base.update(overrides)
    return LeadEnrichmentResult(**base)


def test_email_source_from_enrichment_returns_none_when_no_email_found() -> None:
    assert email_source_from_enrichment(_enrichment()) is None


def test_email_source_from_enrichment_is_description_when_no_website_override() -> None:
    result = _enrichment(primary_email="hi@example.com", contact_email="hi@example.com")

    assert email_source_from_enrichment(result) == EmailSource.DESCRIPTION


def test_email_source_from_enrichment_is_website_when_website_email_wins() -> None:
    result = _enrichment(
        primary_email="hi@example.com",
        contact_email="contact@website.example",
        website_url="https://website.example",
    )

    assert email_source_from_enrichment(result) == EmailSource.WEBSITE
