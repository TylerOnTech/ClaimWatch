-- Grain: one row per data quality rule (rule_id), including rules with zero
-- exceptions. exception_count is additive across rules; affected_claims is not
-- (one claim can break several rules).
--   exception_rate = exceptions / records evaluated in the rule's source table

with catalog as (
    select * from {{ ref('dq_rule_catalog') }}
),

exceptions as (
    select
        rule_id,
        count(*) as exception_count,
        count(distinct claim_id) as affected_claims,
        min(batch_id) as first_batch_id,
        max(batch_id) as last_batch_id
    from {{ ref('int_claim_data_quality_violations') }}
    group by rule_id
),

evaluated as (
    select
        source_table,
        count(*) as records_evaluated
    from {{ ref('int_record_dispositions') }}
    group by source_table
)

select
    catalog.rule_id,
    catalog.rule_name,
    catalog.rule_category,
    catalog.severity,
    catalog.rule_type,
    catalog.is_quarantining,
    catalog.source_table,
    catalog.expected_condition,
    catalog.recommended_action,
    evaluated.records_evaluated,
    coalesce(exceptions.exception_count, 0) as exception_count,
    coalesce(exceptions.affected_claims, 0) as affected_claims,
    round({{ safe_divide('coalesce(exceptions.exception_count, 0)', 'evaluated.records_evaluated') }}, 6)
        as exception_rate,
    exceptions.first_batch_id,
    exceptions.last_batch_id
from catalog
left join exceptions
    on catalog.rule_id = exceptions.rule_id
left join evaluated
    on catalog.source_table = evaluated.source_table
