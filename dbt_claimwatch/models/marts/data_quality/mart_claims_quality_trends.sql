-- Grain: one row per (batch_id, source_table).
-- Record-level quality by extract batch. Every count is additive across
-- batches and tables because each evaluated record belongs to exactly one
-- batch and table; record_pass_rate must be recomputed from the sums when
-- rolling up.
--   defective_records  records with at least one exception (any severity)
--   record_pass_rate   1 - defective_records / records_evaluated

with dispositions as (
    select * from {{ ref('int_record_dispositions') }}
)

select
    batch_id,
    cast(concat(substr(batch_id, 7, 7), '-01') as date) as batch_month,
    source_table,
    max(source_system) as source_system,
    count(*) as records_evaluated,
    sum(case when exception_count > 0 then 1 else 0 end) as defective_records,
    sum(case when record_disposition = 'quarantined' then 1 else 0 end) as quarantined_records,
    sum(case when record_disposition = 'warning' then 1 else 0 end) as warning_records,
    sum(case when reporting_status in ('excluded_parent_claim', 'excluded_financial_hold') then 1 else 0 end)
        as excluded_dependent_records,
    sum(case when is_reporting_eligible then 1 else 0 end) as reporting_ready_records,
    sum(exception_count) as total_exceptions,
    sum(critical_exception_count) as critical_exceptions,
    sum(high_exception_count) as high_exceptions,
    sum(medium_exception_count) as medium_exceptions,
    sum(low_exception_count) as low_exceptions,
    round(
        1 - {{ safe_divide('sum(case when exception_count > 0 then 1 else 0 end)', 'count(*)') }}, 6
    ) as record_pass_rate
from dispositions
group by batch_id, source_table
