from dataclasses import dataclass, field
from unittest.mock import AsyncMock

from config.settings import Settings
from models.creator import EmailSource
from models.search_job import DiscoverySearchJob, SearchJobStatus
from services.discovery_runner import DiscoveryRunner


class FakeYouTubeDiscoveryService:
    """Simulates paginated YouTube search results without any network calls."""

    def __init__(self, pages: dict[str | None, tuple[list[str], str | None]]) -> None:
        # Maps incoming page_token -> (channel_ids, next_page_token)
        self.pages = pages
        self.search_calls: list[tuple[str, str | None]] = []
        self.raise_on_page: set[str | None] = set()

    def search_channels_page(self, keyword, page_token=None, max_results=None):
        self.search_calls.append((keyword, page_token))
        if page_token in self.raise_on_page:
            raise TimeoutError("simulated YouTube timeout")
        return self.pages[page_token]

    def fetch_channel_details(self, channel_ids):
        return [{"id": channel_id, "snippet": {}, "statistics": {}} for channel_id in channel_ids]

    def fetch_latest_videos(self, uploads_playlist_id, max_results):
        return []

    def _format_channel(self, channel, keyword):
        channel_id = channel["id"]
        return {
            "channel_id": channel_id,
            "channel_url": f"https://www.youtube.com/channel/{channel_id}",
            "title": f"Channel {channel_id}",
            "description": "",
            "subscriber_count": 10_000,
            "video_count": 10,
            "view_count": 1000,
            "thumbnail": None,
            "published_at": None,
            "discovered_keyword": keyword,
            "uploads_playlist_id": None,
        }


class RejectingYouTubeDiscoveryService(FakeYouTubeDiscoveryService):
    """A channel that always fails to format, to exercise the filter path."""

    def _format_channel(self, channel, keyword):
        return None


@dataclass
class EnrichmentResult:
    contact_email: str | None = None
    primary_email: str | None = None
    website_url: str | None = None

    def __post_init__(self) -> None:
        if self.primary_email is None:
            self.primary_email = self.contact_email

    def as_dict(self) -> dict:
        return {
            "primary_email": self.primary_email,
            "all_emails": self.contact_email,
            "contact_email": self.contact_email,
            "website_url": self.website_url,
            "instagram_url": None,
            "facebook_url": None,
            "linkedin_url": None,
            "twitter_url": None,
            "telegram_url": None,
            "discord_url": None,
        }


class FakeLeadEnrichmentService:
    def __init__(self, contact_email: str | None = None, raise_error: bool = False) -> None:
        self._contact_email = contact_email
        self._raise_error = raise_error
        self.calls = 0

    async def enrich(self, description):
        self.calls += 1
        if self._raise_error:
            raise ValueError("enrichment blew up")
        return EnrichmentResult(contact_email=self._contact_email)


class FakeCreatorRepository:
    def __init__(self) -> None:
        self.store: dict[str, object] = {}
        self.email_discovered_calls: list[tuple[object, object]] = []

    async def get_by_channel_id(self, channel_id):
        return self.store.get(channel_id)

    async def upsert(self, payload):
        self.store[payload.channel_id] = payload
        return payload

    async def mark_email_discovered(self, creator, source):
        self.email_discovered_calls.append((creator, source))


@dataclass
class FakeSearchJobRepository:
    jobs: list[DiscoverySearchJob] = field(default_factory=list)
    saved_progress_calls: list[dict] = field(default_factory=list)

    async def claim_next(self, queries: list[str] | None = None):
        for job in self.jobs:
            if queries is not None and job.query not in queries:
                continue
            if job.status in (SearchJobStatus.PENDING, SearchJobStatus.QUOTA_EXHAUSTED):
                job.status = SearchJobStatus.PROCESSING
                job.attempts += 1
                return job
        return None

    async def save_progress(self, job, *, next_page_token, current_page, discovered_delta=0, saved_delta=0):
        job.next_page_token = next_page_token
        job.current_page = current_page
        job.discovered_count += discovered_delta
        job.saved_count += saved_delta
        self.saved_progress_calls.append(
            {"query": job.query, "page": current_page, "next_page_token": next_page_token}
        )

    async def mark_completed(self, job):
        job.status = SearchJobStatus.COMPLETED

    async def mark_pending(self, job):
        job.status = SearchJobStatus.PENDING

    async def mark_quota_exhausted(self, job):
        job.status = SearchJobStatus.QUOTA_EXHAUSTED

    async def mark_failed(self, job, error):
        job.status = SearchJobStatus.FAILED
        job.error_message = error

    async def retry_or_fail(self, job, error):
        job.error_message = error
        if job.attempts >= job.max_attempts:
            job.status = SearchJobStatus.FAILED
        else:
            job.status = SearchJobStatus.PENDING


class FakeQuotaTracker:
    def __init__(self, budget: int = 1000) -> None:
        self.used = 0
        self.budget = budget

    async def has_budget(self) -> bool:
        return self.used < self.budget

    async def used_today(self) -> int:
        return self.used

    async def record_usage(self, count: int = 1) -> int:
        self.used += count
        return self.used


def _job(query="tech creator delhi", current_page=0, max_pages=3, next_page_token=None) -> DiscoverySearchJob:
    return DiscoverySearchJob(
        query=query,
        category="tech creator",
        city="delhi",
        status=SearchJobStatus.PENDING,
        current_page=current_page,
        max_pages=max_pages,
        next_page_token=next_page_token,
        attempts=0,
        max_attempts=3,
        discovered_count=0,
        saved_count=0,
    )


def _build_runner(youtube_service, jobs, quota=None, creator_repository=None, lead_enrichment=None):
    # These tests exercise pagination/job-lifecycle mechanics, not quality
    # scoring -- disable every new quality filter/threshold so synthetic
    # fixture data (no real video stats) is never rejected for reasons
    # unrelated to what each test is actually checking.
    settings = Settings(
        min_average_views=0,
        min_engagement_rate=0.0,
        max_last_upload_days=0,
        min_uploads_last_90_days=0,
        min_total_video_count=0,
        lead_score_threshold=0,
    )
    session = AsyncMock()
    job_repository = FakeSearchJobRepository(jobs=jobs)
    runner = DiscoveryRunner(
        session=session,
        settings=settings,
        youtube_discovery=youtube_service,
        job_repository=job_repository,
        creator_repository=creator_repository or FakeCreatorRepository(),
        lead_enrichment=lead_enrichment or FakeLeadEnrichmentService(),
        quota_tracker=quota or FakeQuotaTracker(),
    )
    return runner, job_repository


async def test_runner_paginates_automatically_without_manual_token() -> None:
    youtube = FakeYouTubeDiscoveryService(
        {
            None: (["UC1", "UC2"], "TOKEN_PAGE_2"),
            "TOKEN_PAGE_2": (["UC3"], None),
        }
    )
    job = _job(max_pages=5)
    runner, job_repository = _build_runner(youtube, [job])

    summary = await runner.run(max_requests=10)

    # Two automatic pages, no manual token copying required by the caller.
    assert youtube.search_calls == [("tech creator delhi", None), ("tech creator delhi", "TOKEN_PAGE_2")]
    assert summary.pages_processed == 2
    assert job.status == SearchJobStatus.COMPLETED
    assert job.current_page == 2
    assert summary.creators_saved == 3


async def test_runner_stops_when_youtube_returns_no_next_page_token() -> None:
    youtube = FakeYouTubeDiscoveryService({None: (["UC1"], None)})
    job = _job(max_pages=10)
    runner, _ = _build_runner(youtube, [job])

    await runner.run(max_requests=10)

    assert job.status == SearchJobStatus.COMPLETED
    assert job.current_page == 1


async def test_runner_stops_at_configured_max_pages() -> None:
    youtube = FakeYouTubeDiscoveryService(
        {
            None: (["UC1"], "P2"),
            "P2": (["UC2"], "P3"),
        }
    )
    job = _job(max_pages=2)
    runner, _ = _build_runner(youtube, [job])

    await runner.run(max_requests=10)

    assert job.status == SearchJobStatus.COMPLETED
    assert job.current_page == 2
    # A third page was available but must never be requested past max_pages.
    assert ("tech creator delhi", "P3") not in youtube.search_calls


async def test_runner_resumes_from_saved_cursor_instead_of_restarting() -> None:
    """Simulates a crash after page 2: the job already has next_page_token
    saved, and current_page=2. The runner must continue from there, not
    restart the query from page 1."""
    youtube = FakeYouTubeDiscoveryService({"SAVED_TOKEN": (["UC9"], None)})
    job = _job(current_page=2, max_pages=5, next_page_token="SAVED_TOKEN")
    job.status = SearchJobStatus.PENDING
    runner, _ = _build_runner(youtube, [job])

    await runner.run(max_requests=10)

    assert youtube.search_calls == [("tech creator delhi", "SAVED_TOKEN")]
    assert job.current_page == 3
    assert job.status == SearchJobStatus.COMPLETED


async def test_runner_pauses_job_when_run_request_limit_reached() -> None:
    youtube = FakeYouTubeDiscoveryService(
        {
            None: (["UC1"], "P2"),
            "P2": (["UC2"], "P3"),
        }
    )
    job = _job(max_pages=10)
    runner, _ = _build_runner(youtube, [job])

    summary = await runner.run(max_requests=1)

    assert summary.stopped_reason == "run_request_limit_reached"
    assert job.status == SearchJobStatus.PENDING
    assert job.current_page == 1
    assert job.next_page_token == "P2"


async def test_runner_pauses_job_when_daily_quota_budget_reached() -> None:
    youtube = FakeYouTubeDiscoveryService(
        {
            None: (["UC1"], "P2"),
            "P2": (["UC2"], None),
        }
    )
    job = _job(max_pages=10)
    quota = FakeQuotaTracker(budget=1)
    runner, _ = _build_runner(youtube, [job], quota=quota)

    summary = await runner.run(max_requests=10)

    assert summary.stopped_reason == "daily_quota_budget_reached"
    assert job.status == SearchJobStatus.QUOTA_EXHAUSTED
    assert job.current_page == 1


async def test_runner_retries_job_after_transient_error_without_failing_whole_run() -> None:
    youtube = FakeYouTubeDiscoveryService({None: (["UC1"], None)})
    youtube.raise_on_page.add(None)
    job = _job(max_pages=3)
    runner, _ = _build_runner(youtube, [job])

    summary = await runner.run(max_requests=10)

    assert job.status == SearchJobStatus.PENDING
    assert job.error_message == "simulated YouTube timeout"
    assert summary.jobs_failed == 0


async def test_runner_fails_job_permanently_once_attempts_exhausted() -> None:
    youtube = FakeYouTubeDiscoveryService({None: (["UC1"], None)})
    youtube.raise_on_page.add(None)
    job = _job(max_pages=3)
    job.attempts = 3
    job.max_attempts = 3
    runner, _ = _build_runner(youtube, [job])

    summary = await runner.run(max_requests=10)

    assert job.status == SearchJobStatus.FAILED
    assert summary.jobs_failed == 1


async def test_existing_creator_is_updated_not_duplicated() -> None:
    youtube = FakeYouTubeDiscoveryService({None: (["UC1"], None)})
    job = _job(max_pages=3)
    creator_repository = FakeCreatorRepository()
    creator_repository.store["UC1"] = object()  # pre-existing creator
    runner, _ = _build_runner(youtube, [job], creator_repository=creator_repository)

    await runner.run(max_requests=10)

    assert len(creator_repository.store) == 1  # updated in place, not duplicated


async def test_enrichment_failure_does_not_break_the_whole_page() -> None:
    youtube = FakeYouTubeDiscoveryService({None: (["UC1", "UC2"], None)})
    job = _job(max_pages=3)
    creator_repository = FakeCreatorRepository()
    lead_enrichment = FakeLeadEnrichmentService(raise_error=True)
    runner, _ = _build_runner(
        youtube, [job], creator_repository=creator_repository, lead_enrichment=lead_enrichment
    )

    summary = await runner.run(max_requests=10)

    # Both channels failed enrichment and were skipped, but the job still
    # completes cleanly instead of raising/failing outright.
    assert job.status == SearchJobStatus.COMPLETED
    assert creator_repository.store == {}
    assert summary.creators_saved == 0


async def test_channels_filtered_out_by_subscriber_rules_are_not_saved() -> None:
    youtube = RejectingYouTubeDiscoveryService({None: (["UC1"], None)})
    job = _job(max_pages=3)
    creator_repository = FakeCreatorRepository()
    runner, _ = _build_runner(youtube, [job], creator_repository=creator_repository)

    summary = await runner.run(max_requests=10)

    assert creator_repository.store == {}
    assert summary.creators_discovered == 1
    assert summary.creators_saved == 0
    assert job.status == SearchJobStatus.COMPLETED


async def test_run_stops_cleanly_when_there_are_no_pending_jobs() -> None:
    youtube = FakeYouTubeDiscoveryService({})
    runner, _ = _build_runner(youtube, [])

    summary = await runner.run(max_requests=10)

    assert summary.stopped_reason == "no_pending_jobs"
    assert summary.jobs_claimed == 0


async def test_targeted_run_does_not_touch_unrelated_pending_jobs() -> None:
    """A --keyword run must only claim jobs whose query is in the given
    list -- pending jobs from the broad category x city/state workflow must
    be left completely untouched (still PENDING, not even attempted)."""
    youtube = FakeYouTubeDiscoveryService({None: (["UC1"], None)})
    keyword_job = _job(query="ssc exam", max_pages=3)
    unrelated_job = _job(query="tech creator delhi", max_pages=3)
    runner, job_repository = _build_runner(youtube, [unrelated_job, keyword_job])

    summary = await runner.run(max_requests=10, queries=["ssc exam"])

    assert keyword_job.status == SearchJobStatus.COMPLETED
    assert unrelated_job.status == SearchJobStatus.PENDING
    assert unrelated_job.attempts == 0
    assert summary.jobs_claimed == 1
    assert youtube.search_calls == [("ssc exam", None)]


async def test_mark_email_discovered_called_when_contact_email_found() -> None:
    youtube = FakeYouTubeDiscoveryService({None: (["UC1"], None)})
    job = _job(max_pages=3)
    creator_repository = FakeCreatorRepository()
    lead_enrichment = FakeLeadEnrichmentService(contact_email="hello@example.com")
    runner, _ = _build_runner(
        youtube, [job], creator_repository=creator_repository, lead_enrichment=lead_enrichment
    )

    await runner.run(max_requests=10)

    assert len(creator_repository.email_discovered_calls) == 1
    saved_creator, source = creator_repository.email_discovered_calls[0]
    assert saved_creator.channel_id == "UC1"
    assert source == EmailSource.DESCRIPTION


async def test_mark_email_discovered_not_called_when_no_email_found() -> None:
    youtube = FakeYouTubeDiscoveryService({None: (["UC1"], None)})
    job = _job(max_pages=3)
    creator_repository = FakeCreatorRepository()
    runner, _ = _build_runner(youtube, [job], creator_repository=creator_repository)

    await runner.run(max_requests=10)

    assert creator_repository.email_discovered_calls == []
