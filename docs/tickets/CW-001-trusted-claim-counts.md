# CW-001: Trusted claim counts (simulated)

> Simulated ticket written for this portfolio project. Not from a real
> stakeholder.

* **Requester:** Claims operations
* **Type:** Reporting
* **Status:** Done

## Request

Open and closed claim counts differ between the weekly operations report and
the claims system extract. Some claims appear twice, and some have statuses
the report does not recognize. We need counts we can stand behind, and we
need to know which records were left out and why.

## Acceptance criteria

1. Each claim is counted once. When a claim is re-sent in a later extract, the
   earliest record is used and the duplicate is reported as an exception.
2. Claims with missing or invalid core attributes (policy, coverage, dates,
   status) are excluded from counts and listed with a reason.
3. Open, closed, and reopened counts, closure rate, and settlement time are
   available by product and state, with product and company totals that add
   up.
4. A monthly trend shows claims reported, claims closed, and open inventory.
5. The number of excluded claims is visible next to the counts.

## Delivered

| Criterion | Implementation |
|---|---|
| 1 | `int_claims_validated` ranks records per `claim_id` by extract time; DQ001 flags re-sent duplicates. `fct_claims` has `unique` on `claim_id`. |
| 2 | DQ003–DQ012 and DQ017 quarantine the record (`int_record_dispositions`); every exclusion is in `mart_claims_quality_exceptions`. |
| 3 | `mart_claims_kpi_summary` with `GROUP BY ROLLUP`; `assert_kpi_summary_reconciles_to_fct_claims` checks that the total row equals the facts. |
| 4 | `mart_claims_operations` (month × state × product). |
| 5 | Data Quality Monitoring page: quarantined record count; Claims Overview: claims on financial hold. |

## Definitions agreed

* "Open" means any status other than CLOSED at the as-of date.
* Settlement days run from the reported date to the *final* close; a reopened
  claim includes its reopen period. See `docs/business_metrics.md`.

## Out of scope

* Reconstructing month-by-month open inventory through close and reopen
  cycles; the trend uses the final close date.
