"""Backward-compatibility guarantees for the V2 release.

V1 is in production. These tests pin the contract that V2 must not break:
with ``DISCOVERY_V2_ENABLED`` left at its default the system behaves exactly
as it did before, and the additive V2 columns/filters/exports never disturb
an existing caller.
"""

from datetime import UTC, datetime, timedelta

import pytest

from config.settings import Settings
from database.repositories.creator_repository import CreatorRepository
from models.creator import Creator, GrowthTrend
from schemas.creator import CreatorCreate, CreatorFilters
from services.creator_pipeline import CreatorDiscoveryPipeline
from services.export import CreatorLeadExportService, CsvExportService
from services.keyword_expansion import KeywordExpansionService
from services.lead_scoring import LeadScoringService, QualityFilterService
from services.quality_metrics import QualityMetricsService
from services.topic_classification import TopicClassificationService

NOW = datetime.now(UTC)


# --- The master switch defaults to off -------------------------------------


def test_v2_is_off_by_default() -> None:
    """A deployment that pulls V2 without changing configuration keeps
    running V1."""
    settings = Settings(_env_file=None)

    assert settings.discovery_v2_enabled is False
    assert settings.v2_video_first_active is False
    assert settings.v2_keyword_expansion_active is False
    assert settings.v2_lead_score_active is False
    assert settings.v2_topic_classification_active is False


def test_sub_switches_cannot_enable_v2_on_their_own() -> None:
    """There must be exactly one switch that decides whether V2 runs."""
    settings = Settings(
        _env_file=None,
        discovery_v2_enabled=False,
        discovery_video_first_enabled=True,
        keyword_expansion_enabled=True,
        lead_score_v2_enabled=True,
        topic_classification_enabled=True,
    )

    assert settings.v2_video_first_active is False
    assert settings.v2_keyword_expansion_active is False
    assert settings.v2_lead_score_active is False
    assert settings.v2_topic_classification_active is False


def test_v2_thresholds_default_to_disabled() -> None:
    """Turning V2 on must not silently start rejecting channels V1 kept."""
    settings = Settings(_env_file=None, discovery_v2_enabled=True)

    assert settings.min_health_score == 0
    assert settings.min_topic_match_score == 0.0
    assert settings.desired_topic == ""


def test_v1_quality_thresholds_are_unchanged() -> None:
    settings = Settings(_env_file=None)

    assert settings.min_average_views == 500
    assert settings.min_engagement_rate == 1.0
    assert settings.max_last_upload_days == 90
    assert settings.min_uploads_last_90_days == 1
    assert settings.min_total_video_count == 5
    assert settings.lead_score_threshold == 40


def test_v1_lead_score_weights_are_unchanged() -> None:
    settings = Settings(_env_file=None)

    assert settings.lead_score_weight_subscriber_quality == 15
    assert settings.lead_score_weight_average_views == 25
    assert settings.lead_score_weight_engagement == 25
    assert settings.lead_score_weight_recent_upload == 10
    assert settings.lead_score_weight_upload_frequency == 10
    assert settings.lead_score_weight_growth_trend == 10
    assert settings.lead_score_weight_video_count == 5


# --- V2 services are inert while the master switch is off ------------------


def test_keyword_expansion_is_inert_when_v2_is_off() -> None:
    service = KeywordExpansionService(Settings(_env_file=None))

    assert service.expand("UPSC") == ["UPSC"]


def test_topic_classification_is_inert_when_v2_is_off() -> None:
    service = TopicClassificationService(Settings(_env_file=None))
    videos = [
        {
            "video_id": "v1",
            "view_count": 100,
            "published_at": NOW,
            "title": "UPSC prelims mains ias",
            "description": "civil services",
        }
    ]

    assert service.classify(videos).primary_topic is None


# --- V1 scoring is byte-identical ------------------------------------------


def _videos(count: int = 10) -> list[dict]:
    return [
        {
            "video_id": f"v{i}",
            "view_count": 5_000,
            "published_at": NOW - timedelta(days=i * 5),
            "title": "UPSC prelims",
            "description": "ias",
            "like_count": 200,
            "comment_count": 30,
        }
        for i in range(count)
    ]


def test_v1_quality_metrics_are_unaffected_by_the_extra_video_fields() -> None:
    """V2 surfaces title/description/likes/comments on each fetched video.
    QualityMetricsService must ignore them and produce identical numbers."""
    settings = Settings(_env_file=None)
    service = QualityMetricsService(settings)

    with_extras = service.compute(_videos(), 20_000, now=NOW)
    bare = service.compute(
        [
            {
                "video_id": v["video_id"],
                "view_count": v["view_count"],
                "published_at": v["published_at"],
            }
            for v in _videos()
        ],
        20_000,
        now=NOW,
    )

    assert with_extras == bare


def test_v1_lead_score_is_unchanged_when_v2_is_enabled() -> None:
    """LeadScoringService reads only V1 settings, so enabling V2 cannot move
    an existing score."""
    v1_settings = Settings(_env_file=None)
    v2_settings = Settings(_env_file=None, discovery_v2_enabled=True)
    metrics = QualityMetricsService(v1_settings).compute(_videos(), 20_000, now=NOW)

    v1_score = LeadScoringService(v1_settings).score(
        subscriber_count=20_000, video_count=300, metrics=metrics
    )
    v2_score = LeadScoringService(v2_settings).score(
        subscriber_count=20_000, video_count=300, metrics=metrics
    )

    assert v1_score == v2_score


def test_v1_quality_filter_is_unchanged_when_v2_is_enabled() -> None:
    v1_settings = Settings(_env_file=None)
    v2_settings = Settings(_env_file=None, discovery_v2_enabled=True)
    metrics = QualityMetricsService(v1_settings).compute(_videos(), 20_000, now=NOW)

    assert (
        QualityFilterService(v1_settings).evaluate(video_count=300, metrics=metrics).passed
        == QualityFilterService(v2_settings).evaluate(video_count=300, metrics=metrics).passed
    )


# --- Schemas and persistence stay additive ---------------------------------


def test_creator_create_still_accepts_a_v1_only_payload() -> None:
    """Existing callers construct CreatorCreate without any V2 field."""
    payload = CreatorCreate(
        channel_id="UC-1",
        channel_url="https://www.youtube.com/channel/UC-1",
        title="Legacy Channel",
        subscriber_count=10_000,
        lead_score=55,
    )

    assert payload.health_score is None
    assert payload.primary_topic is None
    assert payload.is_suspected_fake_subscribers is False
    # A row written before V2 is recorded as V1-scored.
    assert payload.lead_score_version == 1
    assert payload.discovery_source is None


def test_creator_filters_default_to_v1_behaviour() -> None:
    filters = CreatorFilters()

    assert filters.min_health_score is None
    assert filters.primary_topic is None
    assert filters.topic is None
    assert filters.exclude_suspected_fake_subscribers is False


def _where_clause(filters: CreatorFilters) -> str:
    """The WHERE fragment only.

    The SELECT list always names every mapped column including the new V2
    ones -- that is expected. What must not change for a V1 caller is the set
    of *conditions* applied.
    """
    repository = CreatorRepository(session=None)  # type: ignore[arg-type]
    rendered = str(repository._filtered_statement(filters))
    _, _, where = rendered.partition("WHERE")
    return where


def test_v1_filters_produce_no_v2_sql_clauses() -> None:
    """An untouched V1 query must not gain new WHERE conditions."""
    where = _where_clause(CreatorFilters(keyword="tech"))

    assert "health_score" not in where
    assert "primary_topic" not in where
    assert "is_suspected_fake_subscribers" not in where


def test_v2_filters_add_their_clauses_when_requested() -> None:
    where = _where_clause(
        CreatorFilters(
            min_health_score=60,
            topic="UPSC",
            exclude_suspected_fake_subscribers=True,
        )
    )

    assert "health_score" in where
    assert "primary_topic" in where
    assert "is_suspected_fake_subscribers" in where


def test_v1_ordering_is_preserved() -> None:
    repository = CreatorRepository(session=None)  # type: ignore[arg-type]

    rendered = str(repository._filtered_statement(CreatorFilters()))

    assert rendered.index("creators.lead_score DESC") < rendered.index(
        "creators.subscriber_count DESC"
    )


# --- Exports keep their exact contract -------------------------------------


def _creator(**overrides) -> Creator:
    creator = Creator(
        channel_id="UC-1",
        channel_url="https://www.youtube.com/channel/UC-1",
        title="Legacy",
        subscriber_count=10_000,
        video_count=50,
        view_count=500_000,
        lead_score=60,
        growth_trend=GrowthTrend.STABLE,
        uploads_last_90_days=4,
    )
    for key, value in overrides.items():
        setattr(creator, key, value)
    return creator


def test_public_csv_export_columns_are_unchanged() -> None:
    """The /export/csv contract is frozen -- V2 must not append to it."""
    assert CsvExportService.columns == [
        "Title",
        "Channel URL",
        "Subscribers",
        "Videos",
        "Views",
        "Keyword",
        "Description",
        "Contact Email",
        "Website",
        "Instagram",
        "Facebook",
        "LinkedIn",
        "Twitter",
        "Telegram",
        "Published Date",
        "Thumbnail",
        "Lead Score",
        "Engagement Rate",
        "Average Views",
        "Growth Trend",
        "Recent Upload",
        "Upload Frequency",
    ]


def test_lead_export_full_columns_are_unchanged() -> None:
    export = CreatorLeadExportService()

    assert "health_score" not in export.full_columns
    assert "primary_topic" not in export.full_columns


def test_v2_export_extends_rather_than_replaces_the_full_export() -> None:
    export = CreatorLeadExportService()

    assert export.v2_columns[: len(export.full_columns)] == export.full_columns
    assert "health_score" in export.v2_columns
    assert "primary_topic" in export.v2_columns


def test_v2_export_renders_v1_rows_without_error() -> None:
    """Rows discovered under V1 have NULL V2 columns and must still export."""
    content = CreatorLeadExportService().export_v2([_creator()])

    assert "health_score" in content.splitlines()[0]


# --- The V1 pipeline is still selected when V2 is off ----------------------


@pytest.mark.asyncio
async def test_runner_uses_the_v1_pipeline_and_service_when_v2_is_off() -> None:
    from services.discovery_runner import DiscoveryRunner
    from services.youtube_discovery import YouTubeDiscoveryService

    runner = DiscoveryRunner(
        session=None,  # type: ignore[arg-type]
        settings=Settings(_env_file=None),
        job_repository=object(),  # type: ignore[arg-type]
        creator_repository=object(),  # type: ignore[arg-type]
        quota_tracker=object(),  # type: ignore[arg-type]
    )

    assert type(runner._pipeline) is CreatorDiscoveryPipeline
    assert type(runner._youtube_discovery) is YouTubeDiscoveryService


@pytest.mark.asyncio
async def test_runner_uses_the_v2_pipeline_and_service_when_v2_is_on() -> None:
    from services.creator_pipeline_v2 import CreatorDiscoveryPipelineV2
    from services.discovery_runner import DiscoveryRunner
    from services.video_discovery import VideoFirstDiscoveryService

    runner = DiscoveryRunner(
        session=None,  # type: ignore[arg-type]
        settings=Settings(_env_file=None, discovery_v2_enabled=True),
        job_repository=object(),  # type: ignore[arg-type]
        creator_repository=object(),  # type: ignore[arg-type]
        quota_tracker=object(),  # type: ignore[arg-type]
    )

    assert isinstance(runner._pipeline, CreatorDiscoveryPipelineV2)
    assert isinstance(runner._youtube_discovery, VideoFirstDiscoveryService)
