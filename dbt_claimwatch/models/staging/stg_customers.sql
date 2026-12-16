with source as (
    select * from {{ source('claimwatch_raw', 'raw_customers') }}
),

renamed as (
    select
        {{ clean_id('customer_id') }} as customer_id,
        trim(first_name) as first_name,
        trim(last_name) as last_name,
        cast(date_of_birth as date) as date_of_birth,
        lower(trim(email)) as email,
        trim(phone) as phone,
        trim(street_address) as street_address,
        trim(city) as city,
        upper(trim(state_code)) as state_code,
        trim(postal_code) as postal_code,
        cast(customer_since as date) as customer_since,
        _source_system as source_system,
        _source_record_id as source_record_id,
        _batch_id as batch_id,
        _extracted_at as extracted_at,
        _ingested_at as ingested_at
    from source
)

select * from renamed
