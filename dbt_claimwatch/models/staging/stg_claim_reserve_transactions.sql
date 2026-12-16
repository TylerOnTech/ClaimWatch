with source as (
    select * from {{ source('claimwatch_raw', 'raw_claim_reserve_transactions') }}
),

renamed as (
    select
        {{ clean_id('reserve_transaction_id') }} as reserve_transaction_id,
        {{ clean_id('claim_id') }} as claim_id,
        {{ normalize_code('transaction_type') }} as transaction_type,
        {{ normalize_code('reserve_category') }} as reserve_category,
        {{ to_money('amount') }} as amount,
        transaction_ts,
        cast(transaction_ts as date) as transaction_date,
        _source_system as source_system,
        _source_record_id as source_record_id,
        _batch_id as batch_id,
        _extracted_at as extracted_at,
        _ingested_at as ingested_at
    from source
)

select * from renamed
