"""Creator authority scoring (V2 Feature 9).

Authority is the *track record* dimension: how long the creator has been
publishing, how much they have published, and how reliably their catalogue
performs. It is intentionally slow-moving and orthogonal to health and
freshness -- a channel can be fresh but unproven (six months old, posting
daily), or authoritative but fading (eight years and 2,000 videos, now
declining).

All five inputs come from data already fetched: channel statistics
(``publishedAt``, ``videoCount``, ``viewCount``) plus the recent-video sample
already needed for quality metrics. Authority therefore costs no additional
YouTube quota.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from config.settings import Settings


@dataclass(frozen=True)
class CreatorAuthority:
    channel_age_years: float | None
    avg_views_lifetime: int | None
    view_stability: float | None
    authority_score: int

    def as_dict(self) -> dict[str, object]:
        return {
            "channel_age_years": self.channel_age_years,
            "avg_views_lifetime": self.avg_views_lifetime,
            "view_stability": self.view_stability,
            "authority_score": self.authority_score,
        }


class CreatorAuthorityService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def compute(
        self,
        *,
        published_at: str | None,
        video_count: int | None,
        total_view_count: int | None,
        recent_avg_views: int | None,
        now: datetime | None = None,
    ) -> CreatorAuthority:
        now = now or datetime.now(UTC)
        settings = self._settings

        channel_age_years = self._channel_age_years(published_at, now)
        avg_views_lifetime = self._avg_views_lifetime(total_view_count, video_count)
        view_stability = self._view_stability(recent_avg_views, avg_views_lifetime)

        components = {
            "channel_age": (
                self._scale(channel_age_years, settings.authority_target_channel_age_years),
                settings.authority_weight_channel_age,
            ),
            "video_count": (
                self._scale(video_count, settings.authority_target_video_count),
                settings.authority_weight_video_count,
            ),
            "total_views": (
                self._scale(total_view_count, settings.authority_target_total_views),
                settings.authority_weight_total_views,
            ),
            "average_views": (
                self._scale(avg_views_lifetime, settings.min_average_views * 10 or 5_000),
                settings.authority_weight_average_views,
            ),
            "view_stability": (
                # Unknown stability scores 0, not a neutral 50. Authority is a
                # claim about a *proven* track record, so absence of evidence
                # is the relevant signal -- the opposite of the health score's
                # view-consistency component, where an unmeasurable spread
                # (too few videos) says nothing bad about the channel.
                (view_stability if view_stability is not None else 0.0) * 100,
                settings.authority_weight_view_stability,
            ),
        }

        total_weight = sum(weight for _, weight in components.values())
        if total_weight <= 0:
            return CreatorAuthority(
                channel_age_years=channel_age_years,
                avg_views_lifetime=avg_views_lifetime,
                view_stability=view_stability,
                authority_score=0,
            )

        weighted = sum(value * weight for value, weight in components.values()) / total_weight
        return CreatorAuthority(
            channel_age_years=channel_age_years,
            avg_views_lifetime=avg_views_lifetime,
            view_stability=view_stability,
            authority_score=round(max(0.0, min(100.0, weighted))),
        )

    def _channel_age_years(self, published_at: str | None, now: datetime) -> float | None:
        if not published_at:
            return None
        try:
            created = datetime.fromisoformat(str(published_at).replace("Z", "+00:00"))
        except ValueError:
            return None
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        return round(max((now - created).days / 365.25, 0.0), 2)

    def _avg_views_lifetime(
        self, total_view_count: int | None, video_count: int | None
    ) -> int | None:
        """Lifetime views per video -- the catalogue's long-run average, as
        opposed to ``avg_views`` which describes only the recent sample."""
        if not total_view_count or not video_count:
            return None
        return round(total_view_count / video_count)

    def _view_stability(
        self, recent_avg_views: int | None, avg_views_lifetime: int | None
    ) -> float | None:
        """0.0-1.0: how close recent performance is to the lifetime average.

        1.0 means the creator is performing exactly at their historical level.
        Both under- and over-performance reduce stability, because a channel
        whose recent views are 10x its catalogue average is riding a spike,
        not demonstrating a reliable baseline -- growth is credited separately
        by ``growth_trend``, and double-counting it here would let one viral
        video inflate two scoring dimensions at once.
        """
        if not recent_avg_views or not avg_views_lifetime:
            return None
        ratio = recent_avg_views / avg_views_lifetime
        if ratio <= 0:
            return 0.0
        # Symmetric around 1.0: a 2x ratio and a 0.5x ratio score identically.
        deviation = abs(1 - min(ratio, 1 / ratio))
        return round(max(0.0, min(1.0, 1 - deviation)), 4)

    def _scale(self, value: float | int | None, target: float) -> float:
        if value is None:
            return 0.0
        if target <= 0:
            return 100.0 if value > 0 else 0.0
        return max(0.0, min(100.0, value / target * 100))
