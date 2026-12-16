-- Grain: one row per data quality rule (rule_id).
-- Rendered from the dq_rules() macro, the single definition of every rule.

{% for rule in dq_rules() %}
    select
        '{{ rule.rule_id }}' as rule_id,
        '{{ rule.rule_name }}' as rule_name,
        '{{ rule.rule_category }}' as rule_category,
        '{{ rule.severity }}' as severity,
        '{{ rule.rule_type }}' as rule_type,
        '{{ rule.severity }}' in ({{ quarantine_severity_list() }}) as is_quarantining,
        '{{ rule.source_table }}' as source_table,
        '{{ rule.model }}' as validation_model,
        '{{ rule.flag }}' as flag_column,
        '{{ rule.expected_condition }}' as expected_condition,
        '{{ rule.recommended_action }}' as recommended_action
    {% if not loop.last %}union all{% endif %}
{% endfor %}
