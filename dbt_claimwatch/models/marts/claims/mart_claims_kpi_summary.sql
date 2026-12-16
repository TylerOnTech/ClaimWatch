-- Grain: one row per (product_code, state_code) plus rollups; summary_level
-- identifies the grain of each row:
--   product_state  one product in one state
--   product        one product, all states (state_code = 'ALL')
--   total          all products, all states (both = 'ALL')
--
-- Metric definitions (see docs/business_metrics.md):
--   closure_rate               closed claims / reported claims (inception to date)
--   avg/median_settlement_days closed claims only; reported_date to final closed_date
--   avg_open_claim_age_days    open claims only; reported_date to as-of date
--   financial metrics          exclude claims on financial hold
--   avg_case_incurred_severity case-incurred loss / claims with case-incurred > 0
--   avg_paid_claim_amount      net loss paid / claims with net loss paid > 0
-- BigQuery medians use APPROX_QUANTILES and are approximate.

with claims as (
    select * from {{ ref('fct_claims') }}
),

aggregated as (
    select
        coalesce(product_code, 'ALL') as product_code,
        coalesce(loss_state_code, 'ALL') as state_code,
        case
            when product_code is null then 'total'
            when loss_state_code is null then 'product'
            else 'product_state'
        end as summary_level,
        count(*) as total_claims,
        sum(case when is_open then 1 else 0 end) as open_claims,
        sum(case when is_closed then 1 else 0 end) as closed_claims,
        sum(case when was_reopened then 1 else 0 end) as reopened_claims,
        avg(reporting_lag_days) as avg_reporting_lag_days,
        avg(settlement_days) as avg_settlement_days,
        {{ median('settlement_days') }} as median_settlement_days,
        avg(open_claim_age_days) as avg_open_claim_age_days,
        sum(case when has_financial_hold then 1 else 0 end) as claims_on_financial_hold,
        sum(gross_indemnity_paid) as gross_indemnity_paid,
        sum(recoveries_received) as recoveries_received,
        sum(net_loss_paid) as net_loss_paid,
        sum(net_expense_paid) as net_expense_paid,
        sum(outstanding_case_reserve) as outstanding_case_reserve,
        sum(case_incurred_loss) as case_incurred_loss,
        sum(case when case_incurred_loss > 0 then 1 else 0 end) as claims_with_incurred_loss,
        sum(case when net_loss_paid > 0 then 1 else 0 end) as paid_claims
    from claims
    group by rollup (product_code, loss_state_code)
)

select
    product_code,
    state_code,
    summary_level,
    total_claims,
    open_claims,
    closed_claims,
    reopened_claims,
    round({{ safe_divide('closed_claims', 'total_claims') }}, 4) as closure_rate,
    round(avg_reporting_lag_days, 1) as avg_reporting_lag_days,
    round(avg_settlement_days, 1) as avg_settlement_days,
    median_settlement_days,
    round(avg_open_claim_age_days, 1) as avg_open_claim_age_days,
    claims_on_financial_hold,
    gross_indemnity_paid,
    recoveries_received,
    net_loss_paid,
    net_expense_paid,
    outstanding_case_reserve,
    case_incurred_loss,
    paid_claims,
    claims_with_incurred_loss,
    round({{ safe_divide('case_incurred_loss', 'claims_with_incurred_loss') }}, 2) as avg_case_incurred_severity,
    round({{ safe_divide('net_loss_paid', 'paid_claims') }}, 2) as avg_paid_claim_amount
from aggregated
