-- Claims on financial hold must have no rows in the transaction facts, and
-- every fact transaction must belong to a claim that is not on hold.
select
    payments.claim_id,
    'payment' as fact
from {{ ref('fct_claim_payments') }} as payments
left join {{ ref('fct_claims') }} as claims
    on payments.claim_id = claims.claim_id
where claims.claim_id is null or claims.has_financial_hold
union all
select
    reserves.claim_id,
    'reserve' as fact
from {{ ref('fct_claim_reserve_transactions') }} as reserves
left join {{ ref('fct_claims') }} as claims
    on reserves.claim_id = claims.claim_id
where claims.claim_id is null or claims.has_financial_hold
