"""Claims Overview page."""

from __future__ import annotations

import plotly.express as px
import streamlit as st

from dashboard.components import apply_segment, kpi_filters, load, money, page_setup

source = page_setup("Claims Overview")
kpis = load("mart_claims_kpi_summary", source)
selection = kpi_filters(kpis)

c = st.columns(4)
c[0].metric("Total claims", f"{int(selection.total_claims):,}")
c[1].metric("Open claims", f"{int(selection.open_claims):,}")
c[2].metric("Closed claims", f"{int(selection.closed_claims):,}")
c[3].metric(
    "Avg settlement (days)",
    f"{selection.avg_settlement_days:,.1f}",
    help=(
        f"Median {selection.median_settlement_days:,.0f} days. "
        "Closed claims, report to final close."
    ),
)
c = st.columns(4)
c[0].metric("Net paid losses", money(selection.net_loss_paid))
c[1].metric("Outstanding case reserves", money(selection.outstanding_case_reserve))
c[2].metric(
    "Case-incurred losses",
    money(selection.case_incurred_loss),
    help="Net paid + outstanding case reserves. Excludes IBNR and expense.",
)
c[3].metric("Reopened claims", f"{int(selection.reopened_claims):,}")
if selection.claims_on_financial_hold:
    st.caption(
        f"{int(selection.claims_on_financial_hold):,} claims are on financial hold and "
        "excluded from financial totals until their quarantined transactions are corrected."
    )

ops = apply_segment(load("mart_claims_operations", source), selection)
monthly = (
    ops.groupby("calendar_month", as_index=False)[
        ["claims_reported", "claims_closed", "open_at_month_end"]
    ]
    .sum()
    .rename(
        columns={
            "claims_reported": "Reported",
            "claims_closed": "Closed",
            "open_at_month_end": "Open at month end",
        }
    )
)
fig = px.line(
    monthly.melt("calendar_month", var_name="measure", value_name="claims"),
    x="calendar_month",
    y="claims",
    color="measure",
    title="Claims by month",
    labels={"calendar_month": "", "claims": "Claims", "measure": ""},
)
st.plotly_chart(fig, use_container_width=True)

left, right = st.columns(2)
by_state = kpis[
    kpis.summary_level == ("product_state" if selection.product_code != "ALL" else "product")
]
if selection.product_code != "ALL":
    by_state = by_state[by_state.product_code == selection.product_code]
    fig = px.bar(
        by_state.sort_values("total_claims"),
        x="total_claims",
        y="state_code",
        orientation="h",
        title="Claims by state",
        labels={"total_claims": "Claims", "state_code": ""},
    )
else:
    states = (
        kpis[kpis.summary_level == "product_state"]
        .groupby("state_code", as_index=False)
        .total_claims.sum()
    )
    fig = px.bar(
        states.sort_values("total_claims"),
        x="total_claims",
        y="state_code",
        orientation="h",
        title="Claims by state",
        labels={"total_claims": "Claims", "state_code": ""},
    )
left.plotly_chart(fig, use_container_width=True)

products = kpis[kpis.summary_level == "product"]
fig = px.pie(
    products, names="product_code", values="total_claims", hole=0.55, title="Claims by product"
)
right.plotly_chart(fig, use_container_width=True)

overview = apply_segment(load("mart_claims_overview", source), selection)
left, right = st.columns(2)
cov = (
    overview.groupby("coverage_name", as_index=False)
    .claim_id.count()
    .rename(columns={"claim_id": "claims"})
)
left.plotly_chart(
    px.bar(
        cov.sort_values("claims"),
        x="claims",
        y="coverage_name",
        orientation="h",
        title="Claims by coverage",
        labels={"coverage_name": "", "claims": "Claims"},
    ),
    use_container_width=True,
)
cause = (
    overview.groupby("loss_cause", as_index=False)
    .claim_id.count()
    .rename(columns={"claim_id": "claims"})
)
right.plotly_chart(
    px.bar(
        cause.sort_values("claims"),
        x="claims",
        y="loss_cause",
        orientation="h",
        title="Claims by cause of loss",
        labels={"loss_cause": "", "claims": "Claims"},
    ),
    use_container_width=True,
)
