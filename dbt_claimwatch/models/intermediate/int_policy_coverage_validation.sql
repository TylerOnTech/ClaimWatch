-- Grain: one row per extracted claim record (source_record_id).
-- Validates each claim's policy and coverage references: existence, coverage
-- ownership, loss date within the policy term, and loss-cause compatibility.

with claims as (
    select
        source_record_id,
        claim_id,
        policy_id,
        coverage_id,
        loss_cause,
        loss_date
    from {{ ref('stg_claims') }}
),

policies as (
    select
        policy_id,
        product_code,
        state_code,
        effective_date,
        expiration_date
    from (
        select
            *,
            row_number() over (partition by policy_id order by extracted_at desc, source_record_id desc) as rn
        from {{ ref('stg_policies') }}
        where policy_id is not null
    ) as ranked
    where rn = 1
),

coverages as (
    select
        coverage_id,
        policy_id,
        coverage_code,
        limit_amount,
        deductible_amount
    from (
        select
            *,
            row_number() over (partition by coverage_id order by extracted_at desc, source_record_id desc) as rn
        from {{ ref('stg_policy_coverages') }}
        where coverage_id is not null
    ) as ranked
    where rn = 1
),

coverage_types as (
    select
        coverage_code,
        coverage_name,
        coverage_group,
        has_modeled_limit
    from {{ ref('ref_coverage_types') }}
),

compatibility as (
    select
        product_code,
        loss_cause,
        coverage_code
    from {{ ref('ref_loss_cause_coverage') }}
),

joined as (
    select
        claims.source_record_id,
        claims.claim_id,
        claims.policy_id,
        claims.coverage_id,
        claims.loss_cause,
        claims.loss_date,
        policies.policy_id is not null as is_policy_found,
        policies.product_code,
        policies.state_code as policy_state_code,
        policies.effective_date as policy_effective_date,
        policies.expiration_date as policy_expiration_date,
        coverages.coverage_id is not null as is_coverage_found,
        coverages.policy_id as coverage_policy_id,
        coverages.coverage_code,
        coverages.limit_amount as coverage_limit_amount,
        coverages.deductible_amount as coverage_deductible_amount,
        coverage_types.coverage_group,
        coalesce(coverage_types.has_modeled_limit, false) as has_modeled_limit,
        compatibility.coverage_code is not null as is_cause_compatible
    from claims
    left join policies
        on claims.policy_id = policies.policy_id
    left join coverages
        on claims.coverage_id = coverages.coverage_id
    left join coverage_types
        on coverages.coverage_code = coverage_types.coverage_code
    -- the compatibility seed is unique on (product, cause, coverage): no fan-out
    left join compatibility
        on
            policies.product_code = compatibility.product_code
            and claims.loss_cause = compatibility.loss_cause
            and coverages.coverage_code = compatibility.coverage_code
)

select
    *,
    coalesce(policy_id is not null and not is_policy_found, false) as is_policy_not_found,
    -- ownership can only be checked when the claim's policy itself exists
    coalesce(
        coverage_id is not null
        and (not is_coverage_found or (is_policy_found and coverage_policy_id != policy_id)),
        false
    ) as is_invalid_coverage_reference,
    coalesce(
        is_policy_found
        and loss_date is not null
        and (loss_date < policy_effective_date or loss_date >= policy_expiration_date),
        false
    ) as is_loss_outside_policy_period,
    -- evaluated only when the coverage is valid for the claim's policy
    coalesce(
        is_coverage_found
        and coverage_policy_id = policy_id
        and loss_cause is not null
        and not is_cause_compatible,
        false
    ) as is_incompatible_loss_cause,
    coalesce(is_coverage_found and coverage_policy_id = policy_id, false) as is_coverage_valid_for_claim
from joined
