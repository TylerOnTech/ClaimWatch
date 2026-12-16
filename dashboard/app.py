"""ClaimWatch stakeholder dashboard (read-only, backed by the dbt reporting marts).

Run from the repository root:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

st.set_page_config(page_title="ClaimWatch", layout="wide")

PAGES = Path(__file__).parent / "pages"
navigation = st.navigation(
    [
        st.Page(PAGES / "claims_overview.py", title="Claims Overview", default=True),
        st.Page(PAGES / "data_quality.py", title="Data Quality Monitoring"),
        st.Page(PAGES / "exception_explorer.py", title="Exception Explorer"),
        st.Page(PAGES / "claims_financials.py", title="Claims Financials"),
    ]
)
navigation.run()
