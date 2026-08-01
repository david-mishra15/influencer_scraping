from dataclasses import dataclass

from config.settings import Settings


@dataclass(frozen=True)
class ValidationResult:
    accepted: bool
    reason: str | None = None


class CreatorValidator:
    """Applies MVP acceptance rules for Indian YouTube creator discovery."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def validate(self, channel: dict) -> ValidationResult:
        subscriber_count = channel.get("subscriber_count")
        if subscriber_count is None:
            return ValidationResult(False, "missing subscriber count")
        if subscriber_count < self._settings.creator_min_subscribers:
            return ValidationResult(False, "below subscriber threshold")
        if subscriber_count > self._settings.creator_max_subscribers:
            return ValidationResult(False, "above subscriber threshold")

        country = channel.get("country")
        if country and country != "India":
            return ValidationResult(False, "channel does not match Indian creator filters")
        return ValidationResult(True)
