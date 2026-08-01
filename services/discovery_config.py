import json
from pathlib import Path
from typing import Any

from config.settings import Settings


class DiscoveryConfigLoader:
    """Loads configurable discovery dimensions from JSON files."""

    def __init__(self, settings: Settings) -> None:
        self._config_dir = settings.discovery_config_dir
        self._settings = settings

    def categories(self) -> list[str]:
        return self._load_list("categories.json")

    def cities(self) -> list[str]:
        return self._load_list("cities.json")

    def states(self) -> list[str]:
        return self._load_list("states.json")

    # --- V2 discovery configuration -----------------------------------------
    # Both files are optional: a missing or unreadable file yields an empty
    # mapping so the V2 services degrade to a documented no-op (no expansion /
    # no topics) instead of taking down a discovery run over configuration.

    def keyword_expansion(self) -> dict[str, Any]:
        """Templates + per-keyword overrides for semantic keyword expansion."""
        return self._load_mapping(self._settings.keyword_expansion_config_file)

    def topic_taxonomy(self) -> dict[str, Any]:
        """The ``{topic_id: {label, weight, terms, strong_terms}}`` taxonomy."""
        payload = self._load_mapping(self._settings.topic_taxonomy_file)
        topics = payload.get("topics", {})
        return topics if isinstance(topics, dict) else {}

    def _load_mapping(self, file_name: str) -> dict[str, Any]:
        path = Path(self._config_dir) / file_name
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _load_list(self, file_name: str) -> list[str]:
        path = Path(self._config_dir) / file_name
        values = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
            raise ValueError(f"{path} must contain a JSON array of strings")
        return [item.strip() for item in values if item.strip()]
