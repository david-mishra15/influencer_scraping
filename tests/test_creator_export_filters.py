from datetime import date
from unittest.mock import AsyncMock, MagicMock

from database.repositories.creator_repository import CreatorRepository


def _mock_session() -> AsyncMock:
    session = AsyncMock()
    execute_result = MagicMock()
    execute_result.scalars.return_value.all.return_value = []
    session.execute.return_value = execute_result
    return session


async def test_list_for_export_filters_by_date_range() -> None:
    session = _mock_session()

    await CreatorRepository(session).list_for_export(
        from_date=date(2026, 7, 1), to_date=date(2026, 7, 15)
    )

    rendered = str(session.execute.call_args.args[0])
    assert "creators.created_at >=" in rendered
    assert "creators.created_at <" in rendered


async def test_list_for_export_with_email_true_filters_not_null() -> None:
    session = _mock_session()

    await CreatorRepository(session).list_for_export(with_email=True)

    rendered = str(session.execute.call_args.args[0])
    assert "creators.primary_email IS NOT NULL" in rendered


async def test_list_for_export_with_email_false_filters_is_null() -> None:
    session = _mock_session()

    await CreatorRepository(session).list_for_export(with_email=False)

    rendered = str(session.execute.call_args.args[0])
    assert "creators.primary_email IS NULL" in rendered


async def test_list_for_export_manual_review_pending_filters_status() -> None:
    session = _mock_session()

    await CreatorRepository(session).list_for_export(manual_review_pending=True)

    rendered = str(session.execute.call_args.args[0])
    assert "creators.manual_review_status" in rendered


async def test_list_for_export_outreach_ready_filters_status() -> None:
    session = _mock_session()

    await CreatorRepository(session).list_for_export(outreach_ready=True)

    rendered = str(session.execute.call_args.args[0])
    assert "creators.outreach_status" in rendered


async def test_list_outreach_ready_requires_email_status_and_not_do_not_contact() -> None:
    session = _mock_session()

    await CreatorRepository(session).list_outreach_ready(limit=20)

    rendered = str(session.execute.call_args.args[0])
    assert "creators.primary_email IS NOT NULL" in rendered
    assert "creators.outreach_status" in rendered
    assert "creators.do_not_contact" in rendered
