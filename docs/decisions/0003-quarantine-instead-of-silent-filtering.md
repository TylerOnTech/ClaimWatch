# ADR 0003: Quarantine defective records instead of filtering them

* Status: Accepted
* Date: 2026-12-16

## Context

A common pattern is a `where` clause in staging that drops bad rows. That
makes reported totals look clean, but nobody can see what was excluded, how
much money it represents, or whether the source is getting worse. For claims,
an excluded payment is a financial reconciliation difference that someone
must explain.

## Decision

* Every evaluated record (claims, payments, reserve transactions) gets exactly
  one disposition in `int_record_dispositions`: `quarantined`, `warning`,
  `clean`, `excluded_parent_claim`, or `excluded_financial_hold`.
* Critical and high exceptions quarantine the record. The threshold is the
  `quarantine_severities` variable. Medium and low exceptions are warnings: the
  record is reported and the warning count is carried on the fact.
* Transactions inherit exclusion from their claim. A transaction whose claim
  is quarantined or does not exist is excluded.
* **Financial hold.** If any transaction on a claim is quarantined by a
  non-uniqueness rule, the claim's other transactions are withheld and its
  financial measures are null. The claim header stays reportable for counts
  and lifecycle metrics. Re-sent duplicates do not cause a hold, because the
  first-seen copy is authoritative.
* Every exception is published with its rule, observed value, expected
  condition, and recommended action (`mart_claims_quality_exceptions`), and
  record-level trends are published by batch.

## Alternatives considered

* **Drop the bad transaction and keep the rest of the claim's ledger.**
  Rejected: the claim's paid and reserve figures would be wrong, with nothing
  to show it.
* **Quarantine the whole claim when any transaction is bad.** Rejected: claim
  counts and cycle-time metrics would lose valid claims over a payment-system
  issue.

## Consequences

* Totals exclude held claims entirely. The dashboard shows the number of held
  claims next to the financial KPIs so the exclusion is visible.
* Singular tests prove that every staged record has one disposition and that
  no quarantined record reaches a fact table.
* Incremental payments do not pick up a hold that starts after the payment
  was loaded, unless the build is a full refresh (see ADR 0005).
