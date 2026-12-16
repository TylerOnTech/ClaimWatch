# CW-002: Paid and incurred losses by state, product, and coverage (simulated)

> Simulated ticket written for this portfolio project. Not from a real
> stakeholder.

* **Requester:** Claims finance
* **Type:** Reporting, reconciliation
* **Status:** Done

## Request

We need monthly paid losses, outstanding case reserves, and case-incurred
losses by state, product, and coverage, with inception-to-date positions.
Totals must tie to the payment and reserve ledgers. A prior report
overstated paid losses after a join change, and we found out from the
general ledger, not from the report.

## Acceptance criteria

1. Net loss paid = indemnity + recoveries + voids of loss payments. Expense
   (ALAE) is shown separately and not mixed into loss.
2. Recoveries and voids are negative amounts and reduce paid. A negative
   amount is not by itself an error.
3. Case-incurred = net loss paid + outstanding case reserve. The report says
   it excludes IBNR.
4. Claim-level and monthly totals reconcile exactly to the transaction
   ledgers, and a failed reconciliation stops the build.
5. Transactions known to be wrong do not reach the totals, and the report
   shows how many claims are affected.

## Delivered

| Criterion | Implementation |
|---|---|
| 1, 3 | `int_claim_financials` (claim grain) and `mart_claims_financials` (month grain); definitions in `docs/business_metrics.md`. |
| 2 | DQ013 sign rules in `int_claim_payment_reconciliation`; the `expression_is_true` test on `fct_claim_payments` enforces signs by payment type. |
| 4 | `assert_claim_financials_reconcile_to_transactions`, `sum_matches` tests on the financial mart, and fixed-precision money (ADR 0006). |
| 5 | Financial hold (ADR 0003): claims with a quarantined transaction report null financials, and the dashboard shows the held-claim count. |

## Notes

* Transactions are aggregated to claim or month grain before joining (ADR
  0004). `docs/code_review.md` measures what the fan-out join would have
  reported.
* No premium is linked to claims, so loss ratios are out of scope.
