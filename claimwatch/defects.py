"""Controlled defect injection.

Starts from the clean baseline and introduces known defects at configured
rates. Every injected defect is written to a manifest that serves as ground
truth for evaluating detection; the manifest is stored outside the raw data
directory and is never loaded into the warehouse.

Design choices that keep the ground truth unambiguous:

* Each injected record carries exactly one defect, and claim-level defects are
  injected into claims whose payments and reserves are left untouched (and
  vice versa), so one defect does not trigger a second rule elsewhere.
* Defects that add rows (duplicates, orphans) append new raw rows with new
  ``_source_record_id`` values; the manifest points at the new row.
"""

from __future__ import annotations

import copy
import datetime as dt
import random
from collections.abc import Callable
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from claimwatch import reference as ref
from claimwatch.config import GenerationConfig
from claimwatch.generator import batch_id_for, money, source_record_id

Row = dict[str, Any]

EXPECTED_RULE: dict[str, str] = {
    "duplicate_claim_id": "DQ001",
    "duplicate_payment_id": "DQ002",
    "missing_policy_reference": "DQ003",
    "missing_required_field": "DQ004",
    "nonexistent_policy_id": "DQ005",
    "nonexistent_adjuster_id": "DQ006",
    "invalid_coverage_reference": "DQ007",
    "loss_date_outside_policy_period": "DQ008",
    "reported_before_loss": "DQ009",
    "closed_before_reported": "DQ010",
    "invalid_claim_status": "DQ011",
    "incompatible_claim_coverage": "DQ012",
    "invalid_payment": "DQ013",
    "orphaned_payment": "DQ014",
    "orphaned_reserve_transaction": "DQ015",
    "invalid_reserve_balance": "DQ016",
    "closure_inconsistency": "DQ017",
    "payment_exceeds_coverage_limit": "DQ018",
}

OPEN_STATUSES = ("REPORTED", "OPEN", "IN_REVIEW", "REOPENED")


@dataclass(frozen=True)
class ManifestEntry:
    defect_id: str
    defect_type: str
    source_table: str
    source_record_id: str
    natural_key: str
    expected_rule_id: str
    batch_id: str
    injected_at: str
    detail: str


def _norm(value: str | None) -> str | None:
    return value.strip().upper().replace(" ", "_") if value is not None else None


class DefectInjector:
    def __init__(self, tables: dict[str, list[Row]], cfg: GenerationConfig):
        self.cfg = cfg
        self.rng = random.Random(cfg.seed * 31 + 7)
        self.t = {name: [dict(r) for r in rows] for name, rows in tables.items()}
        self.next_record = {name: len(rows) for name, rows in self.t.items()}
        self.manifest: list[ManifestEntry] = []
        self.touched_claims: set[str] = set()
        self.touched_records: set[str] = set()
        self.final_extract = dt.datetime.combine(
            cfg.as_of_date + dt.timedelta(days=1), dt.time(6, 0), tzinfo=dt.UTC
        )

        self.policies = {p["policy_id"]: p for p in self.t["raw_policies"]}
        self.coverages = {c["coverage_id"]: c for c in self.t["raw_policy_coverages"]}
        self.cov_types = ref.coverage_types()
        self.payments_by_claim: dict[str, list[Row]] = {}
        for p in self.t["raw_claim_payments"]:
            self.payments_by_claim.setdefault(p["claim_id"], []).append(p)
        self.reserves_by_claim: dict[str, list[Row]] = {}
        for r in self.t["raw_claim_reserve_transactions"]:
            self.reserves_by_claim.setdefault(r["claim_id"], []).append(r)
        self._fake_seq = 0

    # ---------------------------------------------------------------- helpers
    def _count(self, defect_type: str, population: int) -> int:
        rate = self.cfg.defect_rates.get(defect_type, 0.0)
        if rate <= 0 or population == 0:
            return 0
        return max(1, round(rate * population))

    def _fake_id(self, prefix: str, width: int) -> str:
        # The 9-prefix range is never issued by the generator.
        self._fake_seq += 1
        return f"{prefix}-9{self._fake_seq:0{width - 1}d}"

    def _record(
        self, defect_type: str, table: str, row: Row, natural_key: str, detail: str
    ) -> None:
        self.touched_records.add(row["_source_record_id"])
        self.manifest.append(
            ManifestEntry(
                defect_id=f"DEF-{len(self.manifest) + 1:05d}",
                defect_type=defect_type,
                source_table=table,
                source_record_id=row["_source_record_id"],
                natural_key=natural_key,
                expected_rule_id=EXPECTED_RULE[defect_type],
                batch_id=row["_batch_id"],
                injected_at=row["_extracted_at"].isoformat(),
                detail=detail,
            )
        )

    def _append_copy(self, table: str, row: Row, delay_days: int, **changes: Any) -> Row:
        new = copy.copy(row)
        new.update(changes)
        self.next_record[table] += 1
        new["_source_record_id"] = source_record_id(table, self.next_record[table])
        new["_extracted_at"] = min(
            row["_extracted_at"] + dt.timedelta(days=delay_days), self.final_extract
        )
        new["_batch_id"] = batch_id_for(new["_extracted_at"])
        self.t[table].append(new)
        return new

    def _pick_claims(self, defect_type: str, predicate: Callable[[Row], bool]) -> list[Row]:
        claims = self.t["raw_claims"]
        n = self._count(defect_type, len(claims))
        pool = [c for c in claims if c["claim_id"] not in self.touched_claims and predicate(c)]
        chosen = self.rng.sample(pool, min(n, len(pool)))
        for c in chosen:
            self.touched_claims.add(c["claim_id"])
        return chosen

    def _payment_pool(self, predicate: Callable[[Row], bool]) -> list[Row]:
        return [
            p
            for p in self.t["raw_claim_payments"]
            if p["claim_id"] not in self.touched_claims
            and p["_source_record_id"] not in self.touched_records
            and predicate(p)
        ]

    # ------------------------------------------------------------ claim level
    def inject_claim_defects(self) -> None:
        as_of = self.cfg.as_of_date

        for c in self._pick_claims("duplicate_claim_id", lambda c: True):
            dup = self._append_copy("raw_claims", c, self.rng.randint(1, 20))
            self._record(
                "duplicate_claim_id",
                "raw_claims",
                dup,
                c["claim_id"],
                "Second extract of an existing claim_id",
            )

        for c in self._pick_claims("missing_policy_reference", lambda c: True):
            c["policy_id"] = None
            self._record(
                "missing_policy_reference", "raw_claims", c, c["claim_id"], "policy_id set to null"
            )

        required = ("loss_date", "reported_date", "loss_cause", "claim_status")
        for c in self._pick_claims("missing_required_field", lambda c: True):
            column = self.rng.choice(required)
            c[column] = None
            self._record(
                "missing_required_field", "raw_claims", c, c["claim_id"], f"{column} set to null"
            )

        for c in self._pick_claims("nonexistent_policy_id", lambda c: True):
            c["policy_id"] = self._fake_id("POL", 7)
            self._record(
                "nonexistent_policy_id",
                "raw_claims",
                c,
                c["claim_id"],
                f"policy_id replaced with unknown {c['policy_id']}",
            )

        for c in self._pick_claims(
            "nonexistent_adjuster_id", lambda c: c["adjuster_id"] is not None
        ):
            c["adjuster_id"] = self._fake_id("ADJ", 4)
            self._record(
                "nonexistent_adjuster_id",
                "raw_claims",
                c,
                c["claim_id"],
                f"adjuster_id replaced with unknown {c['adjuster_id']}",
            )

        for c in self._pick_claims("invalid_coverage_reference", lambda c: True):
            c["coverage_id"] = self._fake_id("COV", 8)
            self._record(
                "invalid_coverage_reference",
                "raw_claims",
                c,
                c["claim_id"],
                f"coverage_id replaced with unknown {c['coverage_id']}",
            )

        def near_effective(c: Row) -> bool:
            eff = self.policies[c["policy_id"]]["effective_date"]
            return (c["loss_date"] - eff).days <= 90

        for c in self._pick_claims("loss_date_outside_policy_period", near_effective):
            eff = self.policies[c["policy_id"]]["effective_date"]
            c["loss_date"] = eff - dt.timedelta(days=self.rng.randint(5, 60))
            self._record(
                "loss_date_outside_policy_period",
                "raw_claims",
                c,
                c["claim_id"],
                f"loss_date moved before policy effective date {eff}",
            )

        for c in self._pick_claims("reported_before_loss", lambda c: True):
            c["reported_date"] = c["loss_date"] - dt.timedelta(days=self.rng.randint(1, 30))
            self._record(
                "reported_before_loss",
                "raw_claims",
                c,
                c["claim_id"],
                "reported_date moved before loss_date",
            )

        def is_closed(c: Row) -> bool:
            return _norm(c["claim_status"]) == "CLOSED" and c["closed_date"] is not None

        for c in self._pick_claims("closed_before_reported", is_closed):
            c["closed_date"] = c["reported_date"] - dt.timedelta(days=self.rng.randint(1, 30))
            self._record(
                "closed_before_reported",
                "raw_claims",
                c,
                c["claim_id"],
                "closed_date moved before reported_date",
            )

        for c in self._pick_claims("invalid_claim_status", lambda c: True):
            c["claim_status"] = self.rng.choice(["CLSD", "PENDING", "ON_HOLD", "UNKNOWN"])
            self._record(
                "invalid_claim_status",
                "raw_claims",
                c,
                c["claim_id"],
                f"claim_status set to {c['claim_status']}",
            )

        compat = ref.compatible_coverages()

        def has_coverage(c: Row) -> bool:
            return c["coverage_id"] in self.coverages

        for c in self._pick_claims("incompatible_claim_coverage", has_coverage):
            product = self.policies[c["policy_id"]]["product_code"]
            code = self.coverages[c["coverage_id"]]["coverage_code"]
            options = [
                cause for cause in ref.loss_causes(product) if code not in compat[(product, cause)]
            ]
            c["loss_cause"] = self.rng.choice(options)
            self._record(
                "incompatible_claim_coverage",
                "raw_claims",
                c,
                c["claim_id"],
                f"loss_cause {c['loss_cause']} cannot be paid under coverage {code}",
            )

        def closure_candidate(c: Row) -> bool:
            status = _norm(c["claim_status"])
            return is_closed(c) or (
                status in ("OPEN", "IN_REVIEW", "REOPENED") and c["reported_date"] < as_of
            )

        for c in self._pick_claims("closure_inconsistency", closure_candidate):
            if _norm(c["claim_status"]) == "CLOSED":
                c["closed_date"] = None
                detail = "CLOSED claim with null closed_date"
            else:
                days = self.rng.randint(1, max(1, (as_of - c["reported_date"]).days))
                c["closed_date"] = c["reported_date"] + dt.timedelta(days=days)
                detail = f"{_norm(c['claim_status'])} claim with closed_date populated"
            self._record("closure_inconsistency", "raw_claims", c, c["claim_id"], detail)

    # ---------------------------------------------------------- payment level
    def inject_payment_defects(self) -> None:
        payments = self.t["raw_claim_payments"]
        voided = {p["original_payment_id"] for p in payments if p["original_payment_id"]}

        def positive(p: Row) -> bool:
            return (
                _norm(p["payment_type"]) in ("INDEMNITY", "EXPENSE")
                and p["payment_id"] not in voided
            )

        def take(defect_type: str, predicate: Callable[[Row], bool]) -> list[Row]:
            pool = self._payment_pool(predicate)
            # one payment defect per claim keeps per-claim rules independent
            by_claim: dict[str, Row] = {}
            for p in pool:
                by_claim.setdefault(p["claim_id"], p)
            candidates = list(by_claim.values())
            n = self._count(defect_type, len(payments))
            chosen = self.rng.sample(candidates, min(n, len(candidates)))
            for p in chosen:
                self.touched_claims.add(p["claim_id"])
            return chosen

        for p in take("duplicate_payment_id", positive):
            dup = self._append_copy("raw_claim_payments", p, self.rng.randint(1, 15))
            self._record(
                "duplicate_payment_id",
                "raw_claim_payments",
                dup,
                p["payment_id"],
                "Payment re-sent in a later extract with the same payment_id",
            )

        for p in take("invalid_payment", positive):
            mode = self.rng.choice(
                ["zero_amount", "negative_payment", "unknown_type", "void_without_original"]
            )
            if mode == "zero_amount":
                p["amount"] = Decimal("0.00")
            elif mode == "negative_payment":
                p["amount"] = -p["amount"]
            elif mode == "unknown_type":
                p["payment_type"] = self.rng.choice(["MISC", "ADJUSTMENT", "TRANSFER"])
            else:
                p["payment_type"] = "VOID"
                p["amount"] = -p["amount"]
                p["original_payment_id"] = None
            self._record("invalid_payment", "raw_claim_payments", p, p["payment_id"], mode)

        for p in take("orphaned_payment", positive):
            orphan = self._append_copy(
                "raw_claim_payments",
                p,
                0,
                payment_id=self._fake_id("PAY", 9),
                claim_id=self._fake_id("CLM", 8),
            )
            self._record(
                "orphaned_payment",
                "raw_claim_payments",
                orphan,
                orphan["payment_id"],
                f"Payment references unknown claim {orphan['claim_id']}",
            )

        claims = {c["claim_id"]: c for c in self.t["raw_claims"]}

        def limit_candidate(p: Row) -> bool:
            claim = claims.get(p["claim_id"])
            if claim is None or claim["coverage_id"] not in self.coverages:
                return False
            cov = self.coverages[claim["coverage_id"]]
            if (
                cov["limit_amount"] is None
                or not self.cov_types[cov["coverage_code"]].has_modeled_limit
            ):
                return False
            loss = [
                x for x in self.payments_by_claim[p["claim_id"]] if x["cost_category"] == "LOSS"
            ]
            if not loss:
                return False
            last = max(loss, key=lambda x: (x["payment_date"], x["payment_id"]))
            return last is p and positive(p) and _norm(p["payment_type"]) == "INDEMNITY"

        for p in take("payment_exceeds_coverage_limit", limit_candidate):
            cov = self.coverages[claims[p["claim_id"]]["coverage_id"]]
            limit = cov["limit_amount"]
            prior = sum(
                (
                    x["amount"]
                    for x in self.payments_by_claim[p["claim_id"]]
                    if x["cost_category"] == "LOSS" and x is not p
                ),
                Decimal("0"),
            )
            p["amount"] = money(float(limit - prior) + float(limit) * self.rng.uniform(0.05, 0.25))
            self._record(
                "payment_exceeds_coverage_limit",
                "raw_claim_payments",
                p,
                p["payment_id"],
                f"Cumulative net loss payments exceed {cov['coverage_code']} limit {limit}",
            )

    # ---------------------------------------------------------- reserve level
    def inject_reserve_defects(self) -> None:
        reserves = self.t["raw_claim_reserve_transactions"]

        def pool(predicate: Callable[[Row], bool]) -> list[Row]:
            by_claim: dict[str, Row] = {}
            for r in reserves:
                if r["claim_id"] not in self.touched_claims and predicate(r):
                    by_claim.setdefault(r["claim_id"], r)
            return list(by_claim.values())

        n = self._count("orphaned_reserve_transaction", len(reserves))
        candidates = pool(lambda r: r["transaction_type"] == "INITIAL")
        for r in self.rng.sample(candidates, min(n, len(candidates))):
            self.touched_claims.add(r["claim_id"])
            orphan = self._append_copy(
                "raw_claim_reserve_transactions",
                r,
                0,
                reserve_transaction_id=self._fake_id("RSV", 9),
                claim_id=self._fake_id("CLM", 8),
            )
            self._record(
                "orphaned_reserve_transaction",
                "raw_claim_reserve_transactions",
                orphan,
                orphan["reserve_transaction_id"],
                f"Reserve references unknown claim {orphan['claim_id']}",
            )

        def single_close(r: Row) -> bool:
            if r["transaction_type"] != "CLOSE":
                return False
            types = [x["transaction_type"] for x in self.reserves_by_claim[r["claim_id"]]]
            return types.count("CLOSE") == 1 and "REOPEN" not in types

        n = self._count("invalid_reserve_balance", len(reserves))
        candidates = pool(single_close)
        for r in self.rng.sample(candidates, min(n, len(candidates))):
            self.touched_claims.add(r["claim_id"])
            history = sorted(
                self.reserves_by_claim[r["claim_id"]],
                key=lambda x: (x["transaction_ts"], x["reserve_transaction_id"]),
            )
            before = sum(
                (
                    x["amount"]
                    for x in history
                    if x is not r
                    and (x["transaction_ts"], x["reserve_transaction_id"])
                    < (r["transaction_ts"], r["reserve_transaction_id"])
                ),
                Decimal("0"),
            )
            r["amount"] = -(before + money(self.rng.uniform(100, 5000)))
            self._record(
                "invalid_reserve_balance",
                "raw_claim_reserve_transactions",
                r,
                r["reserve_transaction_id"],
                "CLOSE reduces the case reserve below zero",
            )

    def run(self) -> tuple[dict[str, list[Row]], list[ManifestEntry]]:
        self.inject_claim_defects()
        self.inject_payment_defects()
        self.inject_reserve_defects()
        return self.t, self.manifest


def inject_defects(
    tables: dict[str, list[Row]], cfg: GenerationConfig
) -> tuple[dict[str, list[Row]], list[dict[str, Any]]]:
    injected, manifest = DefectInjector(tables, cfg).run()
    return injected, [asdict(m) for m in manifest]
