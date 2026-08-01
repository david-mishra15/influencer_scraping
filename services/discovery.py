from abc import ABC, abstractmethod
from dataclasses import dataclass
from itertools import product

from config.settings import Settings
from services.discovery_config import DiscoveryConfigLoader
from services.youtube_discovery import YouTubeDiscoveryService
from utils.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class GeneratedQuery:
    """A single generated discovery query, tagged with the category/location
    dimensions that produced it so it can be persisted as a resumable job."""

    query: str
    category: str
    city: str | None = None
    state: str | None = None


class SearchProvider(ABC):
    """Search provider contract for resolving discovery keywords to channel IDs."""

    @abstractmethod
    def search(self, query: str, limit: int) -> list[str]:
        raise NotImplementedError


class YouTubeSearchProvider(SearchProvider):
    def __init__(self, settings: Settings) -> None:
        self._service = YouTubeDiscoveryService(settings)

    def search(self, query: str, limit: int) -> list[str]:
        logger.info("Running YouTube discovery query", query=query, limit=limit)
        return self._service.search_channels(query)[:limit]


class DiscoveryQueryGenerator:
    def __init__(self, loader: DiscoveryConfigLoader) -> None:
        self._loader = loader

    def generate(self) -> list[str]:
        """Plain query strings. Kept for backward compatibility with the
        existing dry-run/execute ``/search`` endpoint."""
        return [item.query for item in self.generate_jobs()]

    def generate_jobs(self) -> list[GeneratedQuery]:
        """Structured queries (category + city/state), deduplicated by query
        text while preserving first-seen order -- used by the automated,
        persistent discovery job runner so each job keeps its category/city/
        state dimensions instead of just a flat search string."""
        city_queries = [
            GeneratedQuery(query=f"{category} {city}", category=category, city=city)
            for category, city in product(self._loader.categories(), self._loader.cities())
        ]
        state_queries = [
            GeneratedQuery(query=f"{category} {state}", category=category, state=state)
            for category, state in product(self._loader.categories(), self._loader.states())
        ]

        seen: set[str] = set()
        deduped: list[GeneratedQuery] = []
        for item in (*city_queries, *state_queries):
            if item.query in seen:
                continue
            seen.add(item.query)
            deduped.append(item)
        return deduped


class DiscoveryService:
    def __init__(self, generator: DiscoveryQueryGenerator, provider: SearchProvider) -> None:
        self._generator = generator
        self._provider = provider

    def generate_queries(self, limit: int | None = None) -> list[str]:
        queries = self._generator.generate()
        return queries[:limit] if limit is not None else queries

    def discover_channel_ids(self, query_limit: int, results_per_query: int) -> dict[str, list[str]]:
        discovered: dict[str, list[str]] = {}
        for query in self.generate_queries(query_limit):
            channel_ids = self._provider.search(query, results_per_query)
            discovered[query] = channel_ids
            logger.info("Discovery query completed", query=query, channels_found=len(channel_ids))
        return discovered
