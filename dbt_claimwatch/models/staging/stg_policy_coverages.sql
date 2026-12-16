with source as (
    select * from {{ source('claimwatch_raw', 'raw_policy_coverages') }}
),

renamed as (
    select
        {{ clean_id('coverage_id') }} as coverage_id,
        {{ clean_id('policy_id') }} as policy_id,
        {{ normalize_code('coverage_code') }} as coverage_code,
        {{ to_money('limit_amount') }} as limit_amount,
        {{ to_money('deductible_amount') }} as deductible_amount,
        {{ to_money('coverage_premium') }} as coverage_premium,
        _source_system as source_system,
        _source_record_id as source_record_id,
        _batch_id as batch_id,
        _extracted_at as extracted_at,
        _ingested_at as ingested_at
    from source
)

select * from renamed
