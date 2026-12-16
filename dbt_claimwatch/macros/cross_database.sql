{#
  Small adapter-dispatched helpers. BigQuery is the primary target; the
  default implementations cover DuckDB for the local execution path.
#}

{# Fixed-precision money type. BigQuery NUMERIC is exact decimal (38,9). #}
{% macro money_type() %}{{ return(adapter.dispatch('money_type', 'claimwatch')()) }}{% endmacro %}
{% macro bigquery__money_type() %}numeric{% endmacro %}
{% macro default__money_type() %}decimal(18, 2){% endmacro %}

{% macro to_money(expression) %}cast({{ expression }} as {{ claimwatch.money_type() }}){% endmacro %}

{# Add an integer number of days to a DATE and return a DATE. #}
{% macro add_days(date_expression, days) %}{{ return(adapter.dispatch('add_days', 'claimwatch')(date_expression, days)) }}{% endmacro %}
{% macro bigquery__add_days(date_expression, days) %}date_add({{ date_expression }}, interval {{ days }} day){% endmacro %}
{% macro default__add_days(date_expression, days) %}cast({{ date_expression }} + {{ days }} as date){% endmacro %}

{# Add an integer number of days to a TIMESTAMP and return a TIMESTAMP. #}
{% macro timestamp_add_days(ts_expression, days) %}{{ return(adapter.dispatch('timestamp_add_days', 'claimwatch')(ts_expression, days)) }}{% endmacro %}
{% macro bigquery__timestamp_add_days(ts_expression, days) %}timestamp_add({{ ts_expression }}, interval {{ days }} day){% endmacro %}
{% macro default__timestamp_add_days(ts_expression, days) %}({{ ts_expression }} + to_days(cast({{ days }} as integer))){% endmacro %}

{# Whole days from start_date to end_date (end minus start). #}
{% macro days_between(start_date, end_date) %}{{ dbt.datediff(start_date, end_date, 'day') }}{% endmacro %}

{# First day of the month as a DATE. #}
{% macro month_start(date_expression) %}cast({{ dbt.date_trunc('month', date_expression) }} as date){% endmacro %}

{# Median. BigQuery has no exact median aggregate; APPROX_QUANTILES is used
   and documented as approximate. #}
{% macro median(expression) %}{{ return(adapter.dispatch('median', 'claimwatch')(expression)) }}{% endmacro %}
{% macro bigquery__median(expression) %}approx_quantiles({{ expression }}, 100)[offset(50)]{% endmacro %}
{% macro default__median(expression) %}median({{ expression }}){% endmacro %}

{% macro safe_divide(numerator, denominator) %}
    case when {{ denominator }} is null or {{ denominator }} = 0 then null
         else {{ numerator }} / {{ denominator }} end
{% endmacro %}

{# Trim, upper-case, and snake-case a categorical code; blank becomes null. #}
{% macro normalize_code(column) %}nullif(upper(replace(trim({{ column }}), ' ', '_')), ''){% endmacro %}

{# Trim an identifier; blank becomes null. #}
{% macro clean_id(column) %}nullif(trim({{ column }}), ''){% endmacro %}

{# The configured reporting as-of date as a DATE literal. #}
{% macro as_of_date() %}cast('{{ var("as_of_date") }}' as date){% endmacro %}

{% macro severity_rank(severity_column) %}
    case {{ severity_column }}
        when 'critical' then 1
        when 'high' then 2
        when 'medium' then 3
        when 'low' then 4
    end
{% endmacro %}

{% macro quarantine_severity_list() %}
    {%- for s in var('quarantine_severities') -%}'{{ s }}'{% if not loop.last %}, {% endif %}{%- endfor -%}
{% endmacro %}
