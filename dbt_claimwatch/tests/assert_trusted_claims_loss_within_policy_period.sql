-- Trusted claims must have a loss date inside the policy term (DQ008 rows are quarantined).
select
    claims.claim_id,
    claims.loss_date,
    policies.effective_date,
    policies.expiration_date
from {{ ref('fct_claims') }} as claims
inner join {{ ref('dim_policy') }} as policies
    on claims.policy_key = policies.policy_key
where
    claims.loss_date < policies.effective_date
    or claims.loss_date >= policies.expiration_date
