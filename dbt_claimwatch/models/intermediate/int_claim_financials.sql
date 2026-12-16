-- Grain: one row per claim_id (canonical claim record).
-- Claim-level paid, recovered, reserved, and case-incurred amounts built only
-- from reporting-eligible transactions. Payments and reserve transactions are
-- each aggregated to claim grain before they are joined, so neither side can
-- multiply the other.
--
--   net_loss_paid          = indemnity + recoveries (negative) + loss voids (negative)
--   outstanding_case_reserve = sum of valid reserve changes (ledger balance)
--   case_incurred_loss     = net_loss_paid + outstanding_case_reserve
-- Case-incurred excludes IBNR and expense (ALAE), which are not modeled.

with eligible_records as (
    select
        source_table,
        source_record_id
    from {{ ref('int_record_dispositions') }}
    where
        is_reporting_eligible
        and source_table in ('raw_claim_payments', 'raw_claim_reserve_transactions')
),

payment_totals as (
    select
        payments.claim_id,
        count(*) as payment_transaction_count,
        sum(case when payments.payment_type = 'INDEMNITY' then payments.amount else 0 end) as gross_indemnity_paid,
        sum(
            case
                when payments.payment_type in ('SUBROGATION_RECOVERY', 'SALVAGE_RECOVERY')
                    then payments.amount
                else 0
            end
        ) as recoveries_received,
        sum(
            case
                when payments.payment_type = 'VOID' and payments.cost_category = 'LOSS'
                    then payments.amount
                else 0
            end
        ) as loss_payments_voided,
        sum(case when payments.cost_category = 'LOSS' then payments.amount else 0 end) as net_loss_paid,
        sum(case when payments.cost_category = 'EXPENSE' then payments.amount else 0 end) as net_expense_paid,
        min(payments.payment_date) as first_payment_date,
        max(payments.payment_date) as last_payment_date
    from {{ ref('int_claim_payment_reconciliation') }} as payments
    inner join eligible_records
        on
            eligible_records.source_table = 'raw_claim_payments'
            and payments.source_record_id = eligible_records.source_record_id
    group by payments.claim_id
),

reserve_totals as (
    select
        reserves.claim_id,
        count(*) as reserve_transaction_count,
        sum(reserves.amount) as outstanding_case_reserve,
        max(reserves.transaction_ts) as last_reserve_change_ts
    from {{ ref('int_claim_reserve_balances') }} as reserves
    inner join eligible_records
        on
            eligible_records.source_table = 'raw_claim_reserve_transactions'
            and reserves.source_record_id = eligible_records.source_record_id
    group by reserves.claim_id
),

held_claims as (
    select distinct claim_id
    from {{ ref('int_record_dispositions') }}
    where
        source_table != 'raw_claims'
        and is_ledger_blocking
        and claim_id is not null
),

claims as (
    select claim_id
    from {{ ref('int_claims_validated') }}
    where is_canonical_record
)

select
    claims.claim_id,
    held_claims.claim_id is not null as has_financial_hold,
    coalesce(payment_totals.payment_transaction_count, 0) as payment_transaction_count,
    coalesce(reserve_totals.reserve_transaction_count, 0) as reserve_transaction_count,
    -- held claims report null financials rather than a partial ledger
    case when held_claims.claim_id is null then coalesce(payment_totals.gross_indemnity_paid, 0) end
        as gross_indemnity_paid,
    case when held_claims.claim_id is null then coalesce(payment_totals.recoveries_received, 0) end
        as recoveries_received,
    case when held_claims.claim_id is null then coalesce(payment_totals.loss_payments_voided, 0) end
        as loss_payments_voided,
    case when held_claims.claim_id is null then coalesce(payment_totals.net_loss_paid, 0) end
        as net_loss_paid,
    case when held_claims.claim_id is null then coalesce(payment_totals.net_expense_paid, 0) end
        as net_expense_paid,
    case when held_claims.claim_id is null then coalesce(reserve_totals.outstanding_case_reserve, 0) end
        as outstanding_case_reserve,
    case
        when held_claims.claim_id is null
            then coalesce(payment_totals.net_loss_paid, 0) + coalesce(reserve_totals.outstanding_case_reserve, 0)
    end as case_incurred_loss,
    payment_totals.first_payment_date,
    payment_totals.last_payment_date,
    reserve_totals.last_reserve_change_ts
from claims
left join payment_totals
    on claims.claim_id = payment_totals.claim_id
left join reserve_totals
    on claims.claim_id = reserve_totals.claim_id
left join held_claims
    on claims.claim_id = held_claims.claim_id
