-- Every rule in the catalog must appear in the data quality mart (with zero or
-- more exceptions), and no exception may reference an unknown rule.
select
    catalog.rule_id,
    'missing from mart' as issue
from {{ ref('dq_rule_catalog') }} as catalog
left join {{ ref('mart_claims_data_quality') }} as mart
    on catalog.rule_id = mart.rule_id
where mart.rule_id is null
union all
select distinct
    violations.rule_id,
    'unknown rule' as issue
from {{ ref('int_claim_data_quality_violations') }} as violations
left join {{ ref('dq_rule_catalog') }} as catalog
    on violations.rule_id = catalog.rule_id
where catalog.rule_id is null
