"""Claims Financials."""

from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.components import (
    NAVY,
    SLATE,
    TEAL,
    apply_segment,
    kpi_filters,
    load,
    money,
    page_setup,
)

source = page_setup("Claims Financials")
kpis = load("mart_claims_kpi_summary", source)
selection = kpi_filters(kpis)

c = st.columns(4)
c[0].metric(
    "Net paid losses",
    money(selection.net_loss_paid),
    help="Indemnity less recoveries and voids. Expense (ALAE) reported separately.",
)
c[1].metric("Outstanding case reserves", money(selection.outstanding_case_reserve))
c[2].metric("Case-incurred losses", money(selection.case_incurred_loss))
c[3].metric(
    "Average claim severity",
    money(selection.avg_case_incurred_severity),
    help="Case-incurred loss / claims with case-incurred loss > 0.",
)
c = st.columns(4)
c[0].metric("Average paid claim", money(selection.avg_paid_claim_amount))
c[1].metric("Gross indemnity paid", money(selection.gross_indemnity_paid))
c[2].metric("Recoveries", money(selection.recoveries_received))
c[3].metric("Expense paid (ALAE)", money(selection.net_expense_paid))

fin = apply_segment(load("mart_claims_financials", source), selection)
monthly = fin.groupby("calendar_month", as_index=False)[
    ["net_loss_paid", "net_expense_paid", "outstanding_case_reserve", "case_incurred_loss_itd"]
].sum()
fig = go.Figure()
fig.add_bar(
    x=monthly.calendar_month,
    y=monthly.net_loss_paid,
    name="Net loss paid (month)",
    marker_color=TEAL,
)
fig.add_scatter(
    x=monthly.calendar_month,
    y=monthly.outstanding_case_reserve,
    name="Outstanding reserve",
    line={"color": SLATE},
    yaxis="y2",
)
fig.add_scatter(
    x=monthly.calendar_month,
    y=monthly.case_incurred_loss_itd,
    name="Case incurred (ITD)",
    line={"color": NAVY},
    yaxis="y2",
)
fig.update_layout(
    title="Monthly loss payments and month-end positions",
    yaxis={"title": "Paid in month"},
    yaxis2={"title": "Month-end position", "overlaying": "y", "side": "right"},
)
st.plotly_chart(fig, use_container_width=True)

left, right = st.columns(2)
by_product = fin.groupby("product_code", as_index=False).net_loss_paid.sum()
left.plotly_chart(
    px.bar(
        by_product,
        x="product_code",
        y="net_loss_paid",
        title="Net loss paid by product",
        labels={"product_code": "", "net_loss_paid": "Net loss paid"},
    ),
    use_container_width=True,
)
by_state = (
    fin.groupby("state_code", as_index=False).net_loss_paid.sum().sort_values("net_loss_paid")
)
right.plotly_chart(
    px.bar(
        by_state,
        x="net_loss_paid",
        y="state_code",
        orientation="h",
        title="Net loss paid by state",
        labels={"state_code": "", "net_loss_paid": "Net loss paid"},
    ),
    use_container_width=True,
)

by_cov = (
    fin.groupby("coverage_code", as_index=False).net_loss_paid.sum().sort_values("net_loss_paid")
)
st.plotly_chart(
    px.bar(
        by_cov,
        x="net_loss_paid",
        y="coverage_code",
        orientation="h",
        title="Net loss paid by coverage",
        labels={"coverage_code": "", "net_loss_paid": "Net loss paid"},
    ),
    use_container_width=True,
)
