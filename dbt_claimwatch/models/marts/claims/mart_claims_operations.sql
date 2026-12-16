-- Grain: one row per (calendar month, state_code, product_code) from the first
-- reported month through the as-of month.
--
--   claims_reported        claims with reported_date in the month
--   claims_closed          claims whose final closed_date falls in the month
--   open_at_month_start    reported before the month and not closed before it
--   open_at_month_end      reported by month end and not closed by month end
--   monthly_closure_rate   claims_closed / (open_at_month_start + claims_reported)
-- Open inventory uses the claim's final closed_date; intermediate close and
-- reopen cycles are not reconstructed month by month.

with claims as (
    select
        claim_id,
        loss_state_code,
        product_code,
        reported_date,
        closed_date,
        reporting_lag_days,
        settlement_days
    from {{ ref('fct_claims') }}
),

months as (
    select distinct
        month_start_date,
        month_end_date
    from {{ ref('dim_date') }}
    where
        month_start_date >= (select {{ month_start('min(reported_date)') }} from claims)
        and month_start_date <= {{ month_start(as_of_date()) }}
),

segments as (
    select distinct
        loss_state_code,
        product_code
    from claims
),

grid as (
    select
        months.month_start_date,
        months.month_end_date,
        segments.loss_state_code,
        segments.product_code
    from months
    cross join segments
),

reported as (
    select
        {{ month_start('reported_date') }} as month_start_date,
        loss_state_code,
        product_code,
        count(*) as claims_reported,
        avg(reporting_lag_days) as avg_reporting_lag_days
    from claims
    group by 1, 2, 3
),

closed as (
    select
        {{ month_start('closed_date') }} as month_start_date,
        loss_state_code,
        product_code,
        count(*) as claims_closed,
        avg(settlement_days) as avg_settlement_days,
        {{ median('settlement_days') }} as median_settlement_days
    from claims
    where closed_date is not null
    group by 1, 2, 3
),

inventory as (
    select
        grid.month_start_date,
        grid.loss_state_code,
        grid.product_code,
        sum(
            case
                when
                    claims.reported_date < grid.month_start_date
                    and (claims.closed_date is null or claims.closed_date >= grid.month_start_date)
                    then 1
                else 0
            end
        ) as open_at_month_start,
        sum(
            case
                when
                    claims.reported_date <= grid.month_end_date
                    and (claims.closed_date is null or claims.closed_date > grid.month_end_date)
                    then 1
                else 0
            end
        ) as open_at_month_end
    from grid
    inner join claims
        on
            grid.loss_state_code = claims.loss_state_code
            and grid.product_code = claims.product_code
            and grid.month_end_date >= claims.reported_date
    group by 1, 2, 3
)

select
    grid.month_start_date as calendar_month,
    grid.loss_state_code as state_code,
    grid.product_code,
    coalesce(reported.claims_reported, 0) as claims_reported,
    coalesce(closed.claims_closed, 0) as claims_closed,
    coalesce(inventory.open_at_month_start, 0) as open_at_month_start,
    coalesce(inventory.open_at_month_end, 0) as open_at_month_end,
    round(
        {{ safe_divide(
            'coalesce(closed.claims_closed, 0)',
            '(coalesce(inventory.open_at_month_start, 0) + coalesce(reported.claims_reported, 0))'
        ) }}, 4
    ) as monthly_closure_rate,
    round(reported.avg_reporting_lag_days, 1) as avg_reporting_lag_days,
    round(closed.avg_settlement_days, 1) as avg_settlement_days,
    closed.median_settlement_days
from grid
left join reported
    on
        grid.month_start_date = reported.month_start_date
        and grid.loss_state_code = reported.loss_state_code
        and grid.product_code = reported.product_code
left join closed
    on
        grid.month_start_date = closed.month_start_date
        and grid.loss_state_code = closed.loss_state_code
        and grid.product_code = closed.product_code
left join inventory
    on
        grid.month_start_date = inventory.month_start_date
        and grid.loss_state_code = inventory.loss_state_code
        and grid.product_code = inventory.product_code
