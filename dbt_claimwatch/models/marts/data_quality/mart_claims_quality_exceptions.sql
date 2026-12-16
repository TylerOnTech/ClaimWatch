-- Grain: one row per detected exception (exception_id = rule x source record).
-- The exception explorer dataset: every violation with its record disposition
-- and claim context, for triage by data stewards and claims operations.

with exceptions as (
    select * from {{ ref('int_claim_data_quality_violations') }}
),

dispositions as (
    select
        source_table,
        source_record_id,
        record_disposition,
        reporting_status,
        exception_count
    from {{ ref('int_record_dispositions') }}
),

claim_context as (
    select
        claim_id,
        product_code,
        loss_state_code,
        claim_status,
        adjuster_id
    from {{ ref('int_claims_validated') }}
    where is_canonical_record
)

select
    exceptions.exception_id,
    exceptions.rule_id,
    exceptions.rule_name,
    exceptions.rule_category,
    exceptions.severity,
    exceptions.severity_rank,
    exceptions.rule_type,
    exceptions.is_quarantining,
    exceptions.source_system,
    exceptions.source_table,
    exceptions.source_record_id,
    exceptions.natural_key,
    exceptions.claim_id,
    exceptions.policy_id,
    claim_context.product_code,
    claim_context.loss_state_code as state_code,
    claim_context.claim_status,
    claim_context.adjuster_id,
    exceptions.batch_id,
    exceptions.exception_description,
    exceptions.observed_value,
    exceptions.expected_condition,
    exceptions.recommended_action,
    dispositions.record_disposition,
    dispositions.reporting_status,
    dispositions.exception_count as record_exception_count,
    exceptions.detected_at
from exceptions
left join dispositions
    on
        exceptions.source_table = dispositions.source_table
        and exceptions.source_record_id = dispositions.source_record_id
left join claim_context
    on exceptions.claim_id = claim_context.claim_id
