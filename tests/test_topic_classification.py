"""Tests for topic classification, multi-topic detection and topic matching
(V2 Features 6, 7 and 11)."""

from datetime import UTC, datetime, timedelta

from config.settings import Settings
from services.topic_classification import TopicClassificationService

NOW = datetime(2026, 7, 30, tzinfo=UTC)


class FakeConfigLoader:
    def __init__(self, taxonomy: dict) -> None:
        self._taxonomy = taxonomy

    def topic_taxonomy(self) -> dict:
        return self._taxonomy


TAXONOMY = {
    "upsc": {
        "label": "UPSC",
        "weight": 1.0,
        "strong_terms": ["upsc", "ias", "prelims", "mains"],
        "terms": ["optional subject", "answer writing", "polity"],
    },
    "career_guidance": {
        "label": "Career Guidance",
        "weight": 1.0,
        "strong_terms": ["career guidance"],
        "terms": ["career", "resume", "interview tips"],
    },
    "motivation": {
        "label": "Motivation",
        "weight": 1.0,
        "strong_terms": ["motivational video"],
        "terms": ["motivation", "mindset", "discipline"],
    },
    "mba": {
        "label": "MBA",
        "weight": 1.0,
        "strong_terms": ["mba", "online mba"],
        "terms": ["b school", "placement"],
    },
}


def _settings(**overrides) -> Settings:
    base = {"discovery_v2_enabled": True, "topic_classification_enabled": True}
    return Settings(**{**base, **overrides})


def _service(settings: Settings | None = None, taxonomy: dict | None = None):
    settings = settings or _settings()
    # `is None`, not `or` -- an intentionally empty taxonomy must not fall
    # back to the default fixture.
    resolved = TAXONOMY if taxonomy is None else taxonomy
    return TopicClassificationService(settings, FakeConfigLoader(resolved))


def _video(title: str, description: str = "", days_ago: int = 1) -> dict:
    return {
        "video_id": f"v-{days_ago}-{title[:8]}",
        "view_count": 1000,
        "published_at": NOW - timedelta(days=days_ago),
        "title": title,
        "description": description,
    }


def test_classifies_from_video_titles() -> None:
    videos = [
        _video("UPSC prelims strategy 2026"),
        _video("IAS mains answer writing"),
        _video("UPSC optional subject guide"),
    ]

    result = _service().classify(videos)

    assert result.primary_topic == "UPSC"
    assert result.topic_confidence is not None
    assert result.topic_confidence > 0.5


def test_classification_ignores_the_discovery_keyword() -> None:
    """Feature 6's core requirement: a channel that ranks for UPSC but only
    publishes motivational content must be classified as Motivation."""
    videos = [
        _video("Daily motivation for students"),
        _video("Build discipline and the right mindset"),
        _video("Motivational video that will change your life"),
    ]

    result = _service().classify(videos)

    assert result.primary_topic == "Motivation"


def test_detects_secondary_topic() -> None:
    videos = [
        _video("UPSC prelims strategy"),
        _video("IAS mains preparation"),
        _video("Career guidance after graduation"),
        _video("Career options and resume tips"),
    ]

    result = _service().classify(videos)

    assert result.primary_topic == "UPSC"
    assert result.secondary_topic == "Career Guidance"


def test_multi_topic_detection_stores_every_covered_domain() -> None:
    """Feature 7: the spec's example creator covering UPSC, career guidance
    and motivation must have all three recorded."""
    videos = [
        _video("UPSC prelims and mains strategy"),
        _video("IAS interview guidance"),
        _video("Career guidance for aspirants"),
        _video("Career and resume tips"),
        _video("Motivation and discipline for toppers"),
        _video("Motivational video for UPSC aspirants"),
    ]

    result = _service().classify(videos)

    assert "UPSC" in result.all_topics
    assert "Career Guidance" in result.all_topics
    assert "Motivation" in result.all_topics


def test_all_topics_is_capped_and_ordered_by_confidence() -> None:
    videos = [
        _video("UPSC prelims mains ias"),
        _video("Career guidance resume"),
        _video("Motivation mindset"),
    ]

    result = _service(_settings(topic_max_topics=2)).classify(videos)

    assert len(result.all_topics) == 2
    assert result.all_topics[0] == "UPSC"


def test_low_confidence_topics_are_excluded() -> None:
    videos = [_video(f"UPSC prelims mains {i}") for i in range(10)]
    videos.append(_video("A passing mention of resume"))

    result = _service(_settings(topic_min_confidence=0.3)).classify(videos)

    assert result.all_topics == ["UPSC"]


def test_whole_word_matching_avoids_false_positives() -> None:
    """'ias' must not match inside 'bias'."""
    videos = [_video("How to remove bias from your thinking")]

    result = _service().classify(videos)

    assert result.primary_topic != "UPSC"


def test_channel_metadata_corroborates_but_video_text_dominates() -> None:
    videos = [_video("Motivation and mindset"), _video("Discipline and motivation")]

    result = _service().classify(
        videos, channel_title="UPSC Academy", channel_description="We teach UPSC"
    )

    # Channel text is weighted at half, so two decisive video titles win.
    assert result.primary_topic == "Motivation"


def test_no_topical_evidence_yields_no_classification() -> None:
    result = _service().classify([_video("Vlog: my trip to the mountains")])

    assert result.primary_topic is None
    assert result.topic_confidence is None
    assert result.all_topics == []


def test_classification_disabled_returns_nothing() -> None:
    result = _service(_settings(topic_classification_enabled=False)).classify(
        [_video("UPSC prelims mains")]
    )

    assert result.primary_topic is None


def test_v2_master_switch_off_disables_classification() -> None:
    result = _service(
        _settings(discovery_v2_enabled=False, topic_classification_enabled=True)
    ).classify([_video("UPSC prelims mains")])

    assert result.primary_topic is None


def test_empty_taxonomy_degrades_gracefully() -> None:
    result = _service(taxonomy={}).classify([_video("UPSC prelims")])

    assert result.primary_topic is None


def test_as_dict_serializes_all_topics_as_a_string() -> None:
    videos = [_video("UPSC prelims mains"), _video("Career guidance resume tips")]

    payload = _service().classify(videos).as_dict()

    assert isinstance(payload["all_topics"], str)
    assert "UPSC" in payload["all_topics"]


# --- Topic matching (Feature 11) -------------------------------------------


def test_topic_match_score_prefers_creators_actually_covering_the_topic() -> None:
    """The spec's example: targeting 'Online MBA', a real MBA channel must
    outscore a channel that merely appeared in the search results."""
    service = _service()
    mba_videos = [_video("Online MBA review"), _video("Best MBA colleges and placement")]
    unrelated_videos = [_video("UPSC prelims strategy"), _video("IAS mains answer writing")]

    mba_match = service.topic_match_score(service.classify(mba_videos), "MBA")
    unrelated_match = service.topic_match_score(service.classify(unrelated_videos), "MBA")

    assert mba_match is not None and unrelated_match is not None
    assert mba_match > unrelated_match
    assert unrelated_match == 0.0


def test_topic_match_score_is_none_when_no_desired_topic_configured() -> None:
    """'Not applicable' must be distinguishable from 'zero match', or every
    creator would be penalised when targeting is off."""
    service = _service(_settings(desired_topic=""))

    assert service.topic_match_score(service.classify([_video("UPSC prelims")])) is None


def test_topic_match_falls_back_to_the_configured_desired_topic() -> None:
    service = _service(_settings(desired_topic="UPSC"))

    score = service.topic_match_score(service.classify([_video("UPSC prelims mains")]))

    assert score is not None and score > 50


def test_topic_match_is_case_insensitive() -> None:
    service = _service()
    classification = service.classify([_video("Online MBA review and placement")])

    assert service.topic_match_score(classification, "mba") == service.topic_match_score(
        classification, "MBA"
    )


def test_shipped_taxonomy_classifies_a_real_upsc_channel() -> None:
    """Guards the real config/discovery/topics.json rather than a fixture."""
    service = TopicClassificationService(_settings())
    videos = [
        _video("UPSC prelims 2026 strategy"),
        _video("IAS mains answer writing practice"),
        _video("Civil services optional subject choice"),
    ]

    result = service.classify(videos)

    assert result.primary_topic == "UPSC"
