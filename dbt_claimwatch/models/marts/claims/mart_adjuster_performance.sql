-- Grain: one row per adjuster (adjuster_id), including adjusters with no
-- reportable claims. Workload and outcome metrics over reportable claims.
--   closure_rate = closed claims / assigned claims

with adjusters as (
    select
        adjuster_key,
        adjuster_id,
        adjuster_name,
        team,
        home_state_code,
        is_active
    from {{ ref('dim_adjuster') }}
),

claims as (
    select
        adjuster_key,
        count(*) as assigned_claims,
        sum(case when is_open then 1 else 0 end) as open_claims,
        sum(case when is_closed then 1 else 0 end) as closed_claims,
        sum(case when was_reopened then 1 else 0 end) as reopened_claims,
        avg(settlement_days) as avg_settlement_days,
        {{ median('settlement_days') }} as median_settlement_days,
        avg(open_claim_age_days) as avg_open_claim_age_days,
        sum(net_loss_paid) as net_loss_paid,
        sum(outstanding_case_reserve) as outstanding_case_reserve,
        sum(case_incurred_loss) as case_incurred_loss
    from {{ ref('fct_claims') }}
    where adjuster_key is not null
    group by adjuster_key
)

select
    adjusters.adjuster_id,
    adjusters.adjuster_name,
    adjusters.team,
    adjusters.home_state_code,
    adjusters.is_active,
    coalesce(claims.assigned_claims, 0) as assigned_claims,
    coalesce(claims.open_claims, 0) as open_claims,
    coalesce(claims.closed_claims, 0) as closed_claims,
    coalesce(claims.reopened_claims, 0) as reopened_claims,
    round({{ safe_divide('claims.closed_claims', 'claims.assigned_claims') }}, 4) as closure_rate,
    round(claims.avg_settlement_days, 1) as avg_settlement_days,
    claims.median_settlement_days,
    round(claims.avg_open_claim_age_days, 1) as avg_open_claim_age_days,
    claims.net_loss_paid,
    claims.outstanding_case_reserve,
    claims.case_incurred_loss
from adjusters
left join claims
    on adjusters.adjuster_key = claims.adjuster_key
