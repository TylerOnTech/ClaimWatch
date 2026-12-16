# ADR 0002: Layered dbt architecture

* Status: Accepted
* Date: 2026-12-16

## Context

Claims data needs cleaning (casing, whitespace, codes), validation against
business rules, and aggregation for several audiences. Mixing these concerns
in one model makes defects hard to trace and the rules hard to audit.

## Decision

| Layer | Does | Does not |
|---|---|---|
| Staging (views) | Rename, cast, trim, normalize codes; one model per source table | Filter rows, join, apply business rules |
| Intermediate (tables) | Validate records, build lifecycles and ledgers, log violations, assign dispositions | Serve stakeholders directly |
| Facts and dimensions | Trusted, reporting-eligible records at a declared grain with surrogate keys | Contain quarantined records |
| Marts | Aggregates for named audiences (claims operations, finance, data quality) | Re-implement validation logic |

Every model declares its grain in `config.meta.grain`. Intermediate and mart
models also state it in a header comment.

## Consequences

* Staging keeps every source record, so every defect reaches validation and
  can be counted. Nothing is lost silently.
* Validation logic lives in three intermediate models, which are the only
  place a rule needs to be read or changed.
* There are more models (33) than a minimal pipeline would need. Each is
  small and single-purpose.
