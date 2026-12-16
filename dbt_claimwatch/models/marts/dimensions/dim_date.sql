-- Grain: one row per calendar day, 2022-01-01 through 2026-12-31.

with days as (
    {{ dbt_utils.date_spine(
        datepart="day",
        start_date="cast('2022-01-01' as date)",
        end_date="cast('2027-01-01' as date)"
    ) }}
),

calendar as (
    select cast(date_day as date) as date_day
    from days
)

select
    date_day,
    extract(year from date_day) * 10000 + extract(month from date_day) * 100 + extract(day from date_day)
        as date_key,
    extract(year from date_day) as calendar_year,
    extract(quarter from date_day) as calendar_quarter,
    extract(month from date_day) as calendar_month,
    {{ month_start('date_day') }} as month_start_date,
    max(date_day) over (partition by {{ month_start('date_day') }}) as month_end_date,
    date_day = max(date_day) over (partition by {{ month_start('date_day') }}) as is_month_end
from calendar
