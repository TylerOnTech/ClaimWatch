{#
  Data quality rule catalog: the single definition of every rule.

  Each rule points at an intermediate validation model and a boolean flag
  column on it. The flag logic lives in that model; this catalog adds the
  rule metadata (category, severity, expected condition, recommended action)
  and the expression used to report the observed value.

  rule_type:
    deterministic  - a business-rule violation that is unambiguous given the data
    anomaly        - statistically unusual or policy-sensitive; requires human
                     review and is never treated as evidence of fraud

  Text values must not contain single quotes (they are emitted as SQL literals
  and quote escaping differs between BigQuery and DuckDB).
#}
{% macro dq_rules() %}
{% set rules = [
    {
        "rule_id": "DQ001", "rule_name": "Duplicate claim identifier",
        "rule_category": "uniqueness", "severity": "critical", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_duplicate_claim_record",
        "observed": "claim_id",
        "expected_condition": "claim_id appears on exactly one extracted claim record; the earliest extract is authoritative",
        "recommended_action": "Confirm the earliest record is authoritative and suppress the re-sent record at the source extract",
    },
    {
        "rule_id": "DQ002", "rule_name": "Duplicate payment identifier",
        "rule_category": "uniqueness", "severity": "critical", "rule_type": "deterministic",
        "source_table": "raw_claim_payments", "model": "int_claim_payment_reconciliation", "flag": "is_duplicate_payment_record",
        "observed": "payment_id",
        "expected_condition": "payment_id appears on exactly one extracted payment record",
        "recommended_action": "Verify with Payments that the transaction was issued once; void any second disbursement",
    },
    {
        "rule_id": "DQ003", "rule_name": "Missing policy reference",
        "rule_category": "completeness", "severity": "critical", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_missing_policy_reference",
        "observed": "'policy_id is null'",
        "expected_condition": "Every claim references the policy term it was filed under",
        "recommended_action": "Return to claims intake to attach the policy of record",
    },
    {
        "rule_id": "DQ004", "rule_name": "Missing required claim attribute",
        "rule_category": "completeness", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_missing_required_attribute",
        "observed": "missing_required_attributes",
        "expected_condition": "claim_id, coverage_id, loss_cause, loss_date, reported_date and claim_status are populated",
        "recommended_action": "Complete the missing attributes in the claims management system",
    },
    {
        "rule_id": "DQ005", "rule_name": "Policy not found",
        "rule_category": "referential_integrity", "severity": "critical", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_policy_not_found",
        "observed": "policy_id",
        "expected_condition": "policy_id exists in the policy administration extract",
        "recommended_action": "Correct the policy reference or investigate a missing policy extract",
    },
    {
        "rule_id": "DQ006", "rule_name": "Adjuster not found",
        "rule_category": "referential_integrity", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_adjuster_not_found",
        "observed": "adjuster_id",
        "expected_condition": "adjuster_id exists in the adjuster management extract",
        "recommended_action": "Reassign the claim to an active adjuster",
    },
    {
        "rule_id": "DQ007", "rule_name": "Invalid coverage reference",
        "rule_category": "referential_integrity", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_invalid_coverage_reference",
        "observed": "coverage_id",
        "expected_condition": "coverage_id exists and belongs to the policy referenced by the claim",
        "recommended_action": "Correct the coverage selected on the claim",
    },
    {
        "rule_id": "DQ008", "rule_name": "Loss date outside policy period",
        "rule_category": "consistency", "severity": "critical", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_loss_outside_policy_period",
        "observed": "concat('loss ', cast(loss_date as string), ' term ', cast(policy_effective_date as string), ' to ', cast(policy_expiration_date as string))",
        "expected_condition": "policy effective_date <= loss_date < policy expiration_date",
        "recommended_action": "Coverage verification: confirm the date of loss and the policy term before further payment",
    },
    {
        "rule_id": "DQ009", "rule_name": "Claim reported before loss",
        "rule_category": "consistency", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_reported_before_loss",
        "observed": "concat('reported ', cast(reported_date as string), ' loss ', cast(loss_date as string))",
        "expected_condition": "reported_date >= loss_date",
        "recommended_action": "Correct the loss date or the report date",
    },
    {
        "rule_id": "DQ010", "rule_name": "Claim closed before reported",
        "rule_category": "consistency", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_closed_before_reported",
        "observed": "concat('closed ', cast(closed_date as string), ' reported ', cast(reported_date as string))",
        "expected_condition": "closed_date >= reported_date",
        "recommended_action": "Correct the closure date in the claims system",
    },
    {
        "rule_id": "DQ011", "rule_name": "Invalid claim status",
        "rule_category": "validity", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_invalid_claim_status",
        "observed": "claim_status",
        "expected_condition": "claim_status in REPORTED, OPEN, IN_REVIEW, CLOSED, REOPENED",
        "recommended_action": "Map the source status to a supported lifecycle status",
    },
    {
        "rule_id": "DQ012", "rule_name": "Loss cause incompatible with coverage",
        "rule_category": "consistency", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_incompatible_loss_cause",
        "observed": "concat(loss_cause, ' under ', coverage_code)",
        "expected_condition": "The loss cause can be paid under the claimed coverage (ref_loss_cause_coverage)",
        "recommended_action": "Review the coverage selection with the handling adjuster",
    },
    {
        "rule_id": "DQ013", "rule_name": "Invalid payment amount or type",
        "rule_category": "financial_integrity", "severity": "critical", "rule_type": "deterministic",
        "source_table": "raw_claim_payments", "model": "int_claim_payment_reconciliation", "flag": "is_invalid_payment",
        "observed": "concat(coalesce(payment_type, 'null'), ' ', coalesce(cast(amount as string), 'null'), ': ', invalid_payment_reason)",
        "expected_condition": "INDEMNITY and EXPENSE > 0; recoveries < 0; VOID < 0 and reverses an earlier payment on the same claim",
        "recommended_action": "Correct the transaction in the payment system before it is used in financial reporting",
    },
    {
        "rule_id": "DQ014", "rule_name": "Orphaned claim payment",
        "rule_category": "referential_integrity", "severity": "critical", "rule_type": "deterministic",
        "source_table": "raw_claim_payments", "model": "int_claim_payment_reconciliation", "flag": "is_orphaned_payment",
        "observed": "claim_id",
        "expected_condition": "The payment claim_id exists in the claims extract",
        "recommended_action": "Identify the intended claim; treat as a possible misapplied payment",
    },
    {
        "rule_id": "DQ015", "rule_name": "Orphaned reserve transaction",
        "rule_category": "referential_integrity", "severity": "critical", "rule_type": "deterministic",
        "source_table": "raw_claim_reserve_transactions", "model": "int_claim_reserve_balances", "flag": "is_orphaned_reserve_transaction",
        "observed": "claim_id",
        "expected_condition": "The reserve transaction claim_id exists in the claims extract",
        "recommended_action": "Identify the intended claim and repost the reserve change",
    },
    {
        "rule_id": "DQ016", "rule_name": "Negative case reserve balance",
        "rule_category": "financial_integrity", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claim_reserve_transactions", "model": "int_claim_reserve_balances", "flag": "is_negative_balance_transition",
        "observed": "concat('balance ', cast(prior_reserve_balance as string), ' -> ', cast(running_reserve_balance as string))",
        "expected_condition": "The running case reserve balance never falls below zero",
        "recommended_action": "Reserve review: correct the reserve change that overdrew the balance",
    },
    {
        "rule_id": "DQ017", "rule_name": "Inconsistent closure information",
        "rule_category": "consistency", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_closure_inconsistent",
        "observed": "concat(claim_status, ' with closed_date ', coalesce(cast(closed_date as string), 'null'))",
        "expected_condition": "CLOSED claims have a closed_date and open claims do not",
        "recommended_action": "Correct the claim status or the closure date",
    },
    {
        "rule_id": "DQ018", "rule_name": "Payments exceed coverage limit",
        "rule_category": "financial_integrity", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claim_payments", "model": "int_claim_payment_reconciliation", "flag": "is_coverage_limit_exceeded",
        "observed": "concat('cumulative ', cast(cumulative_net_loss_paid as string), ' limit ', cast(coverage_limit_amount as string))",
        "expected_condition": "Cumulative net loss payments on a claim do not exceed the modeled per-occurrence coverage limit",
        "recommended_action": "Escalate to claims leadership to confirm the limit, any stacking, or an excess layer",
    },
    {
        "rule_id": "DQ019", "rule_name": "Open claim without adjuster",
        "rule_category": "completeness", "severity": "medium", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_open_claim_unassigned",
        "observed": "claim_status",
        "expected_condition": "Claims in OPEN, IN_REVIEW or REOPENED status have an assigned adjuster",
        "recommended_action": "Assign an adjuster",
    },
    {
        "rule_id": "DQ020", "rule_name": "Closed claim with outstanding reserve",
        "rule_category": "financial_integrity", "severity": "medium", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_closed_with_outstanding_reserve",
        "observed": "cast(outstanding_reserve_from_ledger as string)",
        "expected_condition": "Closed claims carry a zero case reserve",
        "recommended_action": "Release the remaining reserve or reopen the claim",
    },
    {
        "rule_id": "DQ021", "rule_name": "Late reported claim",
        "rule_category": "timeliness", "severity": "low", "rule_type": "anomaly",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_late_reported",
        "observed": "concat(cast(reporting_lag_days as string), ' days')",
        "expected_condition": "Reporting lag is within the late-notice review threshold",
        "recommended_action": "Review late-notice handling; this flag is not a determination of fraud",
    },
    {
        "rule_id": "DQ022", "rule_name": "Unusually large indemnity payment",
        "rule_category": "financial_integrity", "severity": "low", "rule_type": "anomaly",
        "source_table": "raw_claim_payments", "model": "int_claim_payment_reconciliation", "flag": "is_unusual_payment_amount",
        "observed": "concat(cast(amount as string), ' on ', coverage_code)",
        "expected_condition": "Indemnity payment within the configured number of standard deviations of the coverage mean",
        "recommended_action": "Secondary review of the payment; large payments are often legitimate",
    },
    {
        "rule_id": "DQ023", "rule_name": "Invalid reserve transaction",
        "rule_category": "validity", "severity": "high", "rule_type": "deterministic",
        "source_table": "raw_claim_reserve_transactions", "model": "int_claim_reserve_balances", "flag": "is_invalid_reserve_transaction",
        "observed": "concat(coalesce(transaction_type, 'null'), ' ', coalesce(cast(amount as string), 'null'))",
        "expected_condition": "INITIAL, INCREASE and REOPEN > 0; DECREASE < 0; CLOSE <= 0",
        "recommended_action": "Correct the reserve transaction type or amount",
    },
    {
        "rule_id": "DQ024", "rule_name": "Claim status disagrees with status history",
        "rule_category": "consistency", "severity": "medium", "rule_type": "deterministic",
        "source_table": "raw_claims", "model": "int_claims_validated", "flag": "is_status_history_mismatch",
        "observed": "concat(claim_status, ' vs history ', coalesce(history_latest_status, 'none'))",
        "expected_condition": "The claim header status equals the latest status history event",
        "recommended_action": "Resynchronize the claim header with the status history",
    },
    {
        "rule_id": "DQ025", "rule_name": "Duplicate reserve transaction identifier",
        "rule_category": "uniqueness", "severity": "critical", "rule_type": "deterministic",
        "source_table": "raw_claim_reserve_transactions", "model": "int_claim_reserve_balances", "flag": "is_duplicate_reserve_record",
        "observed": "reserve_transaction_id",
        "expected_condition": "reserve_transaction_id appears on exactly one extracted record",
        "recommended_action": "Suppress the re-sent reserve transaction at the source extract",
    },
] %}
{{ return(rules) }}
{% endmacro %}


{# Emit one SELECT per rule over its validation model, unioned, carrying the
   rule metadata as literals so the catalog is defined in exactly one place. #}
{% macro dq_violations_union() %}
{%- for rule in claimwatch.dq_rules() %}
    select
        '{{ rule.rule_id }}' as rule_id,
        '{{ rule.rule_name }}' as rule_name,
        '{{ rule.rule_category }}' as rule_category,
        '{{ rule.severity }}' as severity,
        '{{ rule.rule_type }}' as rule_type,
        '{{ rule.source_table }}' as source_table,
        source_record_id,
        natural_key,
        claim_id,
        policy_id,
        source_system,
        batch_id,
        cast({{ rule.observed }} as string) as observed_value,
        '{{ rule.expected_condition }}' as expected_condition,
        '{{ rule.recommended_action }}' as recommended_action
    from {{ ref(rule.model) }}
    where {{ rule.flag }}
    {% if not loop.last %}union all{% endif %}
{%- endfor %}
{% endmacro %}


{# Null-safe surrogate key: a null natural key yields a null surrogate key so
   that optional foreign keys stay null instead of hashing a placeholder. #}
{% macro surrogate_key(column) %}
    case when {{ column }} is not null then {{ dbt_utils.generate_surrogate_key([column]) }} end
{% endmacro %}
