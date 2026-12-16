# ADR 0004: Aggregate transactions to claim grain before joining

* Status: Accepted
* Date: 2026-12-16

## Context

Claims have many payments and many reserve transactions. Joining both
transaction tables to claims at transaction grain multiplies the rows, so
paid and reserve totals are overstated while the output still has one row per
claim. On this project's full synthetic dataset that pattern overstates net
loss paid 2.39× (see `docs/code_review.md`).

## Decision

* Payments and reserve transactions are each aggregated to claim grain in
  `int_claim_financials` before being joined to claims. Month-grain marts
  aggregate each table to month grain separately before joining.
* No model joins two one-to-many transaction tables to the same parent at
  transaction grain.

## Consequences

* Reconciliation tests enforce the rule:
  `assert_claim_financials_reconcile_to_transactions` (claim totals equal
  transaction sums), `sum_matches` on `mart_claims_financials`, and
  `assert_kpi_summary_reconciles_to_fct_claims`.
* Claim-level financials are computed once and reused by facts and marts, so
  definitions cannot drift between reports.
