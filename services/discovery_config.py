import json
from pathlib import Path

from config.settings import Settings


class DiscoveryConfigLoader:
    """Loads configurable discovery dimensions from JSON files."""

    def __init__(self, settings: Settings) -> None:
        self._config_dir = settings.discovery_config_dir

    def categories(self) -> list[str]:
        return self._load_list("categories.json")

    def cities(self) -> list[str]:
        return self._load_list("cities.json")

    def states(self) -> list[str]:
        return self._load_list("states.json")

    def _load_list(self, file_name: str) -> list[str]:
        path = Path(self._config_dir) / file_name
        values = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
            raise ValueError(f"{path} must contain a JSON array of strings")
        return [item.strip() for item in values if item.strip()]
