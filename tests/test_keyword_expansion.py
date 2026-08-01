"""Tests for semantic keyword expansion (V2 Feature 2)."""

from config.settings import Settings
from services.keyword_expansion import KeywordExpansionService


class FakeConfigLoader:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def keyword_expansion(self) -> dict:
        return self._payload


def _settings(**overrides) -> Settings:
    base = {"discovery_v2_enabled": True, "keyword_expansion_enabled": True}
    return Settings(**{**base, **overrides})


def _loader() -> FakeConfigLoader:
    return FakeConfigLoader(
        {
            "templates": ["{keyword} preparation", "{keyword} classes", "{keyword} Hindi"],
            "overrides": {"upsc": ["UPSC topper", "UPSC prelims"]},
        }
    )


def test_expansion_puts_the_seed_keyword_first() -> None:
    service = KeywordExpansionService(_settings(), _loader())

    queries = service.expand("UPSC")

    # The operator's own keyword must never be lost or reordered behind
    # generated variants.
    assert queries[0] == "UPSC"


def test_expansion_applies_overrides_and_templates() -> None:
    service = KeywordExpansionService(_settings(), _loader())

    queries = service.expand("UPSC")

    assert "UPSC topper" in queries
    assert "UPSC prelims" in queries
    assert "UPSC preparation" in queries
    assert "UPSC Hindi" in queries


def test_overrides_are_matched_case_insensitively() -> None:
    service = KeywordExpansionService(_settings(), _loader())

    assert "UPSC topper" in service.expand("upsc")
    assert "UPSC topper" in service.expand("  UpSc  ")


def test_expansion_is_capped_by_max_queries_setting() -> None:
    service = KeywordExpansionService(_settings(keyword_expansion_max_queries=3), _loader())

    assert len(service.expand("UPSC")) == 3


def test_expansion_deduplicates_case_insensitively_keeping_first_casing() -> None:
    loader = FakeConfigLoader(
        {
            # The template renders "UPSC preparation" too -- the curated
            # override's casing must win and the duplicate must not appear.
            "templates": ["{keyword} preparation"],
            "overrides": {"upsc": ["UPSC Preparation"]},
        }
    )
    service = KeywordExpansionService(_settings(), loader)

    queries = service.expand("UPSC")

    assert queries.count("UPSC Preparation") == 1
    assert "UPSC preparation" not in queries


def test_blank_keyword_expands_to_nothing() -> None:
    service = KeywordExpansionService(_settings(), _loader())

    assert service.expand("   ") == []


def test_expansion_disabled_returns_only_the_seed() -> None:
    service = KeywordExpansionService(
        _settings(keyword_expansion_enabled=False), _loader()
    )

    assert service.expand("UPSC") == ["UPSC"]


def test_v2_master_switch_off_disables_expansion_even_when_sub_switch_on() -> None:
    """The master switch must dominate: V1 behaviour has to be reachable by
    flipping exactly one setting."""
    service = KeywordExpansionService(
        _settings(discovery_v2_enabled=False, keyword_expansion_enabled=True), _loader()
    )

    assert service.expand("UPSC") == ["UPSC"]


def test_missing_config_file_degrades_to_the_seed_only() -> None:
    service = KeywordExpansionService(_settings(), FakeConfigLoader({}))

    assert service.expand("UPSC") == ["UPSC"]


def test_expand_many_deduplicates_shared_queries_across_seeds() -> None:
    loader = FakeConfigLoader({"templates": ["{keyword} classes"], "overrides": {}})
    service = KeywordExpansionService(_settings(), loader)

    queries = service.expand_many(["UPSC", "UPSC", "SSC"])

    assert queries == ["UPSC", "UPSC classes", "SSC", "SSC classes"]
