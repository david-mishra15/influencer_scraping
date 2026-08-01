"""Deep per-video analysis (V2 Feature 3).

V1 judged a channel largely by subscriber count plus a mean of recent views.
That is easy to game and blind to the shape of a channel's performance. This
module analyses the actual video sample and answers the questions subscriber
count cannot:

* Is view performance *consistent*, or is one viral video carrying a dead
  channel? (``median_views``, ``view_consistency``)
* Does the creator publish on a rhythm, or in abandoned bursts?
  (``upload_frequency_per_month``, ``avg_upload_gap_days``,
  ``max_upload_gap_days``)
* Do viewers actually interact? (``interaction_rate`` -- likes+comments per
  view, which is independent of subscriber count and therefore of subscriber
  fraud)

This service deliberately does *not* recompute the five metrics V1 already
owns (``avg_views``, ``engagement_rate``, ``last_upload_*``,
``uploads_last_90_days``, ``growth_trend``). ``QualityMetricsService`` stays
the single source of truth for those; ``CreatorAnalysisService`` combines the
two so a channel is never described by two disagreeing numbers.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from config.settings import Settings


@dataclass(frozen=True)
class VideoAnalysis:
    """Shape-of-performance metrics derived from a channel's video sample."""

    sample_size: int
    median_views: int | None
    view_consistency: float | None
    upload_frequency_per_month: float | None
    avg_upload_gap_days: float | None
    max_upload_gap_days: int | None
    interaction_rate: float | None

    def as_dict(self) -> dict[str, object]:
        return {
            "median_views": self.median_views,
            "view_consistency": self.view_consistency,
            "upload_frequency_per_month": self.upload_frequency_per_month,
            "avg_upload_gap_days": self.avg_upload_gap_days,
            "max_upload_gap_days": self.max_upload_gap_days,
            "interaction_rate": self.interaction_rate,
        }


class VideoAnalysisService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def analyze(
        self,
        videos: list[dict[str, Any]],
        *,
        now: datetime | None = None,
    ) -> VideoAnalysis:
        now = now or datetime.now(UTC)
        # Sorted here rather than trusted from the caller, for the same reason
        # QualityMetricsService sorts: YouTube's uploads-playlist ordering is
        # not a documented guarantee.
        ordered = sorted(videos, key=lambda video: video["published_at"], reverse=True)
        sample = ordered[: self._settings.video_analysis_sample_size]

        if not sample:
            return VideoAnalysis(
                sample_size=0,
                median_views=None,
                view_consistency=None,
                upload_frequency_per_month=None,
                avg_upload_gap_days=None,
                max_upload_gap_days=None,
                interaction_rate=None,
            )

        views = [max(int(video.get("view_count") or 0), 0) for video in sample]

        return VideoAnalysis(
            sample_size=len(sample),
            median_views=round(statistics.median(views)),
            view_consistency=self._view_consistency(views),
            upload_frequency_per_month=self._upload_frequency_per_month(sample, now),
            avg_upload_gap_days=self._avg_upload_gap_days(sample),
            max_upload_gap_days=self._max_upload_gap_days(sample),
            interaction_rate=self._interaction_rate(sample),
        )

    def _view_consistency(self, views: list[int]) -> float | None:
        """0.0-1.0, where 1.0 means every video performs identically.

        Defined as ``1 - coefficient of variation`` (standard deviation over
        mean), clamped to [0, 1]. This is the metric that separates a steady
        20k-views-per-video channel from one whose mean is propped up by a
        single viral hit -- both can show the same ``avg_views``.

        A single video has no spread to measure, so consistency is unknown
        rather than a misleading 1.0.
        """
        if len(views) < 2:
            return None
        mean_views = statistics.fmean(views)
        if mean_views <= 0:
            return 0.0
        coefficient_of_variation = statistics.pstdev(views) / mean_views
        return round(max(0.0, min(1.0, 1.0 - coefficient_of_variation)), 4)

    def _upload_frequency_per_month(
        self, sample: list[dict[str, Any]], now: datetime
    ) -> float | None:
        """Uploads per 30 days, measured over the span the sample covers.

        Measured against the sample's own span (oldest video to now) instead
        of a fixed window, so a channel that posts weekly reads as ~4.3/month
        whether the sample holds 10 videos or 50.
        """
        if not sample:
            return None
        oldest = min(video["published_at"] for video in sample)
        span_days = (now - oldest).days
        if span_days <= 0:
            # Everything published today: report the raw count rather than
            # dividing by zero and claiming an infinite cadence.
            return float(len(sample))
        return float(round(len(sample) / span_days * 30, 2))

    def _upload_gaps_days(self, sample: list[dict[str, Any]]) -> list[float]:
        dates = sorted(video["published_at"] for video in sample)
        return [
            (later - earlier).total_seconds() / 86400
            for earlier, later in zip(dates, dates[1:], strict=False)
        ]

    def _avg_upload_gap_days(self, sample: list[dict[str, Any]]) -> float | None:
        gaps = self._upload_gaps_days(sample)
        if not gaps:
            return None
        return round(statistics.fmean(gaps), 2)

    def _max_upload_gap_days(self, sample: list[dict[str, Any]]) -> int | None:
        """The longest silence between two consecutive uploads in the sample --
        surfaces channels that look active today but abandoned the audience
        for months at a stretch."""
        gaps = self._upload_gaps_days(sample)
        if not gaps:
            return None
        return round(max(gaps))

    def _interaction_rate(self, sample: list[dict[str, Any]]) -> float | None:
        """(likes + comments) / views, as a percentage.

        Deliberately viewer-relative rather than subscriber-relative: unlike
        V1's ``engagement_rate`` (views/subscribers) this cannot be inflated
        by buying subscribers, which makes it the honest engagement input to
        the health score.

        Returns ``None`` when the API exposed neither likes nor comments for
        any sampled video (creators can hide both), so "not measurable" is
        never scored as "zero engagement".
        """
        total_views = 0
        total_interactions = 0
        measurable = False
        for video in sample:
            likes = video.get("like_count")
            comments = video.get("comment_count")
            if likes is None and comments is None:
                continue
            measurable = True
            total_views += max(int(video.get("view_count") or 0), 0)
            total_interactions += int(likes or 0) + int(comments or 0)

        if not measurable or total_views <= 0:
            return None
        return round(total_interactions / total_views * 100, 3)


@dataclass(frozen=True)
class CreatorFreshness:
    """Posting-recency profile (V2 Feature 8)."""

    days_since_upload: int | None
    uploads_last_30_days: int
    uploads_last_90_days: int
    uploads_last_365_days: int
    posting_consistency: float | None
    freshness_score: int

    def as_dict(self) -> dict[str, object]:
        return {
            "uploads_last_30_days": self.uploads_last_30_days,
            "uploads_last_365_days": self.uploads_last_365_days,
            "posting_consistency": self.posting_consistency,
            "freshness_score": self.freshness_score,
        }


class CreatorFreshnessService:
    """Measures how alive a channel is right now (V2 Feature 8).

    ``uploads_last_90_days`` is recomputed here over the same window V1 uses
    so the freshness view is internally consistent, but the value persisted to
    the ``uploads_last_90_days`` column still comes from
    ``QualityMetricsService`` -- V2 never overwrites a V1 column with a
    second opinion.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def compute(
        self,
        videos: list[dict[str, Any]],
        *,
        now: datetime | None = None,
    ) -> CreatorFreshness:
        now = now or datetime.now(UTC)
        settings = self._settings

        if not videos:
            return CreatorFreshness(
                days_since_upload=None,
                uploads_last_30_days=0,
                uploads_last_90_days=0,
                uploads_last_365_days=0,
                posting_consistency=None,
                freshness_score=0,
            )

        ordered = sorted(videos, key=lambda video: video["published_at"], reverse=True)
        days_since_upload = (now - ordered[0]["published_at"]).days

        last_30 = self._count_within(ordered, now, settings.freshness_recent_window_days)
        last_90 = self._count_within(ordered, now, settings.freshness_medium_window_days)
        last_365 = self._count_within(ordered, now, settings.freshness_long_window_days)

        posting_consistency = self._posting_consistency(ordered, now)

        return CreatorFreshness(
            days_since_upload=days_since_upload,
            uploads_last_30_days=last_30,
            uploads_last_90_days=last_90,
            uploads_last_365_days=last_365,
            posting_consistency=posting_consistency,
            freshness_score=self._freshness_score(
                days_since_upload, last_30, last_90, posting_consistency
            ),
        )

    def _count_within(self, ordered: list[dict[str, Any]], now: datetime, days: int) -> int:
        if days <= 0:
            return 0
        cutoff = now - timedelta(days=days)
        return sum(1 for video in ordered if video["published_at"] >= cutoff)

    def _posting_consistency(
        self, ordered: list[dict[str, Any]], now: datetime
    ) -> float | None:
        """0.0-1.0 measure of how evenly uploads are spaced.

        Computed as ``1 - (stdev of gaps / mean gap)``. A creator posting
        every Tuesday scores near 1.0; one who posts eight videos in a week
        and then vanishes for five months scores near 0.0. Distinct from
        *frequency*: a monthly creator can be perfectly consistent.
        """
        dates = sorted(video["published_at"] for video in ordered)
        if len(dates) < 3:
            return None
        gaps = [
            (later - earlier).total_seconds() / 86400
            for earlier, later in zip(dates, dates[1:], strict=False)
        ]
        mean_gap = statistics.fmean(gaps)
        if mean_gap <= 0:
            return None
        return float(round(max(0.0, min(1.0, 1.0 - statistics.pstdev(gaps) / mean_gap)), 4))

    def _freshness_score(
        self,
        days_since_upload: int | None,
        uploads_last_30: int,
        uploads_last_90: int,
        posting_consistency: float | None,
    ) -> int:
        """0-100 blend of recency, recent volume and regularity.

        Recency dominates (50 points) because a channel that stopped posting
        is not a usable partner however tidy its back catalogue is.
        """
        recency = 0.0
        if days_since_upload is not None:
            max_days = self._settings.max_last_upload_days or 90
            recency = max(0.0, min(1.0, 1 - days_since_upload / max_days)) * 50

        # 4+ uploads in 30 days, or 12+ in 90, is treated as a full-marks
        # cadence; beyond that more volume is not more valuable.
        volume_30 = min(uploads_last_30 / 4, 1.0) * 20
        volume_90 = min(uploads_last_90 / 12, 1.0) * 15
        regularity = (posting_consistency if posting_consistency is not None else 0.0) * 15

        return round(max(0.0, min(100.0, recency + volume_30 + volume_90 + regularity)))
