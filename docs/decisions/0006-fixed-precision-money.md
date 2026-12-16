# ADR 0006: Fixed-precision decimals for money

* Status: Accepted
* Date: 2026-12-16

## Context

Binary floating point cannot represent most cent amounts exactly. Summing
tens of thousands of payments in FLOAT64 produces totals that differ in the
cents from the source and between engines, which breaks exact reconciliation
tests and erodes trust in financial reports.

## Decision

* The generator produces Python `Decimal` values rounded to cents.
* Raw tables store money as `NUMERIC` on BigQuery and `DECIMAL(18,2)` on
  DuckDB, from the shared schema definition.
* Models cast money with the `to_money()` macro and never cast it to float.
  The one exception is the anomaly rule DQ022, which compares a payment with
  the mean and standard deviation of its coverage in floating point. These are
  statistics for a threshold, not reported amounts.

## Consequences

* Reconciliation tests can compare totals for exact equality.
* DuckDB widens sums of `DECIMAL(18,2)` to `DECIMAL(38,2)`; BigQuery `NUMERIC`
  sums stay `NUMERIC`. Both are exact.
* The dashboard converts decimals to floats only for plotting.
