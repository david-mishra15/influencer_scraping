from datetime import datetime

from pydantic import BaseModel, Field


class DiscoverySearchResponse(BaseModel):
    generated_queries: list[str]
    discovered_channel_ids: list[str]
    enqueued_count: int


class QueueItemRead(BaseModel):
    id: int
    channel_id: str
    keyword: str | None
    status: str
    attempts: int
    max_attempts: int


class SearchJobRead(BaseModel):
    id: int
    query: str
    category: str | None
    city: str | None
    state: str | None
    status: str
    next_page_token: str | None
    current_page: int
    max_pages: int
    attempts: int
    max_attempts: int
    discovered_count: int
    saved_count: int
    last_run_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class GenerateJobsResponse(BaseModel):
    total_queries: int
    newly_created: int
    skipped_existing: int


class RunDiscoveryResponse(BaseModel):
    jobs_claimed: int
    jobs_completed: int
    jobs_paused: int
    jobs_failed: int
    jobs_quota_exhausted: int
    pages_processed: int
    search_requests_used: int
    creators_discovered: int
    creators_saved: int
    stopped_reason: str | None = Field(
        default=None,
        description="Why the run stopped: no_pending_jobs, run_request_limit_reached, "
        "or daily_quota_budget_reached.",
    )
