-- Grain: one row per adjuster_id (latest extracted record).

with ranked as (
    select
        *,
        row_number() over (partition by adjuster_id order by extracted_at desc, source_record_id desc) as rn
    from {{ ref('stg_adjusters') }}
    where adjuster_id is not null
)

select
    {{ surrogate_key('adjuster_id') }} as adjuster_key,
    adjuster_id,
    concat(first_name, ' ', last_name) as adjuster_name,
    team,
    home_state_code,
    hire_date,
    authority_limit,
    is_active
from ranked
where rn = 1
