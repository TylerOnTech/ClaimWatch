# Architecture decision records

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-bigquery-primary-duckdb-local.md) | BigQuery is the primary warehouse; DuckDB runs the same models locally and in CI | Accepted |
| [0002](0002-layered-dbt-architecture.md) | Staging, intermediate, and mart layers with one responsibility each | Accepted |
| [0003](0003-quarantine-instead-of-silent-filtering.md) | Quarantine defective records and publish them as exceptions instead of filtering them | Accepted |
| [0004](0004-aggregate-before-joining-transactions.md) | Aggregate payments and reserves to claim grain before joining | Accepted |
| [0005](0005-incremental-payments-with-lookback.md) | Build payments incrementally with an extract-time lookback window | Accepted |
| [0006](0006-fixed-precision-money.md) | Store money as fixed-precision decimals end to end | Accepted |
