import inspect
from pathlib import Path

from services.csv_outreach import CsvOutreachService, CsvRecipient, read_csv_recipients
from services.email_provider import EmailSendResult
from services.email_templates import EmailTemplateRenderer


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


def _renderer(tmp_path: Path) -> EmailTemplateRenderer:
    (tmp_path / "outreach_subject.txt").write_text("Hi {{name}}", encoding="utf-8")
    (tmp_path / "outreach_body.txt").write_text("Body for {{name}} <{{email}}>", encoding="utf-8")
    return EmailTemplateRenderer(templates_dir=tmp_path)


def test_read_csv_recipients_parses_name_and_email(tmp_path: Path) -> None:
    csv_path = tmp_path / "friends.csv"
    csv_path.write_text(
        "name,email\nDavid,david@gmail.com\nRahul,rahul@gmail.com\n", encoding="utf-8"
    )

    recipients = read_csv_recipients(csv_path)

    assert recipients == [
        CsvRecipient(name="David", email="david@gmail.com"),
        CsvRecipient(name="Rahul", email="rahul@gmail.com"),
    ]


def test_read_csv_recipients_skips_rows_without_email(tmp_path: Path) -> None:
    csv_path = tmp_path / "friends.csv"
    csv_path.write_text("name,email\nDavid,\nRahul,rahul@gmail.com\n", encoding="utf-8")

    recipients = read_csv_recipients(csv_path)

    assert recipients == [CsvRecipient(name="Rahul", email="rahul@gmail.com")]


def test_read_csv_recipients_falls_back_to_email_when_name_blank(tmp_path: Path) -> None:
    csv_path = tmp_path / "friends.csv"
    csv_path.write_text("name,email\n,anon@example.com\n", encoding="utf-8")

    recipients = read_csv_recipients(csv_path)

    assert recipients == [CsvRecipient(name="anon@example.com", email="anon@example.com")]


def test_csv_dry_run_sends_no_email(tmp_path: Path) -> None:
    provider = FakeEmailProvider()
    service = CsvOutreachService(provider=provider, template_renderer=_renderer(tmp_path))
    recipients = [CsvRecipient(name="David", email="david@gmail.com")]

    summary = service.run(recipients, dry_run=True)

    assert provider.sent_messages == []
    assert summary.sent_count == 0
    assert len(summary.previews) == 1
    assert summary.previews[0].subject == "Hi David"


def test_csv_real_send_calls_provider_for_each_recipient(tmp_path: Path) -> None:
    provider = FakeEmailProvider(success=True)
    service = CsvOutreachService(provider=provider, template_renderer=_renderer(tmp_path))
    recipients = [
        CsvRecipient(name="David", email="david@gmail.com"),
        CsvRecipient(name="Rahul", email="rahul@gmail.com"),
    ]

    summary = service.run(recipients, dry_run=False)

    assert len(provider.sent_messages) == 2
    assert summary.sent_count == 2
    assert summary.failed_count == 0


def test_csv_real_send_failure_is_recorded_without_crashing(tmp_path: Path) -> None:
    provider = FakeEmailProvider(success=False)
    service = CsvOutreachService(provider=provider, template_renderer=_renderer(tmp_path))

    summary = service.run([CsvRecipient(name="David", email="david@gmail.com")], dry_run=False)

    assert summary.failed_count == 1
    assert summary.sent_count == 0


def test_csv_send_without_provider_outside_dry_run_raises(tmp_path: Path) -> None:
    service = CsvOutreachService(provider=None, template_renderer=_renderer(tmp_path))

    try:
        service.run([CsvRecipient(name="David", email="david@gmail.com")], dry_run=False)
        raised = False
    except RuntimeError:
        raised = True

    assert raised


def test_csv_outreach_service_has_no_database_dependency() -> None:
    """CsvOutreachService's constructor doesn't accept a session or any
    repository -- there is no way for CSV mode to read/write creators or
    outreach_logs, and it never requires outreach_status."""
    params = inspect.signature(CsvOutreachService.__init__).parameters

    assert "session" not in params
    assert "creator_repository" not in params
    assert "outreach_repository" not in params
