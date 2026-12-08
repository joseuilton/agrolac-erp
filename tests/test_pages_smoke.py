"""Render every page with Streamlit's AppTest as an admin user.

Without DATABASE_URL the pages must degrade gracefully (friendly error messages),
never raise an uncaught exception. With a database they render real data.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.auth import CurrentUser
from app.navigation import PAGES

ROOT = Path(__file__).resolve().parents[1]

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.file)
def test_page_renders_without_exception(page, monkeypatch):
    monkeypatch.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app" / "pages" / page.file), default_timeout=30)
    at.session_state["user"] = CurrentUser(id=1, email="admin@example.com", name="Admin", role="admin")
    at.run()
    assert not at.exception, f"{page.file}: {[e.value for e in at.exception]}"


def test_entry_point_shows_login_without_configuration(monkeypatch):
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("AGROLAC_DEV_EMAIL", raising=False)
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert any("AgroLac ERP" in m.value for m in at.markdown)


def test_dev_login_without_database_shows_friendly_error(monkeypatch):
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("AGROLAC_DEV_EMAIL", "dev@example.com")
    monkeypatch.setenv("DATABASE_URL", "postgresql://nouser:x@127.0.0.1:1/none")
    from app.core import db
    monkeypatch.setattr(db, "_engine", None)  # do not reuse a connection opened by earlier tests
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=30)
    at.run()
    at.button[0].click().run()
    assert not at.exception
    assert at.error and "banco de dados" in at.error[0].value
