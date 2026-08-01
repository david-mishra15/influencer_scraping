from pydantic import BaseModel


class StatsResponse(BaseModel):
    total_creators: int
    queued_pending: int
    queued_processing: int
    queued_completed: int
    queued_failed: int

    creators_with_email: int

    search_jobs_total: int
    search_jobs_pending: int
    search_jobs_processing: int
    search_jobs_completed: int
    search_jobs_failed: int
    search_jobs_quota_exhausted: int
