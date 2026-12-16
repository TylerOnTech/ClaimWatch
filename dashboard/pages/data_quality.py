"""Data Quality Monitoring."""

from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.components import (
    NAVY,
    RED,
    SEVERITY_COLORS,
    TEAL,
    load,
    page_setup,
)
from dashboard.data_access import evaluation_results

source = page_setup("Data Quality Monitoring")
trends = load("mart_claims_quality_trends", source)
rules = load("mart_claims_data_quality", source)

tables = sorted(trends.source_table.unique())
selected = st.sidebar.multiselect("Source tables", tables, default=tables)
trends = trends[trends.source_table.isin(selected)]

evaluated = int(trends.records_evaluated.sum())
defective = int(trends.defective_records.sum())
pass_rate = 1 - defective / evaluated if evaluated else 0.0

c = st.columns(3)
c[0].metric(
    "Record-level pass rate",
    f"{pass_rate:.2%}",
    help="1 - defective records / records evaluated. A record with several exceptions counts once.",
)
c[1].metric("Records evaluated", f"{evaluated:,}")
c[2].metric("Defective records", f"{defective:,}")
c = st.columns(3)
c[0].metric("Total exceptions", f"{int(trends.total_exceptions.sum()):,}")
c[1].metric("Critical exceptions", f"{int(trends.critical_exceptions.sum()):,}")
c[2].metric(
    "Quarantined records",
    f"{int(trends.quarantined_records.sum()):,}",
    help="Records with a critical or high exception; excluded from trusted reporting.",
)

left, right = st.columns(2)
severity = (
    trends[["critical_exceptions", "high_exceptions", "medium_exceptions", "low_exceptions"]]
    .sum()
    .rename(lambda s: s.replace("_exceptions", ""))
    .reset_index()
    .set_axis(["severity", "exceptions"], axis=1)
)
left.plotly_chart(
    px.bar(
        severity,
        x="severity",
        y="exceptions",
        color="severity",
        color_discrete_map=SEVERITY_COLORS,
        title="Exceptions by severity",
        labels={"severity": "", "exceptions": "Exceptions"},
    ),
    use_container_width=True,
)
by_table = trends.groupby("source_table", as_index=False)[
    ["total_exceptions", "excluded_dependent_records"]
].sum()
right.plotly_chart(
    px.bar(
        by_table,
        x="source_table",
        y="total_exceptions",
        title="Exceptions by source table",
        labels={"source_table": "", "total_exceptions": "Exceptions"},
    ),
    use_container_width=True,
)

rules = rules[rules.source_table.isin(selected)]
rules["label"] = rules.rule_id + " " + rules.rule_name
fig = px.bar(
    rules.sort_values("exception_count"),
    x="exception_count",
    y="label",
    color="severity",
    color_discrete_map=SEVERITY_COLORS,
    orientation="h",
    height=620,
    title="Exceptions by validation rule",
    labels={"exception_count": "Exceptions", "label": ""},
    hover_data=["rule_type", "exception_rate"],
)
st.plotly_chart(fig, use_container_width=True)

monthly = trends.groupby("batch_month", as_index=False)[
    ["records_evaluated", "defective_records", "total_exceptions"]
].sum()
monthly["pass_rate"] = 1 - monthly.defective_records / monthly.records_evaluated
fig = go.Figure()
fig.add_bar(
    x=monthly.batch_month,
    y=monthly.total_exceptions,
    name="Exceptions",
    marker_color=TEAL,
    yaxis="y",
)
fig.add_scatter(
    x=monthly.batch_month, y=monthly.pass_rate, name="Pass rate", line={"color": NAVY}, yaxis="y2"
)
fig.update_layout(
    title="Data quality by extract batch",
    yaxis={"title": "Exceptions"},
    yaxis2={"title": "Pass rate", "overlaying": "y", "side": "right", "tickformat": ".1%"},
)
st.plotly_chart(fig, use_container_width=True)

result = evaluation_results()
with st.expander("Detection accuracy against the synthetic defect manifest"):
    if result is None:
        st.write("No evaluation file found. Run `make evaluate` to produce one.")
    else:
        st.caption(
            "Ground truth comes from the defect injector, which shares its assumptions "
            "with the rules. These figures validate the pipeline on synthetic data; "
            "they are not an estimate of real-world accuracy."
        )
        c = st.columns(3)
        c[0].metric("Injected defects", f"{result['injected_defects']:,}")
        c[1].metric("Record-level precision", f"{result['record_precision']:.4f}")
        c[2].metric(
            "Record-level recall",
            f"{result['record_recall']:.4f}",
            delta=None if result["record_recall"] == 1 else "below 1.0",
            delta_color="inverse",
        )
        st.dataframe(result["by_defect_type"], use_container_width=True, hide_index=True)
        if result["false_positive_records"]:
            st.markdown(
                f"<span style='color:{RED}'>False positives present</span>", unsafe_allow_html=True
            )
