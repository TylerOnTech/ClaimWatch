-- Record-level quality metrics count a record once no matter how many rules
-- it breaks: defective records in the trends mart must equal the number of
-- distinct records with exceptions, and exceptions must equal violation rows.
with trends as (
    select
        sum(defective_records) as defective_records,
        sum(total_exceptions) as total_exceptions
    from {{ ref('mart_claims_quality_trends') }}
),

violations as (
    select
        count(distinct concat(source_table, '|', source_record_id)) as distinct_records,
        count(*) as violation_rows
    from {{ ref('int_claim_data_quality_violations') }}
)

select
    trends.defective_records,
    violations.distinct_records,
    trends.total_exceptions,
    violations.violation_rows
from trends
cross join violations
where
    trends.defective_records != violations.distinct_records
    or trends.total_exceptions != violations.violation_rows
