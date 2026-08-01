"""Semantic keyword expansion (V2 Feature 2).

Turns one seed keyword into many related YouTube search queries, so a single
"UPSC" request sweeps "UPSC preparation", "UPSC Hindi", "UPSC mentor",
"UPSC prelims" and so on. Combined with video-first discovery this is the
main reason V2 surfaces creators V1 never reached: each extra query returns a
different slice of YouTube's index.

Expansion is entirely data-driven -- templates and per-keyword overrides live
in ``config/discovery/keyword_expansion.json`` (see
``DiscoveryConfigLoader.keyword_expansion``), so the query set can be retuned
without a code change.
"""

from __future__ import annotations

from typing import Any

from config.settings import Settings
from services.discovery_config import DiscoveryConfigLoader
from utils.logging import get_logger

logger = get_logger(__name__)


class KeywordExpansionService:
    """Expands a seed keyword into an ordered, de-duplicated query list.

    The seed itself is always the first query, so expansion can only ever add
    reach -- never replace or lose the operator's original intent. The result
    is capped at ``KEYWORD_EXPANSION_MAX_QUERIES`` because every query costs
    real YouTube search quota.
    """

    def __init__(
        self,
        settings: Settings,
        config_loader: DiscoveryConfigLoader | None = None,
    ) -> None:
        self._settings = settings
        self._config_loader = config_loader or DiscoveryConfigLoader(settings)

    def expand(self, keyword: str, *, max_queries: int | None = None) -> list[str]:
        seed = keyword.strip()
        if not seed:
            return []

        limit = (
            max_queries
            if max_queries is not None
            else self._settings.keyword_expansion_max_queries
        )
        if limit <= 0:
            return [seed]

        # Expansion disabled (or V2 off entirely) must behave exactly like V1:
        # a single query for the seed keyword.
        if not self._settings.v2_keyword_expansion_active:
            return [seed]

        config = self._config_loader.keyword_expansion()
        queries = [seed, *self._overrides(config, seed), *self._from_templates(config, seed)]

        expanded = self._dedupe(queries)[:limit]
        logger.info(
            "Keyword expanded",
            keyword=seed,
            expanded_count=len(expanded),
            queries=expanded,
        )
        return expanded

    def expand_many(self, keywords: list[str], *, max_queries: int | None = None) -> list[str]:
        """Expands several seeds and flattens the result, preserving order and
        de-duplicating across seeds (two seeds often expand onto shared
        queries -- paying search quota for the same query twice is waste)."""
        collected: list[str] = []
        for keyword in keywords:
            collected.extend(self.expand(keyword, max_queries=max_queries))
        return self._dedupe(collected)

    def _overrides(self, config: dict[str, Any], seed: str) -> list[str]:
        overrides = config.get("overrides", {})
        if not isinstance(overrides, dict):
            return []
        # Matched case-insensitively so "UPSC", "upsc" and " Upsc " all hit
        # the same curated override list.
        for key, values in overrides.items():
            if not isinstance(key, str) or key.strip().casefold() != seed.casefold():
                continue
            if isinstance(values, list):
                return [
                    value.strip()
                    for value in values
                    if isinstance(value, str) and value.strip()
                ]
        return []

    def _from_templates(self, config: dict[str, Any], seed: str) -> list[str]:
        templates = config.get("templates", [])
        if not isinstance(templates, list):
            return []
        rendered: list[str] = []
        for template in templates:
            if not isinstance(template, str) or "{keyword}" not in template:
                continue
            query = template.replace("{keyword}", seed).strip()
            if query:
                rendered.append(query)
        return rendered

    def _dedupe(self, queries: list[str]) -> list[str]:
        """Case-insensitive de-duplication that keeps the first-seen casing --
        a curated override like "UPSC prelims" should win over the
        template-generated "upsc prelims"."""
        seen: set[str] = set()
        deduped: list[str] = []
        for query in queries:
            normalized = " ".join(query.split()).casefold()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            deduped.append(" ".join(query.split()))
        return deduped
