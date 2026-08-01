from unittest.mock import AsyncMock

from config.settings import Settings
from models.creator import Creator, OutreachStatus
from models.outreach_log import OutreachLogStatus
from services.email_provider import EmailSendResult
from services.outreach_service import OutreachService


def _creator(channel_id: str = "UC1", email: str = "hello@example.com") -> Creator:
    creator = Creator(
        channel_id=channel_id,
        channel_url=f"https://www.youtube.com/channel/{channel_id}",
        title="Tech India",
        primary_email=email,
        outreach_status=OutreachStatus.READY,
        outreach_attempts=0,
        do_not_contact=False,
    )
    creator.id = 1
    return creator


class FakeCreatorRepository:
    def __init__(self, creators: list[Creator]) -> None:
        self._creators = creators

    async def list_outreach_ready(self, limit: int) -> list[Creator]:
        return self._creators[:limit]


class FakeOutreachRepository:
    def __init__(self, already_sent_creator_ids: set[int] | None = None) -> None:
        self._already_sent = already_sent_creator_ids or set()
        self.recorded: list[dict] = []

    async def has_successful_outreach(self, creator_id: int) -> bool:
        return creator_id in self._already_sent

    async def record(self, **kwargs) -> None:
        self.recorded.append(kwargs)


class FakeEmailProvider:
    name = "fake"

    def __init__(self, success: bool = True) -> None:
        self.success = success
        self.sent_messages = []

    def send_email(self, message):
        self.sent_messages.append(message)
        if self.success:
            return EmailSendResult(success=True, provider_message_id="msg-1")
        return EmailSendResult(success=False, error_message="simulated failure")


def _service(creators, outreach_repository=None, provider=None) -> OutreachService:
    return OutreachService(
        session=AsyncMock(),
        settings=Settings(),
        provider=provider,
        creator_repository=FakeCreatorRepository(creators),
        outreach_repository=outreach_repository or FakeOutreachRepository(),
    )


async def test_dry_run_sends_no_email_and_does_not_change_status() -> None:
    creator = _creator()
    provider = FakeEmailProvider()
    service = _service([creator], provider=provider)

    summary = await service.run(limit=10, dry_run=True)

    assert provider.sent_messages == []
    assert creator.outreach_status == OutreachStatus.READY
    assert creator.outreach_attempts == 0
    assert len(summary.previews) == 1
    assert summary.previews[0].recipient_email == "hello@example.com"
    assert summary.sent_count == 0


async def test_real_send_success_updates_status_and_records_log() -> None:
    creator = _creator()
    provider = FakeEmailProvider(success=True)
    outreach_repository = FakeOutreachRepository()
    service = _service([creator], outreach_repository=outreach_repository, provider=provider)

    summary = await service.run(limit=10, dry_run=False)

    assert len(provider.sent_messages) == 1
    assert creator.outreach_status == OutreachStatus.SENT
    assert creator.outreach_attempts == 1
    assert summary.sent_count == 1
    assert outreach_repository.recorded[0]["status"] == OutreachLogStatus.SENT


async def test_real_send_failure_marks_failed_without_crashing_run() -> None:
    creator = _creator()
    provider = FakeEmailProvider(success=False)
    outreach_repository = FakeOutreachRepository()
    service = _service([creator], outreach_repository=outreach_repository, provider=provider)

    summary = await service.run(limit=10, dry_run=False)

    assert creator.outreach_status == OutreachStatus.FAILED
    assert summary.failed_count == 1
    assert outreach_repository.recorded[0]["status"] == OutreachLogStatus.FAILED


async def test_duplicate_outreach_is_prevented() -> None:
    creator = _creator()
    outreach_repository = FakeOutreachRepository(already_sent_creator_ids={creator.id})
    provider = FakeEmailProvider()
    service = _service([creator], outreach_repository=outreach_repository, provider=provider)

    summary = await service.run(limit=10, dry_run=False)

    assert provider.sent_messages == []
    assert summary.skipped_duplicate == 1
    assert summary.sent_count == 0


async def test_sending_without_a_provider_outside_dry_run_raises() -> None:
    creator = _creator()
    service = _service([creator], provider=None)

    try:
        await service.run(limit=10, dry_run=False)
        raised = False
    except RuntimeError:
        raised = True

    assert raised
