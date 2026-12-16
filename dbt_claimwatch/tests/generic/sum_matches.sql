{#
  Financial reconciliation: the column total on the model must equal the
  total of compare_column on compare_model (optionally filtered), to the cent.
#}
{% test sum_matches(model, column_name, compare_model, compare_column, compare_filter='1 = 1', model_filter='1 = 1') %}
with model_total as (
    select coalesce(sum({{ column_name }}), 0) as total from {{ model }} where {{ model_filter }}
),

compare_total as (
    select coalesce(sum({{ compare_column }}), 0) as total from {{ compare_model }} where {{ compare_filter }}
)

select
    model_total.total as model_total,
    compare_total.total as compare_total
from model_total
cross join compare_total
where abs(model_total.total - compare_total.total) >= 0.01
{% endtest %}
