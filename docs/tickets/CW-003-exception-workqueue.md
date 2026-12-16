# CW-003: Data quality exception work queue (simulated)

> Simulated ticket written for this portfolio project. Not from a real
> stakeholder.

* **Requester:** Data governance
* **Type:** Data quality
* **Status:** Done

## Request

We need a single list of data quality exceptions that data stewards can work
through: what failed, on which record, what was expected, how serious it is,
and what to do about it. We also want to see whether each extract batch is
getting better or worse.

## Acceptance criteria

1. Every rule has an ID, name, category, severity, expected condition, and
   recommended action, and the rule list is published.
2. Every exception carries the rule, the source table and record ID, the
   claim and policy where known, the observed value, and the extract batch.
3. Stewards can filter by severity, rule, table, and batch, search by claim or
   policy, and export to CSV.
4. Quality trends by batch use record-level counts, so a record that breaks
   three rules is one defective record, not three.
5. Statistical outliers (late reports, unusually large payments) are flagged
   for review but are not treated as errors and do not remove data.

## Delivered

| Criterion | Implementation |
|---|---|
| 1 | `dq_rules()` macro rendered as `dq_rule_catalog`; documented in `docs/data_quality_rules.md`. |
| 2 | `mart_claims_quality_exceptions`. |
| 3 | Exception Explorer dashboard page with CSV download. |
| 4 | `mart_claims_quality_trends` (`defective_records`, `record_pass_rate`); `assert_defective_records_counted_once`. |
| 5 | DQ021 and DQ022 are `anomaly` rules with severity `low`: warnings only. |

## Follow-ups not done

* Assignment and resolution tracking for exceptions (needs a write-back
  store; the dashboard is read-only).
* Alerting when a batch's pass rate drops.
