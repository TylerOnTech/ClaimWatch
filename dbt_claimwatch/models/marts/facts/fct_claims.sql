-- Grain: one row per reportable claim (claim_id).
-- A claim is reportable when its canonical (first-extracted) record has no
-- quarantining exception. Warning-level claims are included and carry their
-- exception count. Financial columns are null when the claim is on financial
-- hold (see int_record_dispositions).

with claims as (
    select *
    from {{ ref('int_claims_validated') }}
    where is_canonical_record
),

dispositions as (
    select
        source_record_id,
        record_disposition,
        exception_count,
        is_reporting_eligible
    from {{ ref('int_record_dispositions') }}
    where source_table = 'raw_claims'
),

policies as (
    select
        policy_id,
        customer_id
    from {{ ref('dim_policy') }}
),

lifecycle as (
    select
        claim_id,
        reopen_count,
        was_reopened,
        first_closed_ts,
        last_closed_ts
    from {{ ref('int_claim_lifecycle') }}
),

financials as (
    select *
    from {{ ref('int_claim_financials') }}
)

select
    {{ surrogate_key('claims.claim_id') }} as claim_key,
    claims.claim_id,
    claims.claim_number,
    {{ surrogate_key('claims.policy_id') }} as policy_key,
    claims.policy_id,
    {{ surrogate_key('claims.coverage_id') }} as coverage_key,
    claims.coverage_id,
    {{ surrogate_key('policies.customer_id') }} as customer_key,
    {{ surrogate_key('claims.adjuster_id') }} as adjuster_key,
    claims.adjuster_id,
    claims.product_code,
    claims.coverage_code,
    claims.coverage_group,
    claims.loss_cause,
    claims.loss_state_code,
    claims.claim_status,
    claims.claim_status != 'CLOSED' as is_open,
    claims.claim_status = 'CLOSED' as is_closed,
    claims.loss_date,
    claims.reported_date,
    claims.closed_date,
    claims.reporting_lag_days,
    claims.settlement_days,
    case
        when claims.claim_status != 'CLOSED'
            then {{ days_between('claims.reported_date', as_of_date()) }}
    end as open_claim_age_days,
    coalesce(lifecycle.reopen_count, 0) as reopen_count,
    coalesce(lifecycle.was_reopened, false) as was_reopened,
    financials.has_financial_hold,
    financials.payment_transaction_count,
    financials.reserve_transaction_count,
    financials.gross_indemnity_paid,
    financials.recoveries_received,
    financials.loss_payments_voided,
    financials.net_loss_paid,
    financials.net_expense_paid,
    financials.outstanding_case_reserve,
    financials.case_incurred_loss,
    dispositions.record_disposition as data_quality_disposition,
    dispositions.exception_count as data_quality_warning_count,
    claims.batch_id,
    claims.source_record_id
from claims
inner join dispositions
    on claims.source_record_id = dispositions.source_record_id
left join policies
    on claims.policy_id = policies.policy_id
left join lifecycle
    on claims.claim_id = lifecycle.claim_id
left join financials
    on claims.claim_id = financials.claim_id
where dispositions.is_reporting_eligible
