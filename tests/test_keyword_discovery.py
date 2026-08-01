from unittest.mock import AsyncMock, MagicMock

from config.settings import Settings
from scripts.run_discovery import normalize_keywords
from services.discovery_job_service import DiscoveryJobGenerator


def test_normalize_keywords_strips_dedupes_and_drops_blanks() -> None:
    assert normalize_keywords([" ssc exam ", "ssc exam", "", "   ", "banking exam"]) == [
        "ssc exam",
        "banking exam",
    ]


def test_normalize_keywords_handles_none() -> None:
    assert normalize_keywords(None) == []


async def test_generate_and_persist_keywords_creates_one_job_per_keyword() -> None:
    session = AsyncMock()
    execute_result = MagicMock()
    execute_result.scalars.return_value.all.return_value = []
    session.execute.return_value = execute_result

    generator = DiscoveryJobGenerator(session, Settings())
    total, created = await generator.generate_and_persist_keywords(
        ["ssc exam", "ssc exam", " banking exam "]
    )

    assert total == 2
    assert created == 2
    added_jobs = [call.args[0] for call in session.add.call_args_list]
    assert {job.query for job in added_jobs} == {"ssc exam", "banking exam"}
    # Targeted jobs never carry category/city/state -- that's what keeps
    # them distinct from broad category x city/state jobs.
    assert all(
        job.category is None and job.city is None and job.state is None for job in added_jobs
    )


async def test_generate_and_persist_keywords_is_idempotent_for_existing_query() -> None:
    session = AsyncMock()
    execute_result = MagicMock()
    execute_result.scalars.return_value.all.return_value = ["ssc exam"]
    session.execute.return_value = execute_result

    generator = DiscoveryJobGenerator(session, Settings())
    total, created = await generator.generate_and_persist_keywords(["ssc exam"])

    assert total == 1
    assert created == 0
    session.add.assert_not_called()
