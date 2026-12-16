-- Traceability: every evaluated staged record receives exactly one disposition,
-- so no source record is silently dropped between staging and reporting.
with staged as (
    select
        'raw_claims' as source_table,
        count(*) as staged_records
    from {{ ref('stg_claims') }}
    union all
    select
        'raw_claim_payments' as source_table,
        count(*) as staged_records
    from {{ ref('stg_claim_payments') }}
    union all
    select
        'raw_claim_reserve_transactions' as source_table,
        count(*) as staged_records
    from {{ ref('stg_claim_reserve_transactions') }}
),

dispositions as (
    select
        source_table,
        count(*) as disposition_records,
        count(distinct source_record_id) as distinct_records
    from {{ ref('int_record_dispositions') }}
    group by source_table
)

select
    staged.source_table,
    staged.staged_records,
    dispositions.disposition_records
from staged
left join dispositions
    on staged.source_table = dispositions.source_table
where
    dispositions.disposition_records is null
    or staged.staged_records != dispositions.disposition_records
    or dispositions.disposition_records != dispositions.distinct_records
