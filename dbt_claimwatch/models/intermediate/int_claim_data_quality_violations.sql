-- Grain: one row per (rule_id, source_record_id): each rule violation detected
-- on an extracted source record. A record that breaks several rules appears
-- once per rule; record-level rollups live in int_record_dispositions.
--
-- Detection is driven only by business rules over source data. The synthetic
-- defect manifest is never read by dbt.

with violations as (
    {{ dq_violations_union() }}
)

select
    {{ dbt_utils.generate_surrogate_key(['rule_id', 'source_table', 'source_record_id']) }} as exception_id,
    rule_id,
    rule_name,
    rule_category,
    severity,
    {{ severity_rank('severity') }} as severity_rank,
    rule_type,
    severity in ({{ quarantine_severity_list() }}) as is_quarantining,
    source_table,
    source_record_id,
    natural_key,
    claim_id,
    policy_id,
    source_system,
    batch_id,
    concat(rule_name, ': ', coalesce(observed_value, 'n/a')) as exception_description,
    observed_value,
    expected_condition,
    recommended_action,
    {{ dbt.current_timestamp() }} as detected_at
from violations
