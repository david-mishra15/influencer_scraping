from pydantic import BaseModel


class StatsResponse(BaseModel):
    total_influencers: int
    verified_influencers: int
    queued_pending: int
    queued_processing: int
    queued_completed: int
    queued_failed: int
