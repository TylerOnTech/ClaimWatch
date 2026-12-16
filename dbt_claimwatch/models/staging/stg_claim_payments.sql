with source as (
    select * from {{ source('claimwatch_raw', 'raw_claim_payments') }}
),

renamed as (
    select
        {{ clean_id('payment_id') }} as payment_id,
        {{ clean_id('claim_id') }} as claim_id,
        {{ normalize_code('payment_type') }} as payment_type,
        {{ normalize_code('cost_category') }} as cost_category,
        {{ to_money('amount') }} as amount,
        cast(payment_date as date) as payment_date,
        {{ clean_id('original_payment_id') }} as original_payment_id,
        {{ normalize_code('payee_type') }} as payee_type,
        {{ normalize_code('payment_method') }} as payment_method,
        _source_system as source_system,
        _source_record_id as source_record_id,
        _batch_id as batch_id,
        _extracted_at as extracted_at,
        _ingested_at as ingested_at
    from source
)

select * from renamed
