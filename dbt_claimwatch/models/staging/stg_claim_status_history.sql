with source as (
    select * from {{ source('claimwatch_raw', 'raw_claim_status_history') }}
),

renamed as (
    select
        {{ clean_id('status_history_id') }} as status_history_id,
        {{ clean_id('claim_id') }} as claim_id,
        {{ normalize_code('status') }} as status,
        status_effective_ts,
        cast(status_effective_ts as date) as status_effective_date,
        {{ clean_id('changed_by') }} as changed_by,
        _source_system as source_system,
        _source_record_id as source_record_id,
        _batch_id as batch_id,
        _extracted_at as extracted_at,
        _ingested_at as ingested_at
    from source
)

select * from renamed
