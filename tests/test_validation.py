from datetime import UTC, datetime

from config.settings import Settings
from scraper.profile_parser import ParsedProfile
from services.validation import CreatorValidator


def _profile(followers: int | None, bio: str = "Mumbai food creator") -> ParsedProfile:
    return ParsedProfile(
        username="creator",
        profile_url="https://www.instagram.com/creator/",
        followers=followers,
        following=100,
        posts=40,
        bio=bio,
        profile_image_url=None,
        website=None,
        verified=False,
        business_account=False,
        last_scraped=datetime.now(UTC),
    )


def test_validator_accepts_indian_micro_influencer() -> None:
    result = CreatorValidator(Settings()).validate(_profile(12_000))

    assert result.accepted is True


def test_validator_rejects_outside_follower_range() -> None:
    validator = CreatorValidator(Settings())

    assert validator.validate(_profile(4_999)).accepted is False
    assert validator.validate(_profile(40_001)).accepted is False


def test_validator_rejects_non_indian_profiles() -> None:
    result = CreatorValidator(Settings()).validate(_profile(10_000, bio="Paris fashion creator"))

    assert result.accepted is False
