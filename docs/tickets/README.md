# Stakeholder tickets (simulated)

These tickets are **simulated**. They were written for this portfolio project
to show how requirements were turned into models, tests, and dashboard views.
They do not come from a real insurer, team, or person, and the requesters are
roles, not people.

| Ticket | Requester (role) | Request | Delivered by |
|---|---|---|---|
| [CW-001](CW-001-trusted-claim-counts.md) | Claims operations | Claim counts that agree across reports, with defects visible instead of hidden | Dispositions, `fct_claims`, `mart_claims_kpi_summary`, `mart_claims_operations` |
| [CW-002](CW-002-paid-and-incurred-by-state.md) | Claims finance | Monthly paid, reserve, and case-incurred by state, product, and coverage that reconcile to transactions | `int_claim_financials`, `mart_claims_financials`, reconciliation tests |
| [CW-003](CW-003-exception-workqueue.md) | Data governance | A searchable exception list with recommended actions, CSV export, and trends by extract batch | Rule catalog, `mart_claims_quality_exceptions`, `mart_claims_quality_trends`, dashboard |
