-- Grain: one row per customer_id (latest extracted record).

with ranked as (
    select
        *,
        row_number() over (partition by customer_id order by extracted_at desc, source_record_id desc) as rn
    from {{ ref('stg_customers') }}
    where customer_id is not null
),

states as (
    select
        state_code,
        state_name,
        region
    from {{ ref('ref_states') }}
)

select
    {{ surrogate_key('ranked.customer_id') }} as customer_key,
    ranked.customer_id,
    ranked.first_name,
    ranked.last_name,
    ranked.date_of_birth,
    ranked.email,
    ranked.phone,
    ranked.city,
    ranked.state_code,
    states.state_name,
    states.region,
    ranked.postal_code,
    ranked.customer_since
from ranked
left join states
    on ranked.state_code = states.state_code
where ranked.rn = 1
