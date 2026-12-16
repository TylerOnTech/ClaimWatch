# ADR 0005: Incremental payments with an extract-time lookback window

* Status: Accepted
* Date: 2026-12-16

## Context

Payments are the highest-volume transactional table and grow every month.
Rebuilding them in full each run costs more on BigQuery as history grows.
Source extracts can also arrive late: about 3% of synthetic records are
extracted 5–40 days after the event.

## Decision

* `fct_claim_payments` is incremental with `unique_key = payment_id`.
* Each run reprocesses records whose `extracted_at` is within
  `payment_lookback_days` (default 3) of the latest extract already loaded.
  The filter is on extraction time, not payment date, so a late-arriving old
  payment is still picked up.
* Strategy: `merge` on BigQuery (partitioned by month of `payment_date`,
  clustered by `claim_id`) and `delete+insert` on DuckDB.
* The raw BigQuery tables are partitioned by `MONTH(_extracted_at)`, which
  matches the incremental filter.

## Consequences

* Reruns are idempotent: re-processing the window replaces rows instead of
  duplicating them. This was verified on DuckDB by deleting the latest two
  days of rows and rerunning; the row count and totals returned to the
  full-refresh values, and the uniqueness tests passed.
* **Limitation.** A payment loaded in an earlier run is not re-evaluated if
  its eligibility changes later, for example when its claim is quarantined by
  a later correction. Those changes need `dbt build --full-refresh`, which
  `make build` runs. A production deployment would schedule a periodic full
  refresh or widen the window.
* Reserve transactions stay a full-refresh table. The running balance window
  needs the whole claim ledger, and an incremental version would need a
  claim-level rebuild.
