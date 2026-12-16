-- No record with a quarantining exception may reach a trusted fact table.
with fact_records as (
    select
        'raw_claims' as source_table,
        source_record_id
    from {{ ref('fct_claims') }}
    union all
    select
        'raw_claim_payments' as source_table,
        source_record_id
    from {{ ref('fct_claim_payments') }}
    union all
    select
        'raw_claim_reserve_transactions' as source_table,
        source_record_id
    from {{ ref('fct_claim_reserve_transactions') }}
)

select
    fact_records.source_table,
    fact_records.source_record_id,
    violations.rule_id
from fact_records
inner join {{ ref('int_claim_data_quality_violations') }} as violations
    on
        fact_records.source_table = violations.source_table
        and fact_records.source_record_id = violations.source_record_id
where violations.is_quarantining
