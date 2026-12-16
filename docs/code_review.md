# Code review notes

Two reviews are written up here. The first is a real defect found during
development. The second is a constructed example of the most common
claims-reporting bug, measured against this project's data. It is a teaching
example and is not part of any model.

## 1. Real defect: reserve postings out of order (generator)

**Found by:** the detection evaluation (`make evaluate PROFILE=full`).

**Symptom.** On the first full-profile run, DQ016 (negative case reserve
balance) flagged two reserve transactions that the injector had not touched.
The evaluation reported them as false positives: record-level precision was
below 1.0 while recall was 1.0.

**Diagnosis.** Both claims had an INITIAL reserve and a CLOSE posted on the
same calendar day. The generator chose a random time of day for each posting
independently, so in these two cases the CLOSE (−X) was timestamped *before*
the INITIAL (+X). The ledger, ordered by `transaction_ts`, went from 0 to −X
and back to 0, and DQ016 correctly flagged the transition. The SQL rule was
right. The synthetic source data broke an invariant that a real system of
record enforces.

**Fix** (`claimwatch/generator.py`, `_reserve`): a posting whose timestamp is
not after the claim's previous posting is moved to 5–90 minutes after it.

```python
ts = self.at_time(d)
# Reserve changes on the same day must stay in posting order; a random
# time-of-day alone could place a CLOSE before its INITIAL.
if sim.reserves and ts <= sim.reserves[-1]["transaction_ts"]:
    ts = sim.reserves[-1]["transaction_ts"] + dt.timedelta(minutes=self.rng.randint(5, 90))
```

**Result.** After regenerating, the full-profile evaluation shows 1,650
injected, 1,650 detected, and 0 false positives.

**Test gap and regression test.** The existing pytest check (the clean
baseline's reserve balance never goes negative) did not catch this bug. The
tests use the 1,000-claim `ci` profile, and the defect occurred in 2 of
25,000 claims. Disabling the fix leaves that test green. A targeted test,
`test_same_day_reserve_postings_keep_their_order`, now forces the failing
case: two same-day postings whose random times are reversed. It fails
without the fix and passes with it.

**Lessons.**

* An evaluation against ground truth catches bugs in the ground truth, not
  just in the detector. A false positive is worth investigating before it is
  dismissed.
* Invariant checks on small samples miss rare defects. Rare-event logic needs
  a test that constructs the event directly.

## 2. Example: fan-out join double counts claim financials

This review uses a plausible pull request that adds claim-level paid and
reserve amounts to a claim listing.

### Proposed SQL (rejected)

```sql
select
    claims.claim_id,
    sum(case when payments.cost_category = 'LOSS' then payments.amount else 0 end)
        as net_loss_paid,
    sum(reserves.amount) as outstanding_case_reserve
from fct_claims as claims
left join fct_claim_payments as payments
    on claims.claim_id = payments.claim_id
left join fct_claim_reserve_transactions as reserves
    on claims.claim_id = reserves.claim_id
group by claims.claim_id
```

### Review comment

> Both transaction tables are one-to-many from claims, so this join produces
> one row per (payment, reserve transaction) pair. A claim with 3 payments
> and 4 reserve changes yields 12 rows: every payment is summed 4 times and
> every reserve change 3 times. The output still has one row per claim, so
> `unique` on `claim_id` passes and the bug is invisible to the grain tests.
>
> Aggregate each transaction table to claim grain first, then join the two
> one-row-per-claim results. That is the pattern `int_claim_financials` uses.

### Measured impact

The rejected query was run against the full-profile DuckDB build and
compared with `fct_claims`, which uses the aggregate-first pattern. The data
is synthetic.

| | Rejected query | `fct_claims` | Overstatement |
|---|---:|---:|---:|
| Net loss paid | $577,084,852.40 | $241,601,355.92 | 2.39× |
| Outstanding case reserve | $44,618,516.69 | $30,945,031.95 | 1.44× |
| Claims with a wrong net loss paid | 19,485 of 23,900 | | |

Most claims carry several payments and several reserve changes, so the
inflation is large. It is not uniform, though: a claim with exactly one
reserve transaction has a correct paid amount, so spot checks on simple claims
pass.

### Corrected SQL

```sql
with payment_totals as (
    select
        claim_id,
        sum(case when cost_category = 'LOSS' then amount else 0 end) as net_loss_paid
    from fct_claim_payments
    group by claim_id
),

reserve_totals as (
    select
        claim_id,
        sum(amount) as outstanding_case_reserve
    from fct_claim_reserve_transactions
    group by claim_id
)

select
    claims.claim_id,
    coalesce(payment_totals.net_loss_paid, 0) as net_loss_paid,
    coalesce(reserve_totals.outstanding_case_reserve, 0) as outstanding_case_reserve
from fct_claims as claims
left join payment_totals
    on claims.claim_id = payment_totals.claim_id
left join reserve_totals
    on claims.claim_id = reserve_totals.claim_id
```

### Guardrails in this project

* `assert_claim_financials_reconcile_to_transactions` compares each claim's
  totals with the sum of its transactions and fails on any difference. Had
  the rejected pattern been used in `int_claim_financials`, this test would
  have failed for every inflated claim.
* `sum_matches` tests check that `mart_claims_financials` totals equal the
  transaction facts.
* `assert_kpi_summary_reconciles_to_fct_claims` checks that the rolled-up KPIs
  equal the claim-level facts.
* [ADR 0004](decisions/0004-aggregate-before-joining-transactions.md) records
  the rule.

## 3. Smaller issues found during development

| Issue | Where | Resolution |
|---|---|---|
| Ambiguous `claim_id` in a join failed to compile | `int_record_dispositions` | Qualified as `claims.claim_id`. |
| Unquoted YAML descriptions containing `: ` broke parsing | model YAML | Quoted; descriptions are now checked by `dbt parse` in CI. |
| Unit test expected rows listed different column sets, which dbt rejects | `_unit_tests.yml` | Every expected row lists the same columns. |
| A shared column glossary labelled adjusters' `home_state_code` as the customer's | adjuster model YAML | Corrected; the data dictionary is regenerated from the YAML. |
| Error messages told users to run `make generate` when raw files come from the inject step | `io.py`, `loaders.py`, `evaluation.py` | Now point to `make data`. |
| Top-level `meta` on models is deprecated in dbt 1.12 | model YAML | Moved under `config`. |
