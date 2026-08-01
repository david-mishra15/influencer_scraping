"""Loads and renders outreach email templates from ``templates/``.

Kept separate from any single sender so both the database-backed
``OutreachService`` and the CSV test-mode ``CsvOutreachService`` render
through the exact same subject/body files -- editing outreach copy is a
template edit, never a code change, and both modes stay in sync
automatically.
"""

from __future__ import annotations

import re
from pathlib import Path

_PLACEHOLDER_PATTERN = re.compile(r"\{\{\s*(\w+)\s*\}\}")


class EmailTemplateRenderer:
    def __init__(self, templates_dir: Path | str = "templates") -> None:
        self._templates_dir = Path(templates_dir)
        self._subject_template = self._read("outreach_subject.txt")
        self._body_template = self._read("outreach_body.txt")

    def _read(self, filename: str) -> str:
        return (self._templates_dir / filename).read_text(encoding="utf-8")

    def render(self, *, name: str, email: str) -> tuple[str, str]:
        values = {"name": name, "email": email}
        subject = self._render_one(self._subject_template, values).strip()
        body = self._render_one(self._body_template, values)
        return subject, body

    @staticmethod
    def _render_one(template: str, values: dict[str, str]) -> str:
        return _PLACEHOLDER_PATTERN.sub(lambda m: values.get(m.group(1), m.group(0)), template)
