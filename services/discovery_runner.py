from __future__ import annotations

import asyncio
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from database.repositories.search_job_repository import SearchJobRepository
from models.search_job import DiscoverySearchJob, SearchJobStatus
from services.creator_pipeline import CreatorDiscoveryPipeline
from services.creator_pipeline_v2 import (
    V2_DISCOVERY_SOURCE_CHANNEL_SEARCH,
    V2_DISCOVERY_SOURCE_VIDEO_SEARCH,
    CreatorDiscoveryPipelineV2,
)
from services.lead_enrichment import LeadEnrichmentService
from services.quota_tracker import QuotaTracker
from services.video_discovery import VideoFirstDiscoveryService
from services.youtube_discovery import YouTubeDiscoveryService
from utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class DiscoveryRunSummary:
    jobs_claimed: int = 0
    jobs_completed: int = 0
    jobs_paused: int = 0
    jobs_failed: int = 0
    jobs_quota_exhausted: int = 0
    pages_processed: int = 0
    search_requests_used: int = 0
    creators_discovered: int = 0
    creators_saved: int = 0
    stopped_reason: str | None = None

    def as_dict(self) -> dict:
        return {
            "jobs_claimed": self.jobs_claimed,
            "jobs_completed": self.jobs_completed,
            "jobs_paused": self.jobs_paused,
            "jobs_failed": self.jobs_failed,
            "jobs_quota_exhausted": self.jobs_quota_exhausted,
            "pages_processed": self.pages_processed,
            "search_requests_used": self.search_requests_used,
            "creators_discovered": self.creators_discovered,
            "creators_saved": self.creators_saved,
            "stopped_reason": self.stopped_reason,
        }


class DiscoveryRunner:
    """Automated, resumable, quota-aware discovery runner.

    Processes pending/resumable ``DiscoverySearchJob`` rows sequentially:
    for each job it automatically pages through YouTube search results using
    the job's saved ``next_page_token`` (never asking a human to copy a
    token), persists the pagination cursor after every page so a crash mid-
    job resumes exactly where it left off, and reuses the existing creator
    pipeline (``YouTubeDiscoveryService`` filtering, ``LeadEnrichmentService``,
    ``CreatorRepository.upsert``) for every discovered channel so there is a
    single source of truth for persistence and enrichment.
    """

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        youtube_discovery: YouTubeDiscoveryService | None = None,
        job_repository: SearchJobRepository | None = None,
        creator_repository: CreatorRepository | None = None,
        lead_enrichment: LeadEnrichmentService | None = None,
        quota_tracker: QuotaTracker | None = None,
        desired_topic: str | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        # Under V2 the discovery service is the video-first subclass, which is
        # a drop-in replacement: it adds ``search_video_channel_ids`` and
        # inherits every V1 method unchanged, so the pipeline below sees the
        # same interface either way.
        if youtube_discovery is not None:
            self._youtube_discovery = youtube_discovery
        elif settings.v2_video_first_active:
            self._youtube_discovery = VideoFirstDiscoveryService(settings)
        else:
            self._youtube_discovery = YouTubeDiscoveryService(settings)
        self._job_repository = job_repository or SearchJobRepository(session)
        self._creator_repository = creator_repository or CreatorRepository(session)
        self._lead_enrichment = lead_enrichment or LeadEnrichmentService(settings)
        self._quota_tracker = quota_tracker or QuotaTracker(session, settings)

        if settings.discovery_v2_enabled:
            self._pipeline: CreatorDiscoveryPipeline = CreatorDiscoveryPipelineV2(
                settings,
                youtube_discovery=self._youtube_discovery,
                lead_enrichment=self._lead_enrichment,
                creator_repository=self._creator_repository,
                desired_topic=desired_topic,
                discovery_source=(
                    V2_DISCOVERY_SOURCE_VIDEO_SEARCH
                    if settings.v2_video_first_active
                    else V2_DISCOVERY_SOURCE_CHANNEL_SEARCH
                ),
            )
        else:
            self._pipeline = CreatorDiscoveryPipeline(
                settings,
                youtube_discovery=self._youtube_discovery,
                lead_enrichment=self._lead_enrichment,
                creator_repository=self._creator_repository,
            )

    async def run(
        self, max_requests: int | None = None, queries: list[str] | None = None
    ) -> DiscoveryRunSummary:
        """Runs pending/resumable jobs. When ``queries`` is given (targeted
        keyword discovery), only jobs whose ``query`` is in that list are
        claimed -- unrelated pending jobs from the broad discovery workflow
        are never touched by this invocation."""
        default_budget = self._settings.discovery_max_search_requests_per_run
        request_budget = max_requests if max_requests is not None else default_budget
        summary = DiscoveryRunSummary()

        while True:
            if summary.search_requests_used >= request_budget:
                summary.stopped_reason = "run_request_limit_reached"
                break

            if not await self._quota_tracker.has_budget():
                summary.stopped_reason = "daily_quota_budget_reached"
                logger.info(
                    "Daily search request budget reached; stopping run",
                    used=await self._quota_tracker.used_today(),
                    budget=self._settings.discovery_daily_search_request_budget,
                )
                break

            job = await self._job_repository.claim_next(queries=queries)
            if job is None:
                summary.stopped_reason = "no_pending_jobs"
                await self._session.commit()
                break

            summary.jobs_claimed += 1
            logger.info(
                "Starting discovery query",
                query=job.query,
                resuming_from_page=job.current_page,
                max_pages=job.max_pages,
            )

            outcome = await self._run_job(job, summary, request_budget)
            await self._session.commit()

            if outcome != "completed":
                # Any pause (run/daily budget reached) or job-level error stops
                # this invocation entirely rather than immediately reclaiming
                # the same job -- the next run() call resumes it from its
                # saved cursor/attempt count.
                summary.stopped_reason = {
                    "run_limit_reached": "run_request_limit_reached",
                    "daily_quota_reached": "daily_quota_budget_reached",
                    "job_error": "job_error",
                }[outcome]
                break

        logger.info("Discovery run finished", **summary.as_dict())
        return summary

    async def _run_job(
        self,
        job: DiscoverySearchJob,
        summary: DiscoveryRunSummary,
        request_budget: int,
    ) -> str:
        while job.current_page < job.max_pages:
            if summary.search_requests_used >= request_budget:
                await self._job_repository.mark_pending(job)
                summary.jobs_paused += 1
                logger.info("Run request limit reached; pausing job for next run", query=job.query)
                return "run_limit_reached"

            if not await self._quota_tracker.has_budget():
                await self._job_repository.mark_quota_exhausted(job)
                summary.jobs_quota_exhausted += 1
                logger.info("Daily search budget exhausted; pausing job", query=job.query)
                return "daily_quota_reached"

            try:
                channel_ids, next_page_token = await asyncio.to_thread(
                    self._search_page,
                    job.query,
                    job.next_page_token,
                )
            except Exception as exc:  # noqa: BLE001 - any provider error becomes a retry/fail decision
                await self._quota_tracker.record_usage(1)
                summary.search_requests_used += 1
                await self._job_repository.retry_or_fail(job, str(exc))
                if job.status == SearchJobStatus.FAILED:
                    summary.jobs_failed += 1
                    logger.error(
                        "Discovery query failed permanently", query=job.query, error=str(exc)
                    )
                else:
                    summary.jobs_paused += 1
                    logger.warning(
                        "Discovery query page failed; will retry", query=job.query, error=str(exc)
                    )
                return "job_error"

            await self._quota_tracker.record_usage(1)
            summary.search_requests_used += 1
            summary.pages_processed += 1

            logger.info(
                "Processing page",
                query=job.query,
                page=job.current_page + 1,
                max_pages=job.max_pages,
                results_returned=len(channel_ids),
            )

            saved_count = await self._process_channels(job, channel_ids)
            discovered_count = len(channel_ids)
            summary.creators_discovered += discovered_count
            summary.creators_saved += saved_count

            new_page = job.current_page + 1
            await self._job_repository.save_progress(
                job,
                next_page_token=next_page_token,
                current_page=new_page,
                discovered_delta=discovered_count,
                saved_delta=saved_count,
            )
            logger.info(
                "Next page token saved" if next_page_token else "No further pages available",
                query=job.query,
                has_next_page=bool(next_page_token),
            )

            if not next_page_token or new_page >= job.max_pages:
                await self._job_repository.mark_completed(job)
                summary.jobs_completed += 1
                logger.info("Job completed", query=job.query, saved_count=job.saved_count)
                return "completed"

        await self._job_repository.mark_completed(job)
        summary.jobs_completed += 1
        return "completed"

    def _search_page(
        self, query: str, page_token: str | None
    ) -> tuple[list[str], str | None]:
        """One page of search results as ``(channel_ids, next_page_token)``.

        Under V2 this is a ``type=video`` search reduced to the distinct
        channels behind the videos (Feature 1); under V1 it is the original
        ``type=channel`` search. Both cost the same single search request, so
        the quota accounting around this call is unchanged either way.
        """
        if self._settings.v2_video_first_active and isinstance(
            self._youtube_discovery, VideoFirstDiscoveryService
        ):
            return self._youtube_discovery.search_video_channel_ids(query, page_token)
        return self._youtube_discovery.search_channels_page(query, page_token)

    async def _process_channels(self, job: DiscoverySearchJob, channel_ids: list[str]) -> int:
        """Runs every discovered channel through the shared
        ``CreatorDiscoveryPipeline`` (fetch details/videos, compute quality
        metrics, filter, score, enrich, upsert). A single channel's failure
        is logged and skipped -- it never fails the whole page or job."""
        if not channel_ids:
            return 0

        try:
            outcomes = await self._pipeline.process_channel_ids(channel_ids, job.query)
        except Exception:
            logger.exception("Channel processing failed", query=job.query)
            return 0

        saved_count = sum(1 for outcome in outcomes if outcome.saved)
        inserted = sum(1 for outcome in outcomes if outcome.saved and outcome.is_new)
        updated = saved_count - inserted
        emails_found = sum(
            1
            for outcome in outcomes
            if outcome.saved and outcome.creator is not None and outcome.creator.contact_email
        )

        logger.info(
            "Page processing summary",
            query=job.query,
            eligible_creators=saved_count,
            new_creators_inserted=inserted,
            existing_creators_updated=updated,
            emails_found=emails_found,
        )
        return saved_count
