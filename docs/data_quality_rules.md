# Data quality rules

ClaimWatch evaluates 25 rules against every extracted claim, payment, and
reserve transaction record. The rules are defined once, in the `dq_rules()`
macro (`dbt_claimwatch/macros/dq_rules.sql`). That definition drives three
things:

* the violation log, `int_claim_data_quality_violations`, which is generated
  from the catalog by `dq_violations_union()`;
* the published catalog, `dq_rule_catalog`, which stakeholders and the
  dashboard read;
* the test `assert_every_catalog_rule_is_evaluated`, which fails if a catalog
  rule is missing from `mart_claims_data_quality` or an exception references a
  rule that is not in the catalog.

A new rule therefore needs one catalog entry and one boolean flag column in the
validation model. No union branch is written by hand. A catalog entry whose
flag column does not exist fails at build time, because the generated union
selects that column.

## How a rule is evaluated

Each rule names a validation model and a boolean flag column in it:

| Validation model | Grain | Rules |
|---|---|---|
| `int_claims_validated` | extracted claim record | DQ001, DQ003–DQ012, DQ017, DQ019–DQ021, DQ024 |
| `int_claim_payment_reconciliation` | extracted payment record | DQ002, DQ013, DQ014, DQ018, DQ022 |
| `int_claim_reserve_balances` | extracted reserve transaction record | DQ015, DQ016, DQ023, DQ025 |

Every record whose flag is true produces one row in the violation log, carrying
the rule metadata, the observed value, the expected condition, the batch, and
the source record ID. A record can break several rules and gets one row per
rule.

## Severity and disposition

| Severity | Effect on the record | Rules |
|---|---|---|
| critical | quarantined: excluded from facts and marts | DQ001, DQ002, DQ003, DQ005, DQ008, DQ013, DQ014, DQ015, DQ025 |
| high | quarantined | DQ004, DQ006, DQ007, DQ009, DQ010, DQ011, DQ012, DQ016, DQ017, DQ018, DQ023 |
| medium | warning: reported, counted in `data_quality_warning_count` | DQ019, DQ020, DQ024 |
| low | warning | DQ021, DQ022 |

The quarantine threshold is the dbt variable `quarantine_severities`
(default `[critical, high]`). `int_record_dispositions` assigns each evaluated
record exactly one `reporting_status`:

| reporting_status | Meaning |
|---|---|
| `quarantined` | the record has at least one critical or high exception |
| `excluded_parent_claim` | a payment or reserve transaction whose claim is quarantined or does not exist |
| `excluded_financial_hold` | a valid transaction on a claim that has another quarantined transaction (see below) |
| `warning` | only medium or low exceptions; the record is reported |
| `clean` | no exceptions |

**Financial hold.** When a claim has a transaction quarantined by a
non-uniqueness rule (an invalid payment, an overdrawn reserve, a limit breach),
the claim's ledger cannot be reconciled until that transaction is corrected.
The claim stays in `fct_claims` for operational reporting, but its financial
measures are null and its other transactions are withheld from the
transaction facts, so no partial ledger reaches a financial total. Re-sent
duplicates (DQ002, DQ025) do not trigger a hold: the first-seen copy is used
and the re-sent copy is quarantined. See
[ADR 0003](decisions/0003-quarantine-instead-of-silent-filtering.md).

## Rule catalog

| Rule | Name | Category | Severity | Type | Source table | Expected condition | Recommended action |
|---|---|---|---|---|---|---|---|
| DQ001 | Duplicate claim identifier | uniqueness | critical | deterministic | raw_claims | claim_id appears on exactly one extracted claim record; the earliest extract is authoritative | Confirm the earliest record is authoritative and suppress the re-sent record at the source extract |
| DQ002 | Duplicate payment identifier | uniqueness | critical | deterministic | raw_claim_payments | payment_id appears on exactly one extracted payment record | Verify with Payments that the transaction was issued once; void any second disbursement |
| DQ003 | Missing policy reference | completeness | critical | deterministic | raw_claims | Every claim references the policy term it was filed under | Return to claims intake to attach the policy of record |
| DQ004 | Missing required claim attribute | completeness | high | deterministic | raw_claims | claim_id, coverage_id, loss_cause, loss_date, reported_date and claim_status are populated | Complete the missing attributes in the claims management system |
| DQ005 | Policy not found | referential_integrity | critical | deterministic | raw_claims | policy_id exists in the policy administration extract | Correct the policy reference or investigate a missing policy extract |
| DQ006 | Adjuster not found | referential_integrity | high | deterministic | raw_claims | adjuster_id exists in the adjuster management extract | Reassign the claim to an active adjuster |
| DQ007 | Invalid coverage reference | referential_integrity | high | deterministic | raw_claims | coverage_id exists and belongs to the policy referenced by the claim | Correct the coverage selected on the claim |
| DQ008 | Loss date outside policy period | consistency | critical | deterministic | raw_claims | policy effective_date <= loss_date < policy expiration_date | Coverage verification: confirm the date of loss and the policy term before further payment |
| DQ009 | Claim reported before loss | consistency | high | deterministic | raw_claims | reported_date >= loss_date | Correct the loss date or the report date |
| DQ010 | Claim closed before reported | consistency | high | deterministic | raw_claims | closed_date >= reported_date | Correct the closure date in the claims system |
| DQ011 | Invalid claim status | validity | high | deterministic | raw_claims | claim_status in REPORTED, OPEN, IN_REVIEW, CLOSED, REOPENED | Map the source status to a supported lifecycle status |
| DQ012 | Loss cause incompatible with coverage | consistency | high | deterministic | raw_claims | The loss cause can be paid under the claimed coverage (ref_loss_cause_coverage) | Review the coverage selection with the handling adjuster |
| DQ013 | Invalid payment amount or type | financial_integrity | critical | deterministic | raw_claim_payments | INDEMNITY and EXPENSE > 0; recoveries < 0; VOID < 0 and reverses an earlier payment on the same claim | Correct the transaction in the payment system before it is used in financial reporting |
| DQ014 | Orphaned claim payment | referential_integrity | critical | deterministic | raw_claim_payments | The payment claim_id exists in the claims extract | Identify the intended claim; treat as a possible misapplied payment |
| DQ015 | Orphaned reserve transaction | referential_integrity | critical | deterministic | raw_claim_reserve_transactions | The reserve transaction claim_id exists in the claims extract | Identify the intended claim and repost the reserve change |
| DQ016 | Negative case reserve balance | financial_integrity | high | deterministic | raw_claim_reserve_transactions | The running case reserve balance never falls below zero | Reserve review: correct the reserve change that overdrew the balance |
| DQ017 | Inconsistent closure information | consistency | high | deterministic | raw_claims | CLOSED claims have a closed_date and open claims do not | Correct the claim status or the closure date |
| DQ018 | Payments exceed coverage limit | financial_integrity | high | deterministic | raw_claim_payments | Cumulative net loss payments on a claim do not exceed the modeled per-occurrence coverage limit | Escalate to claims leadership to confirm the limit, any stacking, or an excess layer |
| DQ019 | Open claim without adjuster | completeness | medium | deterministic | raw_claims | Claims in OPEN, IN_REVIEW or REOPENED status have an assigned adjuster | Assign an adjuster |
| DQ020 | Closed claim with outstanding reserve | financial_integrity | medium | deterministic | raw_claims | Closed claims carry a zero case reserve | Release the remaining reserve or reopen the claim |
| DQ021 | Late reported claim | timeliness | low | anomaly | raw_claims | Reporting lag is within the late-notice review threshold | Review late-notice handling; this flag is not a determination of fraud |
| DQ022 | Unusually large indemnity payment | financial_integrity | low | anomaly | raw_claim_payments | Indemnity payment within the configured number of standard deviations of the coverage mean | Secondary review of the payment; large payments are often legitimate |
| DQ023 | Invalid reserve transaction | validity | high | deterministic | raw_claim_reserve_transactions | INITIAL, INCREASE and REOPEN > 0; DECREASE < 0; CLOSE <= 0 | Correct the reserve transaction type or amount |
| DQ024 | Claim status disagrees with status history | consistency | medium | deterministic | raw_claims | The claim header status equals the latest status history event | Resynchronize the claim header with the status history |
| DQ025 | Duplicate reserve transaction identifier | uniqueness | critical | deterministic | raw_claim_reserve_transactions | reserve_transaction_id appears on exactly one extracted record | Suppress the re-sent reserve transaction at the source extract |

## Rule notes

**Sign conventions (DQ013).** Negative amounts are not errors by themselves.
Subrogation and salvage recoveries are negative loss amounts, and a void is a
negative amount that must reverse an earlier payment on the same claim, dated
on or after the original, for no more than the original amount. DQ013 flags a
zero or negative disbursement, a positive recovery, an unknown payment type,
and a void without a matching original. `int_claim_payment_reconciliation`
records which of these applied in `invalid_payment_reason`.

**Limits (DQ018).** The rule compares cumulative net loss paid against the
coverage's per-occurrence limit and flags the payment that crosses it.
Collision and comprehensive have no modeled limit (`has_modeled_limit =
false`); they settle at actual cash value and are not evaluated. Real limits
can be stacked or sit under an excess layer, so the recommended action is an
escalation, not an automatic correction.

**Reserve balance (DQ016).** The running balance is a window sum over the
reserve ledger ordered by `transaction_ts`, then `reserve_transaction_id`. The
rule flags the transaction that takes the balance from zero or above to below
zero, not every later transaction, so one bad entry produces one exception.

**Cause and coverage (DQ012).** `ref_loss_cause_coverage` is a deliberately
simplified compatibility table, for example HAIL under COLL is incompatible
(hail is a comprehensive peril). It is a modeling assumption, not a statement
about any carrier's policy forms.

**Anomaly rules (DQ021, DQ022).** These are informational and never quarantine
a record. DQ021 flags reporting lags above `late_report_threshold_days` (365).
DQ022 flags indemnity payments more than `payment_anomaly_stddevs` (4)
standard deviations above the mean for the coverage. Neither is a fraud
determination. Large and late claims are often legitimate.

## Results on the full synthetic dataset

From the `full` profile build (`make demo PROFILE=full`, 25,075 extracted
claim records, 51,720 payment records, and 55,491 reserve records):

| Rule | Exceptions | Rule | Exceptions |
|---|---:|---|---:|
| DQ001 | 75 | DQ014 | 103 |
| DQ002 | 206 | DQ015 | 166 |
| DQ003 | 50 | DQ016 | 166 |
| DQ004 | 75 | DQ017 | 50 |
| DQ005 | 50 | DQ018 | 103 |
| DQ006 | 50 | DQ019 | 0 |
| DQ007 | 50 | DQ020 | 0 |
| DQ008 | 75 | DQ021 | 31 |
| DQ009 | 75 | DQ022 | 208 |
| DQ010 | 50 | DQ023 | 0 |
| DQ011 | 50 | DQ024 | 0 |
| DQ012 | 50 | DQ025 | 0 |
| DQ013 | 206 | **Total** | **1,889** |

DQ019, DQ020, DQ023, DQ024, and DQ025 have no corresponding injected defect
and find nothing in the generated data. They guard against defect classes the
generator does not currently produce. Their zero counts show the clean
baseline does not trip them. They do not show that the rules work; the dbt
unit tests do that.

The 18 deterministic rules that have an injected counterpart detected all
1,650 injected defects with no false positives. See
[detection evaluation](#detection-evaluation) for what that does and does not
show.

## Detection evaluation

`scripts/evaluate_detection.py` (`make evaluate`) compares the exceptions in
`mart_claims_quality_exceptions` with the defect manifest written by the
injector. The dbt models never read the manifest.

* **Recall by defect type**: an injected defect counts as detected only when
  the *expected* rule flags the injected record. A different rule firing on
  the same record does not count.
* **Record-level precision**: of the records flagged by any deterministic rule,
  the share that were injected.
* **Anomaly rules** are reported as counts only, because there is no ground
  truth for them.

CI fails if recall falls below 0.99 (`--min-recall`).

The injector and the rules were written by the same author from the same
definitions, so perfect scores show that the rules implement the definitions
and that the pipeline neither drops nor double-counts records. They are not
evidence of how the rules would perform on real data, where defects are
messier and the definitions themselves are open to dispute.
