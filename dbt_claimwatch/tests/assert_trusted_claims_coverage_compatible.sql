-- Trusted claims must reference a coverage on their own policy that can pay the loss cause.
select
    claims.claim_id,
    claims.loss_cause,
    coverages.coverage_code,
    coverages.policy_key as coverage_policy_key,
    claims.policy_key
from {{ ref('fct_claims') }} as claims
inner join {{ ref('dim_coverage') }} as coverages
    on claims.coverage_key = coverages.coverage_key
left join {{ ref('ref_loss_cause_coverage') }} as compatibility
    on
        claims.product_code = compatibility.product_code
        and claims.loss_cause = compatibility.loss_cause
        and coverages.coverage_code = compatibility.coverage_code
where
    compatibility.coverage_code is null
    or coverages.policy_key != claims.policy_key
