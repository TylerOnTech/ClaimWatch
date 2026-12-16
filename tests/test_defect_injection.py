from __future__ import annotations

import dataclasses
from collections import Counter, defaultdict
from decimal import Decimal

from claimwatch.config import DEFECT_TYPES
from claimwatch.defects import inject_defects

APPENDED_TYPES = {
    "duplicate_claim_id",
    "duplicate_payment_id",
    "orphaned_payment",
    "orphaned_reserve_transaction",
}


def index(rows):
    return {r["_source_record_id"]: r for r in rows}


def norm(value):
    return value.strip().upper().replace(" ", "_") if value is not None else None


def test_every_defect_type_is_injected(injected):
    _, manifest = injected
    assert {m["defect_type"] for m in manifest} == set(DEFECT_TYPES)


def test_injected_counts_follow_configured_rates(ci_config, baseline, injected):
    _, manifest = injected
    counts = Counter(m["defect_type"] for m in manifest)
    sizes = {
        "raw_claims": len(baseline["raw_claims"]),
        "raw_claim_payments": len(baseline["raw_claim_payments"]),
        "raw_claim_reserve_transactions": len(baseline["raw_claim_reserve_transactions"]),
    }
    table_of = {m["defect_type"]: m["source_table"] for m in manifest}
    for defect_type, n in counts.items():
        expected = max(1, round(ci_config.defect_rates[defect_type] * sizes[table_of[defect_type]]))
        assert abs(n - expected) <= 1, defect_type


def test_manifest_points_at_existing_unique_records(injected):
    raw, manifest = injected
    keys = [(m["source_table"], m["source_record_id"]) for m in manifest]
    assert len(keys) == len(set(keys)), "each injected record carries exactly one defect"
    for table, record_id in keys:
        assert record_id in index(raw[table])
    assert len({m["defect_id"] for m in manifest}) == len(manifest)


def test_baseline_is_not_mutated(ci_config, baseline):
    before = [dict(r) for r in baseline["raw_claims"]]
    inject_defects(baseline, ci_config)
    assert baseline["raw_claims"] == before


def test_injection_is_deterministic(ci_config, baseline, injected):
    raw, manifest = injected
    raw2, manifest2 = inject_defects(baseline, ci_config)
    assert manifest2 == manifest
    assert raw2["raw_claim_payments"] == raw["raw_claim_payments"]


def test_zero_rates_leave_data_unchanged(ci_config, baseline):
    cfg = dataclasses.replace(ci_config, defect_rates=dict.fromkeys(DEFECT_TYPES, 0.0))
    raw, manifest = inject_defects(baseline, cfg)
    assert manifest == []
    assert raw == baseline


def test_appended_defects_add_rows_and_modifications_do_not(baseline, injected):
    raw, manifest = injected
    added = Counter(m["source_table"] for m in manifest if m["defect_type"] in APPENDED_TYPES)
    for table in ("raw_claims", "raw_claim_payments", "raw_claim_reserve_transactions"):
        assert len(raw[table]) == len(baseline[table]) + added.get(table, 0)


def test_injected_records_exhibit_their_defect(baseline, injected):
    raw, manifest = injected
    clean = {t: index(baseline[t]) for t in baseline}
    rows = {t: index(raw[t]) for t in raw}
    policies = {p["policy_id"]: p for p in raw["raw_policies"]}
    claim_ids = {c["claim_id"] for c in baseline["raw_claims"]}
    coverage_ids = {c["coverage_id"] for c in raw["raw_policy_coverages"]}
    for m in manifest:
        r = rows[m["source_table"]][m["source_record_id"]]
        t = m["defect_type"]
        if t == "missing_policy_reference":
            assert r["policy_id"] is None
        elif t == "nonexistent_policy_id":
            assert r["policy_id"] not in policies
        elif t == "invalid_coverage_reference":
            assert r["coverage_id"] not in coverage_ids
        elif t == "loss_date_outside_policy_period":
            assert r["loss_date"] < policies[r["policy_id"]]["effective_date"]
        elif t == "reported_before_loss":
            assert r["reported_date"] < r["loss_date"]
        elif t == "closed_before_reported":
            assert r["closed_date"] < r["reported_date"]
        elif t == "invalid_claim_status":
            assert norm(r["claim_status"]) not in {
                "REPORTED",
                "OPEN",
                "IN_REVIEW",
                "CLOSED",
                "REOPENED",
            }
        elif t in ("orphaned_payment", "orphaned_reserve_transaction"):
            assert r["claim_id"] not in claim_ids
        elif t == "duplicate_claim_id":
            assert sum(c["claim_id"] == r["claim_id"] for c in raw["raw_claims"]) == 2
        elif t == "missing_required_field":
            assert any(
                r[c] is None for c in ("loss_date", "reported_date", "loss_cause", "claim_status")
            )
        elif t not in APPENDED_TYPES:
            assert r != clean[m["source_table"]][m["source_record_id"]], t


def test_invalid_reserve_balance_overdraws_the_ledger(injected):
    raw, manifest = injected
    targets = {
        m["source_record_id"] for m in manifest if m["defect_type"] == "invalid_reserve_balance"
    }
    by_claim = defaultdict(list)
    for r in raw["raw_claim_reserve_transactions"]:
        by_claim[r["claim_id"]].append(r)
    for txns in by_claim.values():
        balance = Decimal("0")
        for r in sorted(txns, key=lambda r: (r["transaction_ts"], r["reserve_transaction_id"])):
            prior, balance = balance, balance + r["amount"]
            assert (prior >= 0 > balance) == (r["_source_record_id"] in targets)


def test_negative_recoveries_and_voids_are_not_labeled_defects(baseline, injected):
    _, manifest = injected
    flagged = {m["source_record_id"] for m in manifest}
    legit_negatives = [
        p
        for p in baseline["raw_claim_payments"]
        if p["amount"] < 0 and p["_source_record_id"] not in flagged
    ]
    assert legit_negatives, "baseline should contain legitimate negative transactions"
