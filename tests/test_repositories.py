from schemas.creator import CreatorFilters
from database.repositories.creator_repository import CreatorRepository


def test_creator_repository_filtered_statement_contains_expected_clauses() -> None:
    repository = CreatorRepository(session=None)  # type: ignore[arg-type]

    statement = repository._filtered_statement(
        CreatorFilters(category="food", city="Mumbai", min_followers=5_000, max_followers=40_000)
    )

    rendered = str(statement)
    assert "creators.category" in rendered
    assert "creators.city" in rendered
    assert "creators.followers" in rendered
