from pathlib import Path

from services.email_templates import EmailTemplateRenderer


def test_render_substitutes_known_placeholders(tmp_path: Path) -> None:
    (tmp_path / "outreach_subject.txt").write_text("Hello {{name}}", encoding="utf-8")
    (tmp_path / "outreach_body.txt").write_text(
        "Hi {{name}}, reach me at {{email}}.", encoding="utf-8"
    )

    renderer = EmailTemplateRenderer(templates_dir=tmp_path)
    subject, body = renderer.render(name="Rahul", email="rahul@gmail.com")

    assert subject == "Hello Rahul"
    assert body == "Hi Rahul, reach me at rahul@gmail.com."


def test_render_tolerates_whitespace_inside_braces(tmp_path: Path) -> None:
    (tmp_path / "outreach_subject.txt").write_text("Hi {{ name }}", encoding="utf-8")
    (tmp_path / "outreach_body.txt").write_text("Body {{ email }}", encoding="utf-8")

    renderer = EmailTemplateRenderer(templates_dir=tmp_path)
    subject, body = renderer.render(name="David", email="david@gmail.com")

    assert subject == "Hi David"
    assert body == "Body david@gmail.com"


def test_render_leaves_unknown_placeholders_untouched(tmp_path: Path) -> None:
    (tmp_path / "outreach_subject.txt").write_text("{{name}} {{unknown}}", encoding="utf-8")
    (tmp_path / "outreach_body.txt").write_text("body", encoding="utf-8")

    renderer = EmailTemplateRenderer(templates_dir=tmp_path)
    subject, _ = renderer.render(name="David", email="d@example.com")

    assert subject == "David {{unknown}}"


def test_production_templates_load_and_support_placeholders() -> None:
    """The real templates/ directory at the repo root -- confirms the files
    required by scripts/run_outreach.py actually exist and are renderable."""
    renderer = EmailTemplateRenderer()

    subject, body = renderer.render(name="Rahul", email="rahul@gmail.com")

    assert subject
    assert "Rahul" in body
    assert "{{name}}" not in body
    assert "{{email}}" not in body
