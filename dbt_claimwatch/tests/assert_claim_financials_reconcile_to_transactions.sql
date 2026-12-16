-- Claim-level financials in fct_claims must equal the trusted transaction facts,
-- claim by claim. Catches double counting from fan-out joins.
with payments as (
    select
        claim_id,
        sum(case when cost_category = 'LOSS' then amount else 0 end) as net_loss_paid,
        sum(case when cost_category = 'EXPENSE' then amount else 0 end) as net_expense_paid
    from {{ ref('fct_claim_payments') }}
    group by claim_id
),

reserves as (
    select
        claim_id,
        sum(amount) as outstanding_case_reserve
    from {{ ref('fct_claim_reserve_transactions') }}
    group by claim_id
)

select
    claims.claim_id,
    claims.net_loss_paid,
    payments.net_loss_paid as transaction_net_loss_paid,
    claims.outstanding_case_reserve,
    reserves.outstanding_case_reserve as transaction_outstanding_reserve
from {{ ref('fct_claims') }} as claims
left join payments
    on claims.claim_id = payments.claim_id
left join reserves
    on claims.claim_id = reserves.claim_id
where
    not claims.has_financial_hold
    and (
        abs(claims.net_loss_paid - coalesce(payments.net_loss_paid, 0)) >= 0.01
        or abs(claims.net_expense_paid - coalesce(payments.net_expense_paid, 0)) >= 0.01
        or abs(claims.outstanding_case_reserve - coalesce(reserves.outstanding_case_reserve, 0)) >= 0.01
        or abs(claims.case_incurred_loss - (claims.net_loss_paid + claims.outstanding_case_reserve)) >= 0.01
    )
