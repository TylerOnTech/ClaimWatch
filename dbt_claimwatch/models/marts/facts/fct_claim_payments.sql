{{
    config(
        materialized='incremental',
        unique_key='payment_id',
        incremental_strategy=('merge' if target.type == 'bigquery' else 'delete+insert'),
        partition_by=(
            {'field': 'payment_date', 'data_type': 'date', 'granularity': 'month'}
            if target.type == 'bigquery' else none
        ),
        cluster_by=(['claim_id'] if target.type == 'bigquery' else none),
        on_schema_change='append_new_columns'
    )
}}

-- Grain: one row per reporting-eligible payment transaction (payment_id).
--
-- Incremental strategy: each run reprocesses payment records extracted within
-- `payment_lookback_days` of the latest extract already in this table, and
-- upserts on payment_id (merge on BigQuery, delete+insert on DuckDB). The
-- lookback window picks up late-arriving extracts and source updates.
-- Re-sent duplicates never reach this model (DQ002 quarantines them), so
-- payment_id is unique. Limitation: eligibility changes to payments extracted
-- before the window (for example, a claim quarantined later) are applied only
-- by `dbt build --full-refresh`.

with payments as (
    select
        payments.source_record_id,
        payments.payment_id,
        payments.claim_id,
        payments.payment_type,
        payments.cost_category,
        payments.amount,
        payments.payment_date,
        payments.original_payment_id,
        payments.payee_type,
        payments.payment_method,
        payments.batch_id,
        payments.extracted_at
    from {{ ref('int_claim_payment_reconciliation') }} as payments
    inner join {{ ref('int_record_dispositions') }} as dispositions
        on
            dispositions.source_table = 'raw_claim_payments'
            and payments.source_record_id = dispositions.source_record_id
    where dispositions.is_reporting_eligible
    {% if is_incremental() %}
        and payments.extracted_at >= (
            select {{ timestamp_add_days('max(extracted_at)', -1 * var('payment_lookback_days')) }}
            from {{ this }}
        )
    {% endif %}
)

select
    {{ surrogate_key('payment_id') }} as payment_key,
    payment_id,
    {{ surrogate_key('claim_id') }} as claim_key,
    claim_id,
    payment_type,
    cost_category,
    amount,
    payment_date,
    {{ month_start('payment_date') }} as payment_month,
    original_payment_id,
    payment_type in ('SUBROGATION_RECOVERY', 'SALVAGE_RECOVERY') as is_recovery,
    payment_type = 'VOID' as is_void,
    payee_type,
    payment_method,
    batch_id,
    extracted_at,
    source_record_id,
    {{ dbt.current_timestamp() }} as loaded_at
from payments
