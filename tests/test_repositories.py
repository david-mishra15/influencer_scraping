from database.repositories.creator_repository import CreatorRepository
from models.creator import GrowthTrend
from schemas.creator import CreatorFilters


def test_creator_repository_filtered_statement_contains_expected_clauses() -> None:
    repository = CreatorRepository(session=None)  # type: ignore[arg-type]

    statement = repository._filtered_statement(
        CreatorFilters(keyword="tech", min_subscribers=5_000, max_subscribers=40_000)
    )

    rendered = str(statement)
    assert "creators.keyword" in rendered
    assert "creators.subscriber_count" in rendered


def test_creator_repository_filtered_statement_orders_by_lead_score_first() -> None:
    repository = CreatorRepository(session=None)  # type: ignore[arg-type]

    statement = repository._filtered_statement(CreatorFilters())

    rendered = str(statement)
    assert rendered.index("creators.lead_score DESC") < rendered.index(
        "creators.subscriber_count DESC"
    )


def test_creator_repository_filtered_statement_contains_quality_scoring_clauses() -> None:
    repository = CreatorRepository(session=None)  # type: ignore[arg-type]

    statement = repository._filtered_statement(
        CreatorFilters(
            min_lead_score=50,
            min_engagement_rate=2.0,
            min_avg_views=1000,
            growth_trend=GrowthTrend.GROWING,
            max_last_upload_days=30,
            min_uploads_last_90_days=2,
        )
    )

    rendered = str(statement)
    assert "creators.lead_score >=" in rendered
    assert "creators.engagement_rate >=" in rendered
    assert "creators.avg_views >=" in rendered
    assert "creators.growth_trend =" in rendered
    assert "creators.last_upload_days <=" in rendered
    assert "creators.uploads_last_90_days >=" in rendered
