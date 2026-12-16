-- Grain: one row per policy coverage (coverage_id, latest extracted record).

with ranked as (
    select
        *,
        row_number() over (partition by coverage_id order by extracted_at desc, source_record_id desc) as rn
    from {{ ref('stg_policy_coverages') }}
    where coverage_id is not null
),

coverage_types as (
    select
        coverage_code,
        product_code,
        coverage_name,
        coverage_group,
        has_modeled_limit
    from {{ ref('ref_coverage_types') }}
)

select
    {{ surrogate_key('ranked.coverage_id') }} as coverage_key,
    ranked.coverage_id,
    {{ surrogate_key('ranked.policy_id') }} as policy_key,
    ranked.policy_id,
    ranked.coverage_code,
    coverage_types.coverage_name,
    coverage_types.coverage_group,
    coverage_types.product_code,
    coverage_types.has_modeled_limit,
    ranked.limit_amount,
    ranked.deductible_amount,
    ranked.coverage_premium
from ranked
left join coverage_types
    on ranked.coverage_code = coverage_types.coverage_code
where ranked.rn = 1
