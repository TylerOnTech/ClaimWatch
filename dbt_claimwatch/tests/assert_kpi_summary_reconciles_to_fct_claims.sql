-- The total row of the KPI summary must equal fct_claims, and the product rows must sum to it.
with fact as (
    select
        count(*) as total_claims,
        sum(net_loss_paid) as net_loss_paid,
        sum(outstanding_case_reserve) as outstanding_case_reserve
    from {{ ref('fct_claims') }}
),

total_row as (
    select
        total_claims,
        net_loss_paid,
        outstanding_case_reserve
    from {{ ref('mart_claims_kpi_summary') }}
    where summary_level = 'total'
),

product_rows as (
    select
        sum(total_claims) as total_claims,
        sum(net_loss_paid) as net_loss_paid
    from {{ ref('mart_claims_kpi_summary') }}
    where summary_level = 'product'
)

select
    fact.total_claims,
    total_row.total_claims as kpi_total_claims,
    product_rows.total_claims as product_claims
from fact
cross join total_row
cross join product_rows
where
    fact.total_claims != total_row.total_claims
    or fact.total_claims != product_rows.total_claims
    or abs(fact.net_loss_paid - total_row.net_loss_paid) >= 0.01
    or abs(fact.net_loss_paid - product_rows.net_loss_paid) >= 0.01
    or abs(fact.outstanding_case_reserve - total_row.outstanding_case_reserve) >= 0.01
