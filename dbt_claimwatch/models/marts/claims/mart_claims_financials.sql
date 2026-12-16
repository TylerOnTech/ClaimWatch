-- Grain: one row per (calendar month, state_code, product_code, coverage_code).
-- Monthly paid and reserve activity plus inception-to-date positions at month
-- end, built from the trusted transaction facts. Claims on financial hold are
-- excluded upstream (their transactions are not in the facts).
--
--   net_loss_paid_itd          cumulative net loss paid through month end
--   outstanding_case_reserve   cumulative reserve changes through month end
--   case_incurred_loss_itd     net_loss_paid_itd + outstanding_case_reserve
-- Each transaction table is aggregated to this grain separately before the
-- join, so payments and reserves cannot multiply each other.

with claims as (
    select
        claim_id,
        loss_state_code,
        product_code,
        coverage_code
    from {{ ref('fct_claims') }}
),

payments as (
    select
        payments.payment_month as calendar_month,
        claims.loss_state_code,
        claims.product_code,
        claims.coverage_code,
        sum(case when payments.payment_type = 'INDEMNITY' then payments.amount else 0 end) as gross_indemnity_paid,
        sum(case when payments.is_recovery then payments.amount else 0 end) as recoveries_received,
        sum(case when payments.is_void and payments.cost_category = 'LOSS' then payments.amount else 0 end)
            as loss_payments_voided,
        sum(case when payments.cost_category = 'LOSS' then payments.amount else 0 end) as net_loss_paid,
        sum(case when payments.cost_category = 'EXPENSE' then payments.amount else 0 end) as net_expense_paid,
        count(distinct payments.claim_id) as claims_with_payments
    from {{ ref('fct_claim_payments') }} as payments
    inner join claims
        on payments.claim_id = claims.claim_id
    group by 1, 2, 3, 4
),

reserves as (
    select
        reserves.transaction_month as calendar_month,
        claims.loss_state_code,
        claims.product_code,
        claims.coverage_code,
        sum(reserves.amount) as reserve_change
    from {{ ref('fct_claim_reserve_transactions') }} as reserves
    inner join claims
        on reserves.claim_id = claims.claim_id
    group by 1, 2, 3, 4
),

months as (
    select distinct month_start_date as calendar_month
    from {{ ref('dim_date') }}
    where month_start_date >= (
        select least(min(calendar_month), (select min(calendar_month) from reserves)) from payments
    )
    and month_start_date <= {{ month_start(as_of_date()) }}
),

segments as (
    select distinct
        loss_state_code,
        product_code,
        coverage_code
    from claims
),

grid as (
    select
        months.calendar_month,
        segments.loss_state_code,
        segments.product_code,
        segments.coverage_code
    from months
    cross join segments
),

monthly as (
    select
        grid.calendar_month,
        grid.loss_state_code as state_code,
        grid.product_code,
        grid.coverage_code,
        coalesce(payments.gross_indemnity_paid, 0) as gross_indemnity_paid,
        coalesce(payments.recoveries_received, 0) as recoveries_received,
        coalesce(payments.loss_payments_voided, 0) as loss_payments_voided,
        coalesce(payments.net_loss_paid, 0) as net_loss_paid,
        coalesce(payments.net_expense_paid, 0) as net_expense_paid,
        coalesce(payments.claims_with_payments, 0) as claims_with_payments,
        coalesce(reserves.reserve_change, 0) as reserve_change
    from grid
    left join payments
        on
            grid.calendar_month = payments.calendar_month
            and grid.loss_state_code = payments.loss_state_code
            and grid.product_code = payments.product_code
            and grid.coverage_code = payments.coverage_code
    left join reserves
        on
            grid.calendar_month = reserves.calendar_month
            and grid.loss_state_code = reserves.loss_state_code
            and grid.product_code = reserves.product_code
            and grid.coverage_code = reserves.coverage_code
),

cumulative as (
    select
        *,
        sum(net_loss_paid) over (
            partition by state_code, product_code, coverage_code
            order by calendar_month
            rows between unbounded preceding and current row
        ) as net_loss_paid_itd,
        sum(reserve_change) over (
            partition by state_code, product_code, coverage_code
            order by calendar_month
            rows between unbounded preceding and current row
        ) as outstanding_case_reserve
    from monthly
)

select
    calendar_month,
    state_code,
    product_code,
    coverage_code,
    gross_indemnity_paid,
    recoveries_received,
    loss_payments_voided,
    net_loss_paid,
    net_expense_paid,
    claims_with_payments,
    reserve_change,
    net_loss_paid_itd,
    outstanding_case_reserve,
    net_loss_paid_itd + outstanding_case_reserve as case_incurred_loss_itd
from cumulative
