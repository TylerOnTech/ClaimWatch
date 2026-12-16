from __future__ import annotations

import dataclasses
from collections import Counter, defaultdict
from decimal import Decimal

import pyarrow.parquet as pq

from claimwatch import reference as ref
from claimwatch.generator import generate_baseline
from claimwatch.io import read_tables, write_tables
from claimwatch.schemas import RAW_TABLES

VALID_PAYMENT_SIGNS = {
    "INDEMNITY": 1,
    "EXPENSE": 1,
    "SUBROGATION_RECOVERY": -1,
    "SALVAGE_RECOVERY": -1,
    "VOID": -1,
}


def norm(value):
    return value.strip().upper().replace(" ", "_") if value is not None else None


def test_generation_is_deterministic_for_a_seed(ci_config, baseline):
    again = generate_baseline(ci_config)
    for name in RAW_TABLES:
        assert again[name] == baseline[name], f"{name} differs between runs with the same seed"


def test_different_seed_changes_output(ci_config, baseline):
    other = generate_baseline(dataclasses.replace(ci_config, seed=ci_config.seed + 1))
    assert other["raw_claims"] != baseline["raw_claims"]


def test_rows_match_explicit_schema(baseline, tmp_path):
    for name, spec in RAW_TABLES.items():
        for row in baseline[name][:50]:
            assert list(row) == list(row) and set(row) == set(spec.column_names), name
    write_tables(baseline, tmp_path)
    for name, spec in RAW_TABLES.items():
        assert pq.read_schema(tmp_path / f"{name}.parquet") == spec.arrow_schema()
    round_trip = read_tables(tmp_path)
    assert (
        round_trip["raw_claim_payments"][0]["amount"] == baseline["raw_claim_payments"][0]["amount"]
    )


def test_configured_volumes(ci_config, baseline):
    v = ci_config.volumes
    assert len(baseline["raw_customers"]) == v.customers
    assert len(baseline["raw_policies"]) == v.policies
    assert len(baseline["raw_claims"]) == v.claims
    assert len(baseline["raw_adjusters"]) == v.adjusters
    # transactional volumes are derived from claim lifecycles
    assert len(baseline["raw_claim_payments"]) > v.claims
    assert len(baseline["raw_claim_status_history"]) > 2 * v.claims


def test_natural_and_source_record_keys_are_unique(baseline):
    keys = {
        "raw_customers": "customer_id",
        "raw_policies": "policy_id",
        "raw_policy_coverages": "coverage_id",
        "raw_claims": "claim_id",
        "raw_claim_payments": "payment_id",
        "raw_claim_reserve_transactions": "reserve_transaction_id",
        "raw_claim_status_history": "status_history_id",
        "raw_adjusters": "adjuster_id",
    }
    for table, key in keys.items():
        rows = baseline[table]
        assert len({r[key] for r in rows}) == len(rows), f"{table}.{key} not unique"
        assert len({r["_source_record_id"] for r in rows}) == len(rows)


def test_baseline_referential_integrity(baseline):
    customers = {r["customer_id"] for r in baseline["raw_customers"]}
    policies = {r["policy_id"]: r for r in baseline["raw_policies"]}
    coverages = {r["coverage_id"]: r for r in baseline["raw_policy_coverages"]}
    adjusters = {r["adjuster_id"] for r in baseline["raw_adjusters"]}
    claims = {r["claim_id"] for r in baseline["raw_claims"]}

    assert all(p["customer_id"] in customers for p in policies.values())
    assert all(c["policy_id"] in policies for c in coverages.values())
    for c in baseline["raw_claims"]:
        assert c["policy_id"] in policies
        assert coverages[c["coverage_id"]]["policy_id"] == c["policy_id"]
        assert c["adjuster_id"] is None or c["adjuster_id"] in adjusters
    for table in (
        "raw_claim_payments",
        "raw_claim_reserve_transactions",
        "raw_claim_status_history",
    ):
        assert all(r["claim_id"] in claims for r in baseline[table]), table


def test_baseline_claims_satisfy_business_rules(ci_config, baseline):
    policies = {r["policy_id"]: r for r in baseline["raw_policies"]}
    coverages = {r["coverage_id"]: r for r in baseline["raw_policy_coverages"]}
    compat = ref.compatible_coverages()
    for c in baseline["raw_claims"]:
        p = policies[c["policy_id"]]
        assert p["effective_date"] <= c["loss_date"] < p["expiration_date"]
        assert ci_config.history_start_date <= c["loss_date"] <= ci_config.as_of_date
        assert c["loss_date"] <= c["reported_date"] <= ci_config.as_of_date
        status = norm(c["claim_status"])
        assert status in ref.CLAIM_STATUSES
        assert (status == "CLOSED") == (c["closed_date"] is not None)
        if c["closed_date"]:
            assert c["closed_date"] >= c["reported_date"]
        code = coverages[c["coverage_id"]]["coverage_code"]
        assert code in compat[(p["product_code"], norm(c["loss_cause"]))]
        if status in ("OPEN", "IN_REVIEW", "REOPENED"):
            assert c["adjuster_id"] is not None


def test_baseline_status_history_matches_claim_header(baseline):
    latest = {}
    for h in sorted(baseline["raw_claim_status_history"], key=lambda h: h["status_effective_ts"]):
        latest[h["claim_id"]] = h["status"]
    for c in baseline["raw_claims"]:
        assert latest[c["claim_id"]] == norm(c["claim_status"])


def test_baseline_payment_signs_and_voids(baseline):
    payments = {p["payment_id"]: p for p in baseline["raw_claim_payments"]}
    for p in payments.values():
        sign = VALID_PAYMENT_SIGNS[norm(p["payment_type"])]
        assert p["amount"] * sign > 0, p
        if norm(p["payment_type"]) == "VOID":
            original = payments[p["original_payment_id"]]
            assert original["claim_id"] == p["claim_id"]
            assert -p["amount"] <= original["amount"]
            assert original["payment_date"] <= p["payment_date"]


def test_amounts_are_fixed_precision_decimals(baseline):
    for p in baseline["raw_claim_payments"]:
        assert isinstance(p["amount"], Decimal)
        assert p["amount"] == p["amount"].quantize(Decimal("0.01"))


def test_baseline_reserves_never_negative_and_closed_claims_are_zero(baseline):
    by_claim = defaultdict(list)
    for r in baseline["raw_claim_reserve_transactions"]:
        by_claim[r["claim_id"]].append(r)
    status = {c["claim_id"]: norm(c["claim_status"]) for c in baseline["raw_claims"]}
    for claim_id, txns in by_claim.items():
        balance = Decimal("0")
        for r in sorted(txns, key=lambda r: (r["transaction_ts"], r["reserve_transaction_id"])):
            balance += r["amount"]
            assert balance >= 0, f"negative reserve on {claim_id}"
        if status[claim_id] == "CLOSED":
            assert balance == 0, f"closed claim {claim_id} carries reserve {balance}"


def test_baseline_loss_payments_stay_within_limits(baseline):
    claims = {c["claim_id"]: c for c in baseline["raw_claims"]}
    coverages = {r["coverage_id"]: r for r in baseline["raw_policy_coverages"]}
    paid = Counter()
    for p in baseline["raw_claim_payments"]:
        if p["cost_category"] == "LOSS":
            paid[p["claim_id"]] += p["amount"]
    for claim_id, total in paid.items():
        limit = coverages[claims[claim_id]["coverage_id"]]["limit_amount"]
        if limit is not None:
            assert total <= limit


def test_all_states_and_products_are_represented(baseline):
    assert {p["product_code"] for p in baseline["raw_policies"]} == set(ref.PRODUCTS)
    assert {p["state_code"] for p in baseline["raw_policies"]} == set(ref.state_codes())


def test_same_day_reserve_postings_keep_their_order(ci_config, monkeypatch):
    """Regression: a CLOSE posted on the same day as its INITIAL could get an
    earlier random time of day, so the ledger briefly went negative and DQ016
    raised a false positive (found by the detection evaluation on the full
    profile)."""
    import datetime as dt
    from types import SimpleNamespace

    from claimwatch.generator import UTC, BaselineGenerator

    gen = BaselineGenerator(ci_config)
    times = iter(
        [
            dt.datetime(2024, 5, 1, 16, 0, tzinfo=UTC),  # INITIAL, late in the day
            dt.datetime(2024, 5, 1, 9, 0, tzinfo=UTC),  # CLOSE, earlier time of day
        ]
    )
    monkeypatch.setattr(gen, "at_time", lambda d, hour=None: next(times))
    sim = SimpleNamespace(reserves=[], seq=1)
    gen._reserve(sim, "INITIAL", 1000.0, dt.date(2024, 5, 1))
    gen._reserve(sim, "CLOSE", -1000.0, dt.date(2024, 5, 1))
    first, second = (r["transaction_ts"] for r in sim.reserves)
    assert dt.timedelta(minutes=5) <= second - first <= dt.timedelta(minutes=90)
