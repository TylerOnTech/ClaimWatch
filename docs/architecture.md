# Architecture

## Flow

```mermaid
flowchart LR
    subgraph python["Python (claimwatch package)"]
        CFG[config/claimwatch.yml] --> GEN[generate_data.py<br/>clean baseline]
        GEN --> INJ[inject_defects.py<br/>defects + manifest]
    end
    INJ -->|Parquet| RAW
    INJ -.->|defect_manifest.csv<br/>never read by dbt| EVAL
    subgraph wh["Warehouse: BigQuery (primary) or DuckDB (local)"]
        RAW[(claimwatch_raw<br/>8 raw tables)] --> STG[staging<br/>8 views]
        SEEDS[(reference seeds)] --> INT
        STG --> INT[intermediate<br/>validation, lifecycle,<br/>ledgers, dispositions]
        INT --> DQ[data_quality marts<br/>catalog, exceptions, trends]
        INT --> FCT[facts + dimensions<br/>reportable records only]
        FCT --> RPT[reporting marts<br/>KPIs, operations,<br/>financials, adjusters]
    end
    DQ --> EVAL[evaluate_detection.py<br/>precision / recall]
    RPT --> DASH[Streamlit dashboard]
    DQ --> DASH
```

Loaders: `load_duckdb.py` (local) and `load_bigquery.py` (cloud) write the same
raw tables with the same explicit schema from `claimwatch/schemas.py`. dbt
selects the adapter through `CLAIMWATCH_DBT_TARGET` (`local`, `dev`, `ci`).

## Layers

| Layer | Schema suffix | Materialization | Responsibility |
|---|---|---|---|
| Raw | `claimwatch_raw` | tables (loader) | Source extracts as delivered, plus `_source_system`, `_source_record_id`, `_batch_id`, `_extracted_at`, `_ingested_at`. Defects intact. |
| Seeds | `_reference` | seeds | Coverage types, cause/coverage compatibility, states. |
| Staging | `_staging` | views | One model per raw table: rename, cast, trim, normalize codes. No filtering and no business rules, so every defective record survives to be evaluated. |
| Intermediate | `_intermediate` | tables | Validation flags per record, status lifecycle, payment sign and limit reconciliation, reserve ledger with running balances, the violation log, and one disposition per record. |
| Dimensions and facts | `_marts` | tables; `fct_claim_payments` incremental | The trusted dimensional model. Facts contain reporting-eligible records only. |
| Reporting marts | `_reporting` | tables | Stakeholder aggregates read by the dashboard. |
| Data quality marts | `_data_quality` | tables | Rule catalog, exception explorer dataset, rule summary, batch trends. |

Schema names are the target schema plus the suffix: `claimwatch_staging` on
DuckDB, `claimwatch_dev_staging` on the BigQuery `dev` target.

## Model inventory

33 models, 3 seeds, 8 sources.

* **Staging (8):** `stg_customers`, `stg_policies`, `stg_policy_coverages`,
  `stg_claims`, `stg_claim_payments`, `stg_claim_reserve_transactions`,
  `stg_claim_status_history`, `stg_adjusters`.
* **Intermediate (8):** `int_claim_lifecycle`, `int_policy_coverage_validation`,
  `int_claims_validated`, `int_claim_payment_reconciliation`,
  `int_claim_reserve_balances`, `int_claim_data_quality_violations`,
  `int_record_dispositions`, `int_claim_financials`.
* **Dimensions (5):** `dim_customer`, `dim_policy`, `dim_coverage`,
  `dim_adjuster`, `dim_date`.
* **Facts (3):** `fct_claims`, `fct_claim_payments`,
  `fct_claim_reserve_transactions`.
* **Reporting marts (5):** `mart_claims_overview`, `mart_claims_kpi_summary`,
  `mart_claims_operations`, `mart_claims_financials`,
  `mart_adjuster_performance`.
* **Data quality marts (4):** `dq_rule_catalog`, `mart_claims_quality_exceptions`,
  `mart_claims_data_quality`, `mart_claims_quality_trends`.

Column-level documentation for every model is in the
[data dictionary](data_dictionary.md), generated from the dbt catalog.

## Record flow through quality control

```mermaid
flowchart TD
    R[extracted record] --> V{validation flags<br/>25 rules}
    V -->|critical / high| Q[quarantined]
    V -->|medium / low only| W[warning]
    V -->|none| C[clean]
    W --> P{parent claim<br/>reportable?}
    C --> P
    P -->|no| X1[excluded_parent_claim]
    P -->|yes| H{claim on<br/>financial hold?}
    H -->|yes, transaction| X2[excluded_financial_hold]
    H -->|no| F[facts and marts]
    Q --> E[exception explorer]
    X1 --> E2[counted as excluded<br/>in quality trends]
    X2 --> E2
```

`int_record_dispositions` assigns exactly one status to every evaluated record;
`assert_every_staged_record_has_one_disposition` proves no record is dropped
or duplicated between staging and reporting, and
`assert_quarantined_records_excluded_from_facts` proves no quarantined record
reaches a fact. Claim headers are never placed on hold: a held claim stays in
`fct_claims` with null financials. See
[data quality rules](data_quality_rules.md).

## Key design decisions

| Decision | Record |
|---|---|
| BigQuery primary, DuckDB for local and CI | [ADR 0001](decisions/0001-bigquery-primary-duckdb-local.md) |
| Staging / intermediate / marts layering | [ADR 0002](decisions/0002-layered-dbt-architecture.md) |
| Quarantine and report defects rather than filter them | [ADR 0003](decisions/0003-quarantine-instead-of-silent-filtering.md) |
| Aggregate transactions to claim grain before joining | [ADR 0004](decisions/0004-aggregate-before-joining-transactions.md) |
| Incremental payments with a lookback window | [ADR 0005](decisions/0005-incremental-payments-with-lookback.md) |
| Fixed-precision decimal money | [ADR 0006](decisions/0006-fixed-precision-money.md) |

## Portability

Models are written once and run on both engines. Engine differences are
isolated in `macros/cross_database.sql`, which dispatches on the adapter:

| Macro | BigQuery | DuckDB |
|---|---|---|
| `money_type()` | `NUMERIC` | `DECIMAL(18,2)` |
| `median(x)` | `APPROX_QUANTILES(x, 100)[OFFSET(50)]` | `MEDIAN(x)` |
| `add_days`, `timestamp_add_days` | `DATE_ADD` / `TIMESTAMP_ADD` | date + integer / `to_days()` interval |
| `days_between` | `dbt.datediff` | `dbt.datediff` |

Incremental strategy, partitioning, and clustering are also set per adapter
in model config (see [ADR 0005](decisions/0005-incremental-payments-with-lookback.md)).

On BigQuery, raw claims, payments, reserve transactions, and status history are
partitioned by `MONTH(_extracted_at)` and clustered by `claim_id` (payments by
`claim_id, payment_id`), which matches the incremental filter and the common
join key.
The transaction facts are partitioned by month of payment or transaction date
and clustered by `claim_id`.

## Testing layers

| Layer | Tool | What it proves |
|---|---|---|
| Python unit tests (51) | pytest | Generator determinism, schema compliance, referential integrity and business rules in the clean baseline, injector accuracy, loader rerun safety, evaluation math, dashboard pages render. |
| dbt unit tests (6) | dbt | Model logic on hand-built inputs: financial aggregation, reserve balance transitions, payment dedupe/sign/limit logic, dispositions, lifecycle, claim validation. |
| dbt data tests (268) | dbt generic and singular | Keys, relationships, accepted values, sign conventions, reconciliation between layers, traceability. 13 source-defect tests on staging run at `warn` because the raw data is defective by design. |
| Detection evaluation | `evaluate_detection.py` | Detected exceptions against the injected-defect manifest. |
| Lint | ruff, sqlfluff | Python and SQL style. |
