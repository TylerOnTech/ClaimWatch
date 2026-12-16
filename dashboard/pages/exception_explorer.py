"""Exception Explorer: search, filter, and export detected exceptions."""

from __future__ import annotations

import streamlit as st

from dashboard.components import load, page_setup

source = page_setup("Exception Explorer")
exceptions = load("mart_claims_quality_exceptions", source)

severity_order = ["critical", "high", "medium", "low"]
f = st.columns(4)
severities = f[0].multiselect("Severity", severity_order, default=severity_order)
rules = f[1].multiselect("Rule", sorted(exceptions.rule_id + " " + exceptions.rule_name))
tables = f[2].multiselect("Source table", sorted(exceptions.source_table.unique()))
batches = sorted(exceptions.batch_id.dropna().unique())
batch_range = (
    f[3].select_slider("Batch", options=batches, value=(batches[0], batches[-1]))
    if batches
    else None
)
search = st.text_input("Search claim, policy, record, or description")

view = exceptions[exceptions.severity.isin(severities)]
if rules:
    view = view[(view.rule_id + " " + view.rule_name).isin(rules)]
if tables:
    view = view[view.source_table.isin(tables)]
if batch_range:
    view = view[(view.batch_id >= batch_range[0]) & (view.batch_id <= batch_range[1])]
if search:
    needle = search.strip().lower()
    haystack = (
        view.claim_id.fillna("")
        + " "
        + view.policy_id.fillna("")
        + " "
        + view.source_record_id
        + " "
        + view.natural_key.fillna("")
        + " "
        + view.exception_description.fillna("")
    ).str.lower()
    view = view[haystack.str.contains(needle, regex=False)]

columns = [
    "severity",
    "rule_id",
    "rule_name",
    "source_table",
    "claim_id",
    "policy_id",
    "natural_key",
    "exception_description",
    "recommended_action",
    "record_disposition",
    "batch_id",
    "source_record_id",
]
view = view.sort_values(["severity_rank", "rule_id", "batch_id"])
st.caption(f"{len(view):,} of {len(exceptions):,} exceptions")
st.dataframe(view[columns], use_container_width=True, hide_index=True, height=560)
st.download_button(
    "Download CSV",
    view[columns + ["observed_value", "expected_condition", "detected_at"]].to_csv(index=False),
    file_name="claimwatch_exceptions.csv",
    mime="text/csv",
)
