from pydantic import BaseModel, Field


class DiscoverySearchResponse(BaseModel):
    generated_queries: list[str]
    discovered_urls: list[str]
    enqueued_count: int


class QueueItemRead(BaseModel):
    id: int
    profile_url: str
    source_query: str | None
    status: str
    attempts: int
    max_attempts: int
