{#
  Fails for rows where column_name is earlier than compare_column.
  Rows where either side is null are not evaluated.
#}
{% test not_before(model, column_name, compare_column) %}
select
    {{ column_name }} as checked_value,
    {{ compare_column }} as compare_value
from {{ model }}
where {{ column_name }} < {{ compare_column }}
{% endtest %}
