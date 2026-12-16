-- Grain: one row per policy term (policy_id, latest extracted record).

with ranked as (
    select
        *,
        row_number() over (partition by policy_id order by extracted_at desc, source_record_id desc) as rn
    from {{ ref('stg_policies') }}
    where policy_id is not null
)

select
    {{ surrogate_key('policy_id') }} as policy_key,
    policy_id,
    policy_number,
    {{ surrogate_key('customer_id') }} as customer_key,
    customer_id,
    product_code,
    case product_code
        when 'PERSONAL_AUTO' then 'Personal Auto'
        when 'HOMEOWNERS' then 'Homeowners'
    end as product_name,
    state_code,
    effective_date,
    expiration_date,
    term_months,
    written_premium,
    issued_at
from ranked
where rn = 1
