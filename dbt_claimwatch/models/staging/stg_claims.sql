with source as (
    select * from {{ source('claimwatch_raw', 'raw_claims') }}
),

renamed as (
    select
        {{ clean_id('claim_id') }} as claim_id,
        trim(claim_number) as claim_number,
        {{ clean_id('policy_id') }} as policy_id,
        {{ clean_id('coverage_id') }} as coverage_id,
        {{ clean_id('adjuster_id') }} as adjuster_id,
        {{ normalize_code('loss_cause') }} as loss_cause,
        cast(loss_date as date) as loss_date,
        cast(reported_date as date) as reported_date,
        cast(closed_date as date) as closed_date,
        {{ normalize_code('claim_status') }} as claim_status,
        upper(trim(loss_state_code)) as loss_state_code,
        trim(loss_description) as loss_description,
        _source_system as source_system,
        _source_record_id as source_record_id,
        _batch_id as batch_id,
        _extracted_at as extracted_at,
        _ingested_at as ingested_at
    from source
)

select * from renamed
