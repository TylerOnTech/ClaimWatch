"""Shared layout, palette, and filter helpers for the dashboard pages."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

from dashboard.data_access import Source, current_source, load_mart

NAVY = "#1F3A5F"
SLATE = "#5B6B7F"
TEAL = "#3A8C8C"
LIGHT_SLATE = "#AEB8C4"
AMBER = "#C98A1B"
RED = "#B23A3A"
SERIES = [NAVY, TEAL, SLATE, "#7FA7A7", LIGHT_SLATE, "#2E5E8C"]
SEVERITY_COLORS = {"critical": RED, "high": AMBER, "medium": SLATE, "low": LIGHT_SLATE}

pio.templates["claimwatch"] = go.layout.Template(
    layout=go.Layout(
        colorway=SERIES,
        font={"family": "Inter, Helvetica, Arial, sans-serif", "color": "#1E293B", "size": 12},
        paper_bgcolor="white",
        plot_bgcolor="white",
        margin={"l": 10, "r": 10, "t": 40, "b": 10},
        xaxis={"gridcolor": "#EEF1F5", "linecolor": "#CBD3DC"},
        yaxis={"gridcolor": "#EEF1F5", "linecolor": "#CBD3DC"},
        legend={"orientation": "h", "y": -0.2},
    )
)
pio.templates.default = "claimwatch"


def page_setup(title: str) -> Source:
    st.markdown(
        """
        <style>
        div[data-testid="stMetric"] {background:#F3F5F8;border-radius:6px;padding:10px 14px;}
        div[data-testid="stMetricValue"] {color:#1F3A5F;}
        </style>
        """,
        unsafe_allow_html=True,
    )
    source = current_source()
    st.sidebar.markdown("**ClaimWatch**  \nClaims data quality and analytics")
    st.sidebar.caption(f"Data source: {source.label}")
    st.sidebar.caption("Synthetic data generated for demonstration. Not real insurance data.")
    st.title(title)
    return source


def load(name: str, source: Source) -> pd.DataFrame:
    try:
        return load_mart(name, source)
    except Exception as exc:  # surface setup problems in the UI instead of a stack trace
        st.error(f"Could not read {name}: {exc}")
        st.stop()


def money(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "n/a"
    sign, value = ("-" if value < 0 else ""), abs(value)
    if value >= 1_000_000:
        return f"{sign}${value / 1_000_000:,.1f}M"
    if value >= 1_000:
        return f"{sign}${value / 1_000:,.1f}K"
    return f"{sign}${value:,.0f}"


def kpi_filters(kpis: pd.DataFrame) -> pd.Series:
    """Sidebar product/state selectors that pick one row of mart_claims_kpi_summary."""
    products = ["ALL"] + sorted(kpis.loc[kpis.summary_level == "product", "product_code"].unique())
    product = st.sidebar.selectbox("Product", products, format_func=_label)
    states = ["ALL"]
    if product != "ALL":
        states += sorted(
            kpis.loc[
                (kpis.summary_level == "product_state") & (kpis.product_code == product),
                "state_code",
            ].unique()
        )
    state = st.sidebar.selectbox(
        "State", states, disabled=product == "ALL", help="Select a product to filter by state"
    )
    row = kpis[(kpis.product_code == product) & (kpis.state_code == state)]
    return row.iloc[0]


def _label(code: str) -> str:
    return {
        "ALL": "All products",
        "PERSONAL_AUTO": "Personal Auto",
        "HOMEOWNERS": "Homeowners",
    }.get(code, code)


def apply_segment(
    df: pd.DataFrame, selection: pd.Series, product_col="product_code", state_col="state_code"
):
    out = df
    if selection.product_code != "ALL":
        out = out[out[product_col] == selection.product_code]
    if selection.state_code != "ALL":
        out = out[out[state_col] == selection.state_code]
    return out
