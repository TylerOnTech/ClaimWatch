{#
  Guards against row multiplication (fan-out) and silent row loss: the model
  must have exactly as many rows as the comparison relation, optionally
  filtered.
#}
{% test row_count_matches(model, compare_model, compare_filter='1 = 1') %}
with model_rows as (
    select count(*) as row_count from {{ model }}
),

expected_rows as (
    select count(*) as row_count from {{ compare_model }} where {{ compare_filter }}
)

select
    model_rows.row_count as model_row_count,
    expected_rows.row_count as expected_row_count
from model_rows
cross join expected_rows
where model_rows.row_count != expected_rows.row_count
{% endtest %}
