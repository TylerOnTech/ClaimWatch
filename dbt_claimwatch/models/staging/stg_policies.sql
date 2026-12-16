with source as (
    select * from {{ source('claimwatch_raw', 'raw_policies') }}
),

renamed as (
    select
        {{ clean_id('policy_id') }} as policy_id,
        trim(policy_number) as policy_number,
        {{ clean_id('customer_id') }} as customer_id,
        {{ normalize_code('product_code') }} as product_code,
        upper(trim(state_code)) as state_code,
        cast(effective_date as date) as effective_date,
        cast(expiration_date as date) as expiration_date,
        cast(term_months as integer) as term_months,
        {{ to_money('written_premium') }} as written_premium,
        issued_at,
        _source_system as source_system,
        _source_record_id as source_record_id,
        _batch_id as batch_id,
        _extracted_at as extracted_at,
        _ingested_at as ingested_at
    from source
)

select * from renamed
