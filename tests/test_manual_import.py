from models.creator import Creator, EmailSource, ManualReviewStatus, OutreachStatus
from scripts.import_manual_contacts import import_rows


class FakeCreatorRepository:
    """Mirrors the CreatorRepository methods import_rows depends on, without
    a database."""

    def __init__(self, creators: list[Creator]) -> None:
        self._by_channel_id = {creator.channel_id: creator for creator in creators}
        self.manual_email_calls: list[tuple[str, str]] = []
        self.review_status_calls: list[tuple[str, ManualReviewStatus]] = []

    async def get_by_channel_id(self, channel_id: str) -> Creator | None:
        return self._by_channel_id.get(channel_id)

    async def apply_manual_email(self, creator: Creator, email: str) -> None:
        creator.primary_email = email
        creator.email_source = EmailSource.MANUAL
        creator.manual_review_status = ManualReviewStatus.REVIEWED
        creator.outreach_status = OutreachStatus.READY
        self.manual_email_calls.append((creator.channel_id, email))

    async def mark_manual_review_status(self, creator: Creator, status: ManualReviewStatus) -> None:
        creator.manual_review_status = status
        self.review_status_calls.append((creator.channel_id, status))


def _creator(channel_id: str, primary_email: str | None = None) -> Creator:
    return Creator(
        channel_id=channel_id,
        channel_url=f"https://www.youtube.com/channel/{channel_id}",
        title=channel_id,
        primary_email=primary_email,
        manual_review_status=ManualReviewStatus.PENDING,
        outreach_status=OutreachStatus.NOT_READY,
    )


async def test_manual_import_updates_correct_creator_by_channel_id() -> None:
    creator = _creator("UC1")
    repository = FakeCreatorRepository([creator])
    rows = [{"channel_id": "UC1", "primary_email": "hello@example.com"}]

    summary = await import_rows(rows, repository)

    assert repository.manual_email_calls == [("UC1", "hello@example.com")]
    assert summary.processed == 1
    assert summary.updated == 1
    assert summary.skipped == 0
    assert summary.invalid == 0
    assert summary.not_found == 0


async def test_manual_import_rejects_invalid_email() -> None:
    creator = _creator("UC1")
    repository = FakeCreatorRepository([creator])
    rows = [{"channel_id": "UC1", "primary_email": "not-an-email"}]

    summary = await import_rows(rows, repository)

    assert repository.manual_email_calls == []
    assert summary.invalid == 1
    assert summary.updated == 0


async def test_manual_import_blank_email_does_not_overwrite_existing_data() -> None:
    creator = _creator("UC1", primary_email="already@example.com")
    repository = FakeCreatorRepository([creator])
    rows = [{"channel_id": "UC1", "primary_email": ""}]

    summary = await import_rows(rows, repository)

    assert repository.manual_email_calls == []
    assert creator.primary_email == "already@example.com"
    assert summary.skipped == 1


async def test_manual_import_not_found_channel_id_is_counted_and_skipped() -> None:
    repository = FakeCreatorRepository([])
    rows = [{"channel_id": "UC_MISSING", "primary_email": "hello@example.com"}]

    summary = await import_rows(rows, repository)

    assert repository.manual_email_calls == []
    assert summary.not_found == 1


async def test_manual_import_blank_row_with_email_not_found_marker_updates_status() -> None:
    creator = _creator("UC1")
    repository = FakeCreatorRepository([creator])
    rows = [{"channel_id": "UC1", "primary_email": "", "manual_review_status": "email_not_found"}]

    summary = await import_rows(rows, repository)

    assert repository.review_status_calls == [("UC1", ManualReviewStatus.EMAIL_NOT_FOUND)]
    assert summary.updated == 1


async def test_manual_import_summary_counts_all_processed_rows() -> None:
    creator = _creator("UC1")
    repository = FakeCreatorRepository([creator])
    rows = [
        {"channel_id": "UC1", "primary_email": "hello@example.com"},
        {"channel_id": "UC_MISSING", "primary_email": "hi@example.com"},
        {"channel_id": "", "primary_email": "hi@example.com"},
        {"channel_id": "UC1", "primary_email": "bad-email"},
    ]

    summary = await import_rows(rows, repository)

    assert summary.processed == 4
