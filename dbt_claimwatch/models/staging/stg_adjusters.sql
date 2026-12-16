with source as (
    select * from {{ source('claimwatch_raw', 'raw_adjusters') }}
),

renamed as (
    select
        {{ clean_id('adjuster_id') }} as adjuster_id,
        trim(first_name) as first_name,
        trim(last_name) as last_name,
        {{ normalize_code('team') }} as team,
        upper(trim(home_state_code)) as home_state_code,
        cast(hire_date as date) as hire_date,
        {{ to_money('authority_limit') }} as authority_limit,
        cast(is_active as boolean) as is_active,
        _source_system as source_system,
        _source_record_id as source_record_id,
        _batch_id as batch_id,
        _extracted_at as extracted_at,
        _ingested_at as ingested_at
    from source
)

select * from renamed
