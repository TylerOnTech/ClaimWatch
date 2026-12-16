# ADR 0001: BigQuery primary, DuckDB for local development and CI

* Status: Accepted
* Date: 2026-12-16

## Context

The target platform for the warehouse is BigQuery. Building and testing every
change against BigQuery requires a GCP project, credentials in CI, and spend
for each run, and it makes the project impossible to run for anyone without
an account. The models are standard SQL apart from a few functions and the
incremental and partitioning configuration.

## Decision

* BigQuery is the primary target (`dev` and `ci` dbt targets, OAuth through
  Application Default Credentials).
* DuckDB (`local` target) runs the identical models for local development, the
  default demo, and the CI workflow.
* Engine differences are confined to `macros/cross_database.sql` (dispatched
  on the adapter) and to adapter-conditional model config (incremental
  strategy, partitioning, clustering). Models contain no engine-specific SQL.
* Both loaders build tables from one schema definition (`claimwatch/schemas.py`)
  so raw types match on both engines.

## Consequences

* CI is fast, free, and needs no secrets. The full pipeline runs on every push.
* BigQuery-only behavior (`APPROX_QUANTILES`, `merge`, partition pruning,
  NUMERIC precision) is not exercised in CI. A manual `bigquery-integration`
  workflow covers it once a project is configured. As of this ADR the BigQuery
  path has not been run against a live project (see `docs/deployment.md`).
* BigQuery medians are approximate and DuckDB medians exact. Median metrics
  can differ slightly between engines. This is documented in
  `docs/business_metrics.md`.
