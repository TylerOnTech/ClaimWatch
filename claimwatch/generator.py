"""Clean baseline synthetic data generation.

The generator simulates each claim's lifecycle (status events, payments, and
reserve changes) and derives every transactional table from that simulation,
so the clean baseline is relationally consistent. Defects are introduced later
by :mod:`claimwatch.defects`.

All randomness flows from a single ``random.Random`` seeded from the config, and
no code path iterates over an unordered set, so output is deterministic for a
given seed and profile.
"""

from __future__ import annotations

import calendar
import datetime as dt
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from faker import Faker

from claimwatch import reference as ref
from claimwatch.config import GenerationConfig

UTC = dt.UTC
Row = dict[str, Any]

SOURCE_RECORD_PREFIX = {
    "raw_customers": "CUS",
    "raw_policies": "POL",
    "raw_policy_coverages": "COV",
    "raw_claims": "CLM",
    "raw_claim_payments": "PAY",
    "raw_claim_reserve_transactions": "RSV",
    "raw_claim_status_history": "STH",
    "raw_adjusters": "ADJ",
}


def money(value: float) -> Decimal:
    """Round to cents via string formatting (deterministic, no binary drift)."""
    return Decimal(f"{value:.2f}")


def add_months(d: dt.date, months: int) -> dt.date:
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return dt.date(year, month, day)


def batch_id_for(ts: dt.datetime) -> str:
    return f"BATCH-{ts.year:04d}-{ts.month:02d}"


def source_record_id(table: str, n: int) -> str:
    return f"SR-{SOURCE_RECORD_PREFIX[table]}-{n:09d}"


@dataclass
class _ClaimSim:
    """Intermediate per-claim simulation state."""

    seq: int
    policy: Row
    coverage: Row
    loss_cause: str
    loss_date: dt.date
    reported_date: dt.date
    adjuster_id: str | None
    events: list[tuple[dt.datetime, str, str]] = field(default_factory=list)
    payments: list[Row] = field(default_factory=list)
    reserves: list[Row] = field(default_factory=list)
    claim_id: str = ""
    planned_close: dt.date | None = None
    assign_date: dt.date | None = None
    reopen_date: dt.date | None = None
    close_dates: list[dt.date] = field(default_factory=list)


class BaselineGenerator:
    def __init__(self, cfg: GenerationConfig):
        self.cfg = cfg
        self.rng = random.Random(cfg.seed)
        self.fake = Faker("en_US")
        self.fake.seed_instance(cfg.seed)
        self.cov_types = ref.coverage_types()
        self.compat = ref.compatible_coverages()
        self.as_of = cfg.as_of_date
        self.start = cfg.history_start_date
        self.final_extract = dt.datetime.combine(
            self.as_of + dt.timedelta(days=1), dt.time(6, 0), tzinfo=UTC
        )

    # ------------------------------------------------------------------ helpers
    def lognormal(self, median: float, sigma: float) -> float:
        return median * math.exp(self.rng.gauss(0.0, sigma))

    def pick(self, options: Sequence[Any], weights: Sequence[float]) -> Any:
        return self.rng.choices(options, weights=weights, k=1)[0]

    def at_time(self, d: dt.date, hour: int | None = None) -> dt.datetime:
        h = self.rng.randint(8, 17) if hour is None else hour
        return dt.datetime(
            d.year, d.month, d.day, h, self.rng.randint(0, 59), self.rng.randint(0, 59), tzinfo=UTC
        )

    def extract_ts(
        self, event: dt.date | dt.datetime, late_probability: float = 0.0
    ) -> dt.datetime:
        event_date = event.date() if isinstance(event, dt.datetime) else event
        days = 1
        if late_probability and self.rng.random() < late_probability:
            days += self.rng.randint(5, 40)
        ts = dt.datetime.combine(
            event_date + dt.timedelta(days=days),
            dt.time(self.rng.randint(2, 4), self.rng.randint(0, 59)),
            tzinfo=UTC,
        )
        return min(ts, self.final_extract)

    @staticmethod
    def with_metadata(row: Row, source_system: str, extracted_at: dt.datetime) -> Row:
        row["_source_system"] = source_system
        row["_extracted_at"] = extracted_at
        row["_batch_id"] = batch_id_for(extracted_at)
        return row

    # --------------------------------------------------------------- entities
    def customers(self) -> list[Row]:
        states = list(self.cfg.state_weights)
        weights = list(self.cfg.state_weights.values())
        rows = []
        for i in range(1, self.cfg.volumes.customers + 1):
            state = self.pick(states, weights)
            first, last = self.fake.first_name(), self.fake.last_name()
            rows.append(
                {
                    "customer_id": f"CUST-{i:07d}",
                    "first_name": first,
                    "last_name": last,
                    "date_of_birth": self.as_of
                    - dt.timedelta(days=self.rng.randint(18 * 365, 85 * 365)),
                    "email": f"{first}.{last}{self.rng.randint(1, 999)}@example.com".lower(),
                    "phone": self.fake.numerify("###-555-####"),
                    "street_address": self.fake.street_address(),
                    "city": self.fake.city(),
                    "state_code": state,
                    "postal_code": self.fake.zipcode_in_state(state),
                    "customer_since": None,  # set from earliest policy
                }
            )
        return rows

    def _new_term(self, customer: Row, product: str, effective: dt.date) -> Row:
        term = 12 if product == "HOMEOWNERS" else (6 if self.rng.random() < 0.7 else 12)
        base = (
            self.lognormal(1600, 0.35)
            if product == "HOMEOWNERS"
            else self.lognormal(850, 0.3) * term / 6
        )
        return {
            "customer_id": customer["customer_id"],
            "product_code": product,
            "state_code": customer["state_code"],
            "effective_date": effective,
            "expiration_date": add_months(effective, term),
            "term_months": term,
            "written_premium": money(base),
        }

    def policies(self, customers: list[Row]) -> list[Row]:
        products = list(self.cfg.product_mix)
        mix = list(self.cfg.product_mix.values())
        window_start = self.start - dt.timedelta(days=300)
        window_days = (self.as_of - dt.timedelta(days=30) - window_start).days
        chains: dict[tuple[str, str], list[Row]] = {}
        policies: list[Row] = []

        def add(p: Row) -> None:
            policies.append(p)
            chains.setdefault((p["customer_id"], p["product_code"]), []).append(p)

        for cust in customers:
            product = self.pick(products, mix)
            eff = window_start + dt.timedelta(days=self.rng.randint(0, window_days))
            add(self._new_term(cust, product, eff))

        by_id = {c["customer_id"]: c for c in customers}
        while len(policies) < self.cfg.volumes.policies:
            base = policies[self.rng.randrange(len(policies))]
            cust = by_id[base["customer_id"]]
            r = self.rng.random()
            chain = sorted(
                chains[(base["customer_id"], base["product_code"])],
                key=lambda p: p["effective_date"],
            )
            if r < 0.65:
                tail, head = chain[-1], chain[0]
                if tail["expiration_date"] < self.as_of:
                    add(self._new_term(cust, tail["product_code"], tail["expiration_date"]))
                    continue
                prior = add_months(head["effective_date"], -head["term_months"])
                if prior >= self.start - dt.timedelta(days=400):
                    add(self._new_term(cust, head["product_code"], prior))
                    continue
            other = "HOMEOWNERS" if base["product_code"] == "PERSONAL_AUTO" else "PERSONAL_AUTO"
            eff = window_start + dt.timedelta(days=self.rng.randint(0, window_days))
            add(self._new_term(cust, other, eff))

        policies.sort(key=lambda p: (p["effective_date"], p["customer_id"], p["product_code"]))
        for i, p in enumerate(policies, start=1):
            p["policy_id"] = f"POL-{i:07d}"
            prefix = "PA" if p["product_code"] == "PERSONAL_AUTO" else "HO"
            p["policy_number"] = f"{prefix}{p['state_code']}{i:08d}"
            issued = self.at_time(p["effective_date"] - dt.timedelta(days=self.rng.randint(5, 30)))
            p["issued_at"] = issued
            self.with_metadata(p, "POLICY_ADMIN", self.extract_ts(issued))

        earliest: dict[str, dt.date] = {}
        for p in policies:
            cid = p["customer_id"]
            earliest[cid] = min(earliest.get(cid, p["effective_date"]), p["effective_date"])
        for c in customers:
            c["customer_since"] = earliest[c["customer_id"]] - dt.timedelta(
                days=self.rng.randint(0, 20)
            )
            self.with_metadata(c, "POLICY_ADMIN", self.extract_ts(c["customer_since"]))
        return policies

    def coverages(self, policies: list[Row]) -> list[Row]:
        rows: list[Row] = []
        n = 0
        for p in policies:
            selected: list[tuple[str, float | None, float | None]] = []
            if p["product_code"] == "PERSONAL_AUTO":
                bi = self.pick([25000, 50000, 100000, 250000], [0.25, 0.35, 0.3, 0.1])
                selected.append(("BI", bi, None))
                selected.append(("PD", self.pick([25000, 50000, 100000], [0.3, 0.45, 0.25]), None))
                if self.rng.random() < 0.72:
                    ded = self.pick([250, 500, 1000], [0.2, 0.55, 0.25])
                    selected.append(("COLL", None, ded))
                    selected.append(("COMP", None, ded))
                elif self.rng.random() < 0.3:
                    selected.append(("COMP", None, self.pick([250, 500], [0.4, 0.6])))
                if self.rng.random() < 0.55:
                    selected.append(
                        ("UM", min(bi, self.pick([25000, 50000, 100000], [0.4, 0.4, 0.2])), None)
                    )
                if self.rng.random() < 0.35:
                    selected.append(
                        ("UIM", min(bi, self.pick([25000, 50000, 100000], [0.4, 0.4, 0.2])), None)
                    )
                if self.rng.random() < 0.45:
                    selected.append(
                        ("MED", self.pick([1000, 2500, 5000, 10000], [0.3, 0.3, 0.3, 0.1]), None)
                    )
            else:
                dwelling = round(self.lognormal(280000, 0.35) / 5000) * 5000
                ded = self.pick([500, 1000, 2500], [0.25, 0.55, 0.2])
                selected += [
                    ("DWELL", dwelling, ded),
                    ("OTHS", dwelling * 0.10, ded),
                    ("PERS", dwelling * 0.50, ded),
                    ("LOU", dwelling * 0.20, None),
                    ("PLIAB", self.pick([100000, 300000, 500000], [0.35, 0.5, 0.15]), None),
                    ("MEDO", self.pick([1000, 2500, 5000], [0.3, 0.4, 0.3]), None),
                ]
            weights = [self.rng.uniform(0.5, 1.5) for _ in selected]
            total_w = sum(weights)
            remaining = p["written_premium"]
            for idx, ((code, limit, ded), w) in enumerate(zip(selected, weights, strict=True)):
                n += 1
                premium = (
                    remaining
                    if idx == len(selected) - 1
                    else money(float(p["written_premium"]) * w / total_w)
                )
                remaining -= premium
                row = {
                    "coverage_id": f"COV-{n:08d}",
                    "policy_id": p["policy_id"],
                    "coverage_code": code,
                    "limit_amount": money(limit) if limit is not None else None,
                    "deductible_amount": money(ded) if ded is not None else None,
                    "coverage_premium": premium,
                }
                rows.append(self.with_metadata(row, "POLICY_ADMIN", p["_extracted_at"]))
        return rows

    def adjusters(self) -> list[Row]:
        total = self.cfg.volumes.adjusters
        teams = list(ref.ADJUSTER_TEAM_SHARE)
        counts = {t: max(1, round(total * ref.ADJUSTER_TEAM_SHARE[t])) for t in teams}
        counts[teams[0]] += total - sum(counts.values())
        authority = {
            "AUTO_PHYSICAL_DAMAGE": 25000,
            "AUTO_INJURY": 100000,
            "PROPERTY": 75000,
            "LIABILITY": 150000,
        }
        states = list(self.cfg.state_weights)
        rows: list[Row] = []
        n = 0
        for team in teams:
            for _ in range(counts[team]):
                n += 1
                hire = self.start - dt.timedelta(days=self.rng.randint(60, 15 * 365))
                tenure_factor = 1 + min((self.start - hire).days / 3650, 1.0)
                row = {
                    "adjuster_id": f"ADJ-{n:04d}",
                    "first_name": self.fake.first_name(),
                    "last_name": self.fake.last_name(),
                    "team": team,
                    "home_state_code": self.pick(states, list(self.cfg.state_weights.values())),
                    "hire_date": hire,
                    "authority_limit": money(round(authority[team] * tenure_factor / 5000) * 5000),
                    "is_active": self.rng.random() < 0.92,
                }
                rows.append(self.with_metadata(row, "ADJUSTER_MGMT", self.extract_ts(hire)))
        return rows

    # ------------------------------------------------------------------ claims
    def _choose_cause_and_coverage(
        self, policy: Row, covs: list[Row], month: int
    ) -> tuple[str, Row]:
        product = policy["product_code"]
        codes = {c["coverage_code"]: c for c in covs}
        causes, weights = [], []
        for cause, w in ref.CAUSE_WEIGHTS[product].items():
            options = [c for c in self.compat.get((product, cause), ()) if c in codes]
            if options:
                causes.append(cause)
                weights.append(w * ref.seasonal_multiplier(cause, month))
        cause = self.pick(causes, weights)
        options = [c for c in self.compat[(product, cause)] if c in codes]
        cov_code = self.pick(options, [ref.COVERAGE_SELECTION_WEIGHT[c] for c in options])
        return cause, codes[cov_code]

    def claims(
        self, policies: list[Row], coverages: list[Row], adjusters: list[Row]
    ) -> dict[str, list[Row]]:
        covs_by_policy: dict[str, list[Row]] = {}
        for c in coverages:
            covs_by_policy.setdefault(c["policy_id"], []).append(c)
        team_for_cov = {cov: team for team, covs in ref.ADJUSTER_TEAMS.items() for cov in covs}
        adjusters_by_team: dict[str, list[str]] = {}
        for a in adjusters:
            adjusters_by_team.setdefault(a["team"], []).append(a["adjuster_id"])

        exposure_end = self.as_of + dt.timedelta(days=1)
        eligible, cum, running = [], [], 0
        for p in policies:
            lo = max(p["effective_date"], self.start)
            hi = min(p["expiration_date"], exposure_end)
            days = (hi - lo).days
            if days > 0:
                running += days
                eligible.append((p, lo, days))
                cum.append(running)
        draws = self.rng.choices(eligible, cum_weights=cum, k=self.cfg.volumes.claims)

        sims: list[_ClaimSim] = []
        for seq, (policy, lo, days) in enumerate(draws):
            loss_date = lo + dt.timedelta(days=self.rng.randrange(days))
            cause, cov = self._choose_cause_and_coverage(
                policy, covs_by_policy[policy["policy_id"]], loss_date.month
            )
            group = self.cov_types[cov["coverage_code"]].group
            lag = int(self.lognormal(*ref.REPORTING_LAG_DAYS[group]))
            if group in ("LIABILITY", "FIRST_PARTY_INJURY") and self.rng.random() < 0.01:
                lag = self.rng.randint(200, 500)
            reported = min(loss_date + dt.timedelta(days=lag), self.as_of)
            sims.append(
                _ClaimSim(
                    seq=seq,
                    policy=policy,
                    coverage=cov,
                    loss_cause=cause,
                    loss_date=loss_date,
                    reported_date=reported,
                    adjuster_id=None,
                )
            )

        for sim in sims:
            team = team_for_cov[sim.coverage["coverage_code"]]
            self._simulate_lifecycle(sim, adjusters_by_team[team])
            self._simulate_financials(sim)

        sims.sort(key=lambda s: (s.reported_date, s.seq))
        for i, sim in enumerate(sims, start=1):
            sim.claim_id = f"CLM-{i:08d}"
        return self._materialize(sims)

    def _simulate_lifecycle(self, sim: _ClaimSim, team_adjusters: list[str]) -> None:
        cov_code = sim.coverage["coverage_code"]
        assign_date = sim.reported_date + dt.timedelta(days=self.rng.randint(0, 2))
        duration = max(1, int(self.lognormal(*ref.SETTLEMENT_DAYS[cov_code])))
        sim.planned_close = sim.reported_date + dt.timedelta(days=duration)

        hour = 7
        reported_ts = self.at_time(sim.reported_date, hour=hour + self.rng.randint(0, 3))
        sim.events.append((reported_ts, "REPORTED", "SYSTEM"))
        if assign_date > self.as_of:
            return
        sim.adjuster_id = self.rng.choice(team_adjusters)
        sim.assign_date = assign_date
        last_ts = reported_ts

        def next_ts(d: dt.date) -> dt.datetime:
            nonlocal last_ts
            ts = self.at_time(d)
            if ts <= last_ts:
                ts = last_ts + dt.timedelta(minutes=self.rng.randint(15, 180))
            last_ts = ts
            return ts

        sim.events.append((next_ts(assign_date), "OPEN", sim.adjuster_id))
        close = sim.planned_close
        if (close - assign_date).days > 5 and self.rng.random() < 0.45:
            review = assign_date + dt.timedelta(
                days=self.rng.randint(1, (close - assign_date).days - 1)
            )
            if review <= self.as_of:
                sim.events.append((next_ts(review), "IN_REVIEW", sim.adjuster_id))
        if close > self.as_of:
            return
        sim.events.append((next_ts(close), "CLOSED", sim.adjuster_id))
        sim.close_dates.append(close)
        if self.rng.random() < 0.06:
            reopen = close + dt.timedelta(days=self.rng.randint(10, 120))
            if reopen <= self.as_of:
                sim.reopen_date = reopen
                sim.events.append((next_ts(reopen), "REOPENED", sim.adjuster_id))
                second = reopen + dt.timedelta(days=max(5, int(self.lognormal(45, 0.5))))
                if second <= self.as_of:
                    sim.events.append((next_ts(second), "CLOSED", sim.adjuster_id))
                    sim.close_dates.append(second)

    def _payment(
        self,
        sim: _ClaimSim,
        ptype: str,
        category: str,
        amount: float,
        d: dt.date,
        payee: str,
        original: Row | None = None,
    ) -> Row:
        row = {
            "claim_seq": sim.seq,
            "payment_type": ptype,
            "cost_category": category,
            "amount": money(amount),
            "payment_date": d,
            "_original": original,
            "payee_type": payee,
            "payment_method": "ACH" if self.rng.random() < 0.6 else "CHECK",
            "_seq": len(sim.payments),
        }
        sim.payments.append(row)
        return row

    def _simulate_financials(self, sim: _ClaimSim) -> None:
        cov_code = sim.coverage["coverage_code"]
        cov_type = self.cov_types[cov_code]
        product = sim.policy["product_code"]
        if sim.assign_date is None:
            return
        assign: dt.date = sim.assign_date
        closes: list[dt.date] = sim.close_dates
        first_close = closes[0] if closes else None
        end = first_close or sim.planned_close
        denied = first_close is not None and self.rng.random() < 0.12

        limit = sim.coverage["limit_amount"]
        cap = (
            float(limit) * ref.BASELINE_LIMIT_UTILIZATION_CAP
            if limit is not None
            else ref.PHYSICAL_DAMAGE_CAP
        )
        ultimate = 0.0
        if not denied:
            ultimate = self.lognormal(*ref.SEVERITY[cov_code])
            ultimate *= ref.CAUSE_SEVERITY_MULTIPLIER.get((product, sim.loss_cause), 1.0)
            ultimate = max(150.0, min(ultimate, cap))
        reopen_extra = 0.0
        if sim.reopen_date is not None and not denied:
            reopen_extra = min(ultimate * self.rng.uniform(0.1, 0.3), max(cap - ultimate, 0.0))

        indemnity_payee = (
            "MEDICAL_PROVIDER"
            if cov_code in ("MED", "MEDO")
            else "CLAIMANT"
            if cov_type.group == "LIABILITY"
            else "INSURED"
        )

        def span_date(lo: dt.date, hi: dt.date) -> dt.date:
            if hi <= lo:
                return lo
            return lo + dt.timedelta(days=self.rng.randint(0, (hi - lo).days))

        # Indemnity schedule over the life of the claim; events after as_of are dropped.
        indemnity: list[Row] = []
        if ultimate > 0:
            k = (
                1
                if ultimate < 3000
                else self.rng.randint(1, 2)
                if ultimate < 15000
                else (self.rng.randint(1, 3) if ultimate < 50000 else self.rng.randint(2, 4))
            )
            shares = [self.rng.uniform(0.5, 1.5) for _ in range(k)]
            dates = sorted(span_date(assign + dt.timedelta(days=1), end) for _ in range(k - 1))
            dates.append(end)
            allocated = 0.0
            for i, (s, d) in enumerate(zip(shares, dates, strict=True)):
                amount = (
                    round(ultimate - allocated, 2)
                    if i == k - 1
                    else round(ultimate * s / sum(shares), 2)
                )
                allocated += amount
                if d <= self.as_of and amount > 0:
                    indemnity.append(
                        self._payment(sim, "INDEMNITY", "LOSS", amount, d, indemnity_payee)
                    )
        if reopen_extra > 0:
            reopen: dt.date = sim.reopen_date
            d = reopen + dt.timedelta(days=self.rng.randint(3, 30))
            if d <= self.as_of:
                indemnity.append(
                    self._payment(sim, "INDEMNITY", "LOSS", reopen_extra, d, indemnity_payee)
                )

        # Voided and reissued payments (net zero).
        for pay in list(indemnity):
            if self.rng.random() < 0.015:
                void_date = pay["payment_date"] + dt.timedelta(days=self.rng.randint(1, 10))
                reissue_date = void_date + dt.timedelta(days=self.rng.randint(0, 3))
                if reissue_date <= self.as_of:
                    amount = float(pay["amount"])
                    self._payment(
                        sim, "VOID", "LOSS", -amount, void_date, pay["payee_type"], original=pay
                    )
                    self._payment(sim, "INDEMNITY", "LOSS", amount, reissue_date, pay["payee_type"])

        # Allocated loss adjustment expense.
        expense_p = 0.8 if cov_type.group in ("LIABILITY", "FIRST_PARTY_INJURY") else 0.35
        if denied:
            expense_p = 0.3
        if self.rng.random() < expense_p:
            base = max(250.0, ultimate * (0.15 if expense_p == 0.8 else 0.08))
            payee = (
                "ATTORNEY"
                if cov_type.group == "LIABILITY" and self.rng.random() < 0.5
                else "VENDOR"
            )
            for _ in range(self.rng.randint(1, 2)):
                d = span_date(assign, end)
                if d <= self.as_of:
                    self._payment(sim, "EXPENSE", "EXPENSE", self.lognormal(base, 0.5), d, payee)

        # Recoveries reduce net paid loss.
        paid_indemnity = sum(float(p["amount"]) for p in indemnity)
        if indemnity and paid_indemnity > 0:
            last = max(p["payment_date"] for p in indemnity)
            recovery = None
            if cov_code == "COLL" and self.rng.random() < 0.22:
                recovery = ("SUBROGATION_RECOVERY", self.rng.uniform(0.3, 0.9))
            elif cov_code == "COMP" and sim.loss_cause == "THEFT" and self.rng.random() < 0.15:
                recovery = ("SALVAGE_RECOVERY", self.rng.uniform(0.1, 0.3))
            if recovery:
                d = last + dt.timedelta(days=self.rng.randint(30, 150))
                if d <= self.as_of:
                    self._payment(
                        sim, recovery[0], "LOSS", -paid_indemnity * recovery[1], d, "INSURED"
                    )

        self._simulate_reserves(sim, ultimate, reopen_extra, denied)

    def _reserve(self, sim: _ClaimSim, ttype: str, amount: float, d: dt.date) -> float:
        ts = self.at_time(d)
        # Reserve changes on the same day must stay in posting order; a random
        # time-of-day alone could place a CLOSE before its INITIAL.
        if sim.reserves and ts <= sim.reserves[-1]["transaction_ts"]:
            ts = sim.reserves[-1]["transaction_ts"] + dt.timedelta(minutes=self.rng.randint(5, 90))
        sim.reserves.append(
            {
                "claim_seq": sim.seq,
                "transaction_type": ttype,
                "reserve_category": "LOSS",
                "amount": money(amount),
                "transaction_ts": ts,
            }
        )
        return float(money(amount))

    def _simulate_reserves(
        self, sim: _ClaimSim, ultimate: float, reopen_extra: float, denied: bool
    ) -> None:
        assign: dt.date = sim.assign_date
        closes: list[dt.date] = sim.close_dates
        end = closes[0] if closes else sim.planned_close
        estimate = (
            self.lognormal(2500, 0.5) if denied else ultimate * math.exp(self.rng.gauss(0, 0.3))
        )
        balance = self._reserve(sim, "INITIAL", max(100.0, estimate), assign)

        if (end - assign).days > 45 and self.rng.random() < 0.55:
            review = assign + dt.timedelta(
                days=int((end - assign).days * self.rng.uniform(0.3, 0.7))
            )
            if review <= self.as_of:
                paid = sum(
                    float(p["amount"])
                    for p in sim.payments
                    if p["cost_category"] == "LOSS" and p["payment_date"] <= review
                )
                target = max(ultimate * math.exp(self.rng.gauss(0, 0.1)) - paid, 0.0)
                delta = round(target - balance, 2)
                if abs(delta) >= 1:
                    balance += self._reserve(
                        sim, "INCREASE" if delta > 0 else "DECREASE", delta, review
                    )
        if closes:
            if balance > 0:
                balance += self._reserve(sim, "CLOSE", -balance, closes[0])
            reopen = sim.reopen_date
            if reopen is not None:
                amount = max(500.0, reopen_extra * math.exp(self.rng.gauss(0, 0.2)))
                balance += self._reserve(sim, "REOPEN", amount, reopen)
                if len(closes) > 1 and balance > 0:
                    self._reserve(sim, "CLOSE", -balance, closes[1])

    # ------------------------------------------------------------ materialize
    def _materialize(self, sims: list[_ClaimSim]) -> dict[str, list[Row]]:
        claims: list[Row] = []
        history: list[Row] = []
        payments: list[tuple[Row, _ClaimSim]] = []
        reserves: list[tuple[Row, _ClaimSim]] = []

        for sim in sims:
            last_ts, last_status, _ = sim.events[-1]
            closes = sim.close_dates
            row = {
                "claim_id": sim.claim_id,
                "claim_number": (
                    f"{sim.policy['state_code']}-{sim.reported_date.year}-{sim.claim_id[-8:]}"
                ),
                "policy_id": sim.policy["policy_id"],
                "coverage_id": sim.coverage["coverage_id"],
                "adjuster_id": sim.adjuster_id,
                "loss_cause": sim.loss_cause,
                "loss_date": sim.loss_date,
                "reported_date": sim.reported_date,
                "closed_date": closes[-1] if last_status == "CLOSED" else None,
                "claim_status": last_status,
                "loss_state_code": sim.policy["state_code"],
                "loss_description": (
                    f"{sim.loss_cause.replace('_', ' ').title()} loss reported under "
                    f"{self.cov_types[sim.coverage['coverage_code']].name}"
                ),
            }
            latest_activity = max(
                [last_ts.date()]
                + [p["payment_date"] for p in sim.payments]
                + [r["transaction_ts"].date() for r in sim.reserves]
            )
            claims.append(self.with_metadata(row, "CLAIMS_MGMT", self.extract_ts(latest_activity)))
            for ts, status, changed_by in sim.events:
                h = {
                    "claim_id": sim.claim_id,
                    "status": status,
                    "status_effective_ts": ts,
                    "changed_by": changed_by,
                }
                history.append(self.with_metadata(h, "CLAIMS_MGMT", self.extract_ts(ts, 0.01)))
            payments += [(p, sim) for p in sim.payments]
            reserves += [(r, sim) for r in sim.reserves]

        history.sort(key=lambda h: (h["status_effective_ts"], h["claim_id"]))
        for i, h in enumerate(history, start=1):
            h["status_history_id"] = f"STH-{i:09d}"

        payments.sort(key=lambda t: (t[0]["payment_date"], t[1].claim_id, t[0]["_seq"]))
        pay_rows: list[Row] = []
        for i, (p, sim) in enumerate(payments, start=1):
            p["payment_id"] = f"PAY-{i:09d}"
            p["claim_id"] = sim.claim_id
        for p, _ in payments:
            original = p.pop("_original")
            p["original_payment_id"] = original["payment_id"] if original else None
            p.pop("claim_seq")
            p.pop("_seq")
            pay_rows.append(
                self.with_metadata(p, "PAYMENTS", self.extract_ts(p["payment_date"], 0.03))
            )

        reserves.sort(key=lambda t: (t[0]["transaction_ts"], t[1].claim_id))
        res_rows: list[Row] = []
        for i, (r, sim) in enumerate(reserves, start=1):
            r["reserve_transaction_id"] = f"RSV-{i:09d}"
            r["claim_id"] = sim.claim_id
            r.pop("claim_seq")
            res_rows.append(
                self.with_metadata(r, "CLAIMS_MGMT", self.extract_ts(r["transaction_ts"], 0.03))
            )

        return {
            "raw_claims": claims,
            "raw_claim_status_history": history,
            "raw_claim_payments": pay_rows,
            "raw_claim_reserve_transactions": res_rows,
        }

    # ---------------------------------------------------------- raw formatting
    def apply_source_formatting(self, tables: dict[str, list[Row]]) -> None:
        """Introduce benign formatting variance that staging must normalize
        (casing and padding). These are not defects: the values are valid once
        trimmed and upper-cased."""
        variants = (str.lower, str.title, lambda s: f" {s} ", lambda s: s.lower() + " ")
        for row in tables["raw_claims"]:
            if self.rng.random() < 0.04:
                row["claim_status"] = self.rng.choice(variants)(row["claim_status"])
            if self.rng.random() < 0.04:
                row["loss_cause"] = row["loss_cause"].replace("_", " ").title()
        for row in tables["raw_customers"]:
            if self.rng.random() < 0.03:
                row["state_code"] = row["state_code"].lower()
        for row in tables["raw_claim_payments"]:
            if self.rng.random() < 0.02:
                row["payment_type"] = row["payment_type"].lower()

    # -------------------------------------------------------------------- run
    def generate(self) -> dict[str, list[Row]]:
        customers = self.customers()
        policies = self.policies(customers)
        coverages = self.coverages(policies)
        adjusters = self.adjusters()
        tables: dict[str, list[Row]] = {
            "raw_customers": customers,
            "raw_policies": policies,
            "raw_policy_coverages": coverages,
            "raw_adjusters": adjusters,
        }
        tables.update(self.claims(policies, coverages, adjusters))
        self.apply_source_formatting(tables)
        for name, rows in tables.items():
            for i, row in enumerate(rows, start=1):
                row["_source_record_id"] = source_record_id(name, i)
        return tables


def generate_baseline(cfg: GenerationConfig) -> dict[str, list[Row]]:
    return BaselineGenerator(cfg).generate()
