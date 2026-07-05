from abc import ABC, abstractmethod
from itertools import product
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

from config.settings import Settings
from scraper.url_utils import normalize_instagram_profile_url
from services.discovery_config import DiscoveryConfigLoader
from utils.logging import get_logger

logger = get_logger(__name__)


class SearchProvider(ABC):
    """Search provider contract so Google can be replaced without changing services."""

    @abstractmethod
    def search(self, query: str, limit: int) -> list[str]:
        raise NotImplementedError


class GoogleSearchProvider(SearchProvider):
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def search(self, query: str, limit: int) -> list[str]:
        logger.info("Running Google discovery query", query=query, limit=limit)
        response = requests.get(
            self._settings.google_search_url,
            params={"q": query, "num": min(limit, self._settings.google_search_max_results), "hl": "en"},
            timeout=self._settings.google_search_timeout_seconds,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (compatible; InfluencerDiscoveryPlatform/0.1; "
                    "+https://example.local)"
                )
            },
        )
        response.raise_for_status()
        return self._extract_result_urls(response.text)

    def _extract_result_urls(self, html: str) -> list[str]:
        soup = BeautifulSoup(html, "html.parser")
        urls: list[str] = []
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"])
            if href.startswith("/url?"):
                query_params = parse_qs(urlparse(href).query)
                href = query_params.get("q", [""])[0]
            normalized = normalize_instagram_profile_url(href)
            if normalized and normalized not in urls:
                urls.append(normalized)
        return urls


class DiscoveryQueryGenerator:
    def __init__(self, loader: DiscoveryConfigLoader) -> None:
        self._loader = loader

    def generate(self) -> list[str]:
        category_queries = [
            f'site:instagram.com "{category}" {city}'
            for category, city in product(self._loader.categories(), self._loader.cities())
        ]
        state_queries = [
            f'site:instagram.com "{category}" {state}'
            for category, state in product(self._loader.categories(), self._loader.states())
        ]
        return list(dict.fromkeys([*category_queries, *state_queries]))


class DiscoveryService:
    def __init__(self, generator: DiscoveryQueryGenerator, provider: SearchProvider) -> None:
        self._generator = generator
        self._provider = provider

    def generate_queries(self, limit: int | None = None) -> list[str]:
        queries = self._generator.generate()
        return queries[:limit] if limit is not None else queries

    def discover_urls(self, query_limit: int, results_per_query: int) -> dict[str, list[str]]:
        discovered: dict[str, list[str]] = {}
        for query in self.generate_queries(query_limit):
            urls = self._provider.search(query, results_per_query)
            discovered[query] = urls
            logger.info("Discovery query completed", query=query, urls_found=len(urls))
        return discovered
