"""Smoke-test every dashboard page against the built warehouse.

Skipped unless the DuckDB warehouse exists (run `make demo` first).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")

REPO_ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = Path(
    os.getenv("CLAIMWATCH_DUCKDB_PATH", REPO_ROOT / "data" / "warehouse" / "claimwatch.duckdb")
)
PAGES = sorted((REPO_ROOT / "dashboard" / "pages").glob("*.py"))

pytestmark = pytest.mark.skipif(not WAREHOUSE.exists(), reason="warehouse not built")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.stem)
def test_page_renders_without_errors(page, monkeypatch):
    monkeypatch.setenv("CLAIMWATCH_DUCKDB_PATH", str(WAREHOUSE))
    monkeypatch.syspath_prepend(str(REPO_ROOT))
    app = st_testing.AppTest.from_file(str(page), default_timeout=60).run()
    assert not app.exception, [e.message for e in app.exception]
    assert not app.error, [e.value for e in app.error]
    assert app.title[0].value


def test_overview_kpis_follow_the_product_filter(monkeypatch):
    monkeypatch.setenv("CLAIMWATCH_DUCKDB_PATH", str(WAREHOUSE))
    monkeypatch.syspath_prepend(str(REPO_ROOT))
    app = st_testing.AppTest.from_file(
        str(REPO_ROOT / "dashboard" / "pages" / "claims_overview.py"), default_timeout=60
    ).run()
    total = app.metric[0].value
    app.sidebar.selectbox[0].select("HOMEOWNERS").run()
    assert not app.exception
    assert app.metric[0].value != total
