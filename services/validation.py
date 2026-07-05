from dataclasses import dataclass

from config.settings import Settings
from scraper.profile_parser import ParsedProfile


@dataclass(frozen=True)
class ValidationResult:
    accepted: bool
    reason: str | None = None


class CreatorValidator:
    """Applies MVP acceptance rules for Indian micro-influencer discovery."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._india_terms = {
            "india",
            "indian",
            "mumbai",
            "delhi",
            "bangalore",
            "bengaluru",
            "hyderabad",
            "chennai",
            "pune",
            "kolkata",
            "ahmedabad",
            "jaipur",
            "kerala",
            "maharashtra",
            "karnataka",
        }

    def validate(self, profile: ParsedProfile) -> ValidationResult:
        if profile.followers is None:
            return ValidationResult(False, "missing follower count")
        if profile.followers < self._settings.creator_min_followers:
            return ValidationResult(False, "below follower threshold")
        if profile.followers > self._settings.creator_max_followers:
            return ValidationResult(False, "above follower threshold")
        if not self._looks_indian(profile):
            return ValidationResult(False, "profile does not match Indian creator heuristics")
        return ValidationResult(True)

    def _looks_indian(self, profile: ParsedProfile) -> bool:
        haystack = " ".join(
            value.lower()
            for value in [profile.bio, profile.website, profile.profile_url, profile.username]
            if value
        )
        return any(term in haystack for term in self._india_terms)
