# Business metrics

Every metric on the dashboard is computed in dbt and read from a mart; the
dashboard does no business logic. Definitions below match the SQL, and the
model that owns each metric is named so a definition can be traced to code.

All metrics use **reportable claims** only: claims whose canonical record has
no critical or high data quality exception (see
[data quality rules](data_quality_rules.md)). Figures are as of the dbt
variable `as_of_date` (default `2025-12-31`, the end of the synthetic history).

## Claim counts and lifecycle

Owner: `mart_claims_kpi_summary` (from `fct_claims`)

| Metric | Definition |
|---|---|
| Total claims | Count of reportable claims. |
| Open claims | Claims whose status is not CLOSED at the as-of date (REPORTED, OPEN, IN_REVIEW, REOPENED). |
| Closed claims | Claims whose status is CLOSED at the as-of date. |
| Reopened claims | Claims whose status history has at least one REOPENED event directly after a CLOSED event, whatever their current status. |
| Closure rate | Closed claims / total claims, inception to date. |
| Average reporting lag (days) | Mean of `reported_date - loss_date`. |
| Average / median settlement days | Closed claims only: `closed_date - reported_date`, using the *final* closure. A reopened claim's settlement time therefore includes the reopen period. |
| Average open claim age (days) | Open claims only: `as_of_date - reported_date`. |

On BigQuery the median uses `APPROX_QUANTILES(x, 100)[OFFSET(50)]`, which is
approximate; on DuckDB it is exact. Small differences between engines are
expected.

## Monthly operations

Owner: `mart_claims_operations`, one row per month × state × product.

| Metric | Definition |
|---|---|
| Claims reported | Claims with `reported_date` in the month. |
| Claims closed | Claims whose final `closed_date` falls in the month. |
| Open at month start | Reported before the month and not closed before it. |
| Open at month end | Reported by month end and not closed by month end. |
| Monthly closure rate | Claims closed / (open at month start + claims reported). |

Open inventory is based on the final closure date. A claim that closed,
reopened, and closed again is treated as open throughout; intermediate
close-reopen cycles are not reconstructed month by month.

## Financial metrics

Owners: `int_claim_financials` (claim grain), `fct_claims`,
`mart_claims_kpi_summary`, `mart_claims_financials` (month grain).

Payments carry a `cost_category` of LOSS (indemnity, recoveries, and voids
of loss payments) or EXPENSE (adjusting expense, ALAE).

| Metric | Definition |
|---|---|
| Gross indemnity paid | Sum of INDEMNITY payments. |
| Recoveries | Sum of SUBROGATION_RECOVERY and SALVAGE_RECOVERY (negative amounts). |
| Loss payments voided | Sum of VOID payments in the LOSS category (negative amounts). |
| **Net loss paid** | Sum of all LOSS-category payments = gross indemnity + recoveries + loss voids. |
| Net expense paid (ALAE) | Sum of all EXPENSE-category payments, including expense voids. Reported separately; not part of loss metrics. |
| **Outstanding case reserve** | Sum of all valid reserve changes on the claim (the ledger balance). Zero for closed claims. |
| **Case-incurred loss** | Net loss paid + outstanding case reserve. |
| Average claim severity | Case-incurred loss / number of claims with case-incurred loss > 0. |
| Average paid claim | Net loss paid / number of claims with net loss paid > 0. |
| Net loss paid ITD | `mart_claims_financials`: cumulative net loss paid through the end of each month. |
| Case incurred ITD | `mart_claims_financials`: net loss paid ITD + outstanding case reserve at month end. |

**What case-incurred loss excludes.** It contains no IBNR (incurred but not
reported) reserve and no expense. It is the paid-plus-case figure a claims
department reports, not an actuarial ultimate loss estimate, and should not be
read as one. No premium is linked to losses, so ClaimWatch reports no loss
ratio.

**Financial hold.** A claim with a quarantined financial transaction is on
financial hold: it still counts in claim counts and lifecycle metrics, but its
financial fields are null and its transactions are withheld from the facts.
Financial totals therefore exclude held claims entirely rather than including
a partial ledger. The dashboard shows how many claims are held.

**Avoiding double counting.** Payments and reserve transactions are each
aggregated to claim grain (or month grain) before they are joined. Joining the
two transaction tables at transaction grain would multiply each claim's
payments by its reserve rows. Singular tests reconcile the claim-level totals
to the transaction facts (`assert_claim_financials_reconcile_to_transactions`)
and the KPI summary to `fct_claims` (`assert_kpi_summary_reconciles_to_fct_claims`).
See [ADR 0004](decisions/0004-aggregate-before-joining-transactions.md) and the
[code review example](code_review.md).

## Adjuster metrics

Owner: `mart_adjuster_performance`, one row per adjuster.

| Metric | Definition |
|---|---|
| Assigned claims | Reportable claims assigned to the adjuster. |
| Open / closed / reopened claims | As above, restricted to the adjuster's claims. |
| Closure rate | Closed / assigned. |
| Settlement and open age | As above, restricted to the adjuster's claims. |
| Net loss paid, outstanding reserve, case-incurred | As above, excluding claims on financial hold. |

Workload metrics only: they are not risk-adjusted. Liability adjusters settle
more slowly than physical damage adjusters by design of the data, so raw
comparisons across teams are misleading.

## Data quality metrics

Owners: `mart_claims_quality_trends` (batch × table),
`mart_claims_data_quality` (rule), `mart_claims_quality_exceptions`
(exception).

| Metric | Definition |
|---|---|
| Records evaluated | Extracted claim, payment, and reserve records. |
| Total exceptions | Rule violations. A record that breaks three rules contributes three. |
| Defective records | Records with at least one exception of any severity. Counted once per record. |
| Record-level pass rate | 1 − defective records / records evaluated. |
| Quarantined records | Records with a critical or high exception. |
| Excluded dependent records | Valid transactions withheld because their claim is quarantined or on financial hold. |
| Exception rate (per rule) | Exceptions for the rule / records evaluated in the rule's source table. |

Exception counts add across rules; defective-record counts do not, because one
record can break several rules. The pass rate must be recomputed from summed
counts when rolling up batches or tables, never averaged.

## Reference values (full synthetic profile)

From `make demo PROFILE=full`, all products and states. These describe the
synthetic data only.

| Metric | Value |
|---|---:|
| Reportable claims | 24,375 |
| Open / closed | 2,022 / 22,353 |
| Reopened claims | 1,234 |
| Closure rate | 0.917 |
| Average / median settlement days | 71.8 / 40 |
| Claims on financial hold | 475 |
| Net loss paid | $241,601,355.92 |
| Outstanding case reserve | $30,945,031.95 |
| Case-incurred loss | $272,546,387.87 |
| Net expense paid (ALAE) | $25,381,070.34 |
| Records evaluated | 132,286 |
| Defective records | 1,795 |
| Record-level pass rate | 98.64% |
