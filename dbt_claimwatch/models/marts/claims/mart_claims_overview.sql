-- Grain: one row per reportable claim (claim_id).
-- Denormalized, self-service claim listing: fct_claims joined to its dimensions.

with claims as (
    select * from {{ ref('fct_claims') }}
),

policies as (
    select
        policy_key,
        policy_number,
        product_name,
        effective_date,
        expiration_date
    from {{ ref('dim_policy') }}
),

coverages as (
    select
        coverage_key,
        coverage_name,
        limit_amount,
        deductible_amount
    from {{ ref('dim_coverage') }}
),

adjusters as (
    select
        adjuster_key,
        adjuster_name,
        team
    from {{ ref('dim_adjuster') }}
),

states as (
    select
        state_code,
        state_name,
        region
    from {{ ref('ref_states') }}
)

select
    claims.claim_id,
    claims.claim_number,
    claims.policy_id,
    policies.policy_number,
    claims.product_code,
    policies.product_name,
    claims.coverage_code,
    coverages.coverage_name,
    claims.coverage_group,
    coverages.limit_amount as coverage_limit_amount,
    coverages.deductible_amount as coverage_deductible_amount,
    claims.loss_cause,
    claims.loss_state_code as state_code,
    states.state_name,
    states.region,
    claims.claim_status,
    claims.is_open,
    claims.is_closed,
    claims.was_reopened,
    claims.reopen_count,
    claims.loss_date,
    claims.reported_date,
    {{ month_start('claims.reported_date') }} as reported_month,
    claims.closed_date,
    claims.reporting_lag_days,
    claims.settlement_days,
    claims.open_claim_age_days,
    claims.adjuster_id,
    adjusters.adjuster_name,
    adjusters.team as adjuster_team,
    claims.has_financial_hold,
    claims.gross_indemnity_paid,
    claims.recoveries_received,
    claims.net_loss_paid,
    claims.net_expense_paid,
    claims.outstanding_case_reserve,
    claims.case_incurred_loss,
    coalesce(claims.net_loss_paid > 0, false) as is_paid_claim,
    claims.data_quality_disposition,
    claims.data_quality_warning_count
from claims
left join policies
    on claims.policy_key = policies.policy_key
left join coverages
    on claims.coverage_key = coverages.coverage_key
left join adjusters
    on claims.adjuster_key = adjusters.adjuster_key
left join states
    on claims.loss_state_code = states.state_code
