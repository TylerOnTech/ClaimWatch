{{
    config(
        partition_by=(
            {'field': 'transaction_date', 'data_type': 'date', 'granularity': 'month'}
            if target.type == 'bigquery' else none
        ),
        cluster_by=(['claim_id'] if target.type == 'bigquery' else none)
    )
}}

-- Grain: one row per reporting-eligible reserve transaction (reserve_transaction_id).
-- running_reserve_balance is the claim's outstanding case reserve after the
-- transaction, from the validated ledger in int_claim_reserve_balances.

select
    {{ surrogate_key('reserves.reserve_transaction_id') }} as reserve_transaction_key,
    reserves.reserve_transaction_id,
    {{ surrogate_key('reserves.claim_id') }} as claim_key,
    reserves.claim_id,
    reserves.transaction_type,
    reserves.reserve_category,
    reserves.amount,
    reserves.transaction_ts,
    reserves.transaction_date,
    {{ month_start('reserves.transaction_date') }} as transaction_month,
    reserves.running_reserve_balance,
    reserves.batch_id,
    reserves.source_record_id
from {{ ref('int_claim_reserve_balances') }} as reserves
inner join {{ ref('int_record_dispositions') }} as dispositions
    on
        dispositions.source_table = 'raw_claim_reserve_transactions'
        and reserves.source_record_id = dispositions.source_record_id
where dispositions.is_reporting_eligible
