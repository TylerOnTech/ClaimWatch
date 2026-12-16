"""Insurance reference data and simplified modeling assumptions.

Coverage types, loss-cause compatibility, and states are read from the dbt seed
files so that the generator and the dbt validation rules share one definition.
The numeric parameters below are simplified assumptions for synthetic data;
they are not carrier rating or reserving rules.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache

from claimwatch.config import SEEDS_DIR

PRODUCTS = ("PERSONAL_AUTO", "HOMEOWNERS")


@dataclass(frozen=True)
class CoverageType:
    code: str
    product_code: str
    name: str
    group: str
    has_modeled_limit: bool


@lru_cache(maxsize=1)
def coverage_types() -> dict[str, CoverageType]:
    with (SEEDS_DIR / "ref_coverage_types.csv").open() as fh:
        return {
            r["coverage_code"]: CoverageType(
                code=r["coverage_code"],
                product_code=r["product_code"],
                name=r["coverage_name"],
                group=r["coverage_group"],
                has_modeled_limit=r["has_modeled_limit"].strip().lower() == "true",
            )
            for r in csv.DictReader(fh)
        }


@lru_cache(maxsize=1)
def compatible_coverages() -> dict[tuple[str, str], tuple[str, ...]]:
    """(product_code, loss_cause) -> coverage codes that can respond to that loss."""
    out: dict[tuple[str, str], list[str]] = {}
    with (SEEDS_DIR / "ref_loss_cause_coverage.csv").open() as fh:
        for r in csv.DictReader(fh):
            out.setdefault((r["product_code"], r["loss_cause"]), []).append(r["coverage_code"])
    return {k: tuple(v) for k, v in out.items()}


@lru_cache(maxsize=1)
def state_codes() -> tuple[str, ...]:
    with (SEEDS_DIR / "ref_states.csv").open() as fh:
        return tuple(r["state_code"] for r in csv.DictReader(fh))


def loss_causes(product_code: str) -> tuple[str, ...]:
    return tuple(
        sorted({cause for (prod, cause) in compatible_coverages() if prod == product_code})
    )


# Base frequency weight of each cause of loss, before seasonality.
CAUSE_WEIGHTS: dict[str, dict[str, float]] = {
    "PERSONAL_AUTO": {
        "COLLISION": 0.52,
        "PROPERTY_DAMAGE": 0.14,
        "BODILY_INJURY": 0.11,
        "THEFT": 0.06,
        "VANDALISM": 0.05,
        "HAIL": 0.06,
        "WIND": 0.04,
        "FIRE": 0.02,
    },
    "HOMEOWNERS": {
        "WATER_DAMAGE": 0.25,
        "WIND": 0.20,
        "HAIL": 0.18,
        "THEFT": 0.11,
        "FIRE": 0.06,
        "VANDALISM": 0.05,
        "BODILY_INJURY": 0.08,
        "PROPERTY_DAMAGE": 0.07,
    },
}


def seasonal_multiplier(cause: str, month: int) -> float:
    """Simple seasonality: convective storms in spring/summer, freeze and road
    conditions in winter."""
    if cause == "HAIL":
        return 2.6 if month in (4, 5, 6, 7, 8) else 0.25
    if cause == "WIND":
        return 1.6 if month in (3, 4, 5, 6, 10, 11) else 0.7
    if cause == "WATER_DAMAGE":
        return 1.5 if month in (12, 1, 2) else 0.9
    if cause == "COLLISION":
        return 1.3 if month in (12, 1, 2) else 0.95
    return 1.0


# Ultimate net loss: lognormal (median, sigma) by coverage.
SEVERITY: dict[str, tuple[float, float]] = {
    "BI": (16000, 0.95),
    "PD": (4200, 0.75),
    "COLL": (5200, 0.70),
    "COMP": (2400, 0.85),
    "UM": (14000, 0.95),
    "UIM": (18000, 0.95),
    "MED": (2800, 0.75),
    "DWELL": (11000, 1.00),
    "OTHS": (3800, 0.80),
    "PERS": (4800, 0.90),
    "LOU": (3200, 0.70),
    "PLIAB": (14000, 1.00),
    "MEDO": (1800, 0.70),
}

CAUSE_SEVERITY_MULTIPLIER: dict[tuple[str, str], float] = {
    ("HOMEOWNERS", "FIRE"): 4.0,
    ("PERSONAL_AUTO", "THEFT"): 3.0,
    ("PERSONAL_AUTO", "FIRE"): 3.5,
    ("PERSONAL_AUTO", "HAIL"): 1.3,
    ("HOMEOWNERS", "HAIL"): 1.2,
    ("HOMEOWNERS", "THEFT"): 0.8,
}

# Vehicle actual cash value cap for first-party physical damage (no modeled limit).
PHYSICAL_DAMAGE_CAP = 55000.0

# Baseline losses are capped at this fraction of the coverage limit so the clean
# dataset never breaches a limit; limit breaches only come from injected defects.
BASELINE_LIMIT_UTILIZATION_CAP = 0.80

# Days from report to final closure: lognormal (median, sigma) by coverage.
SETTLEMENT_DAYS: dict[str, tuple[float, float]] = {
    "COLL": (22, 0.6),
    "COMP": (18, 0.6),
    "PD": (30, 0.7),
    "BI": (200, 0.6),
    "UM": (170, 0.6),
    "UIM": (190, 0.6),
    "MED": (75, 0.6),
    "DWELL": (50, 0.7),
    "OTHS": (40, 0.7),
    "PERS": (35, 0.7),
    "LOU": (45, 0.6),
    "PLIAB": (230, 0.6),
    "MEDO": (60, 0.6),
}

# Days from loss to first notice: lognormal (median, sigma) by coverage group.
REPORTING_LAG_DAYS: dict[str, tuple[float, float]] = {
    "PHYSICAL_DAMAGE": (1.5, 1.0),
    "PROPERTY": (3.0, 1.0),
    "LIABILITY": (6.0, 1.2),
    "FIRST_PARTY_INJURY": (8.0, 1.2),
}

ADJUSTER_TEAMS: dict[str, tuple[str, ...]] = {
    "AUTO_PHYSICAL_DAMAGE": ("COLL", "COMP", "PD"),
    "AUTO_INJURY": ("BI", "UM", "UIM", "MED"),
    "PROPERTY": ("DWELL", "OTHS", "PERS", "LOU"),
    "LIABILITY": ("PLIAB", "MEDO"),
}
ADJUSTER_TEAM_SHARE = {
    "AUTO_PHYSICAL_DAMAGE": 0.35,
    "AUTO_INJURY": 0.22,
    "PROPERTY": 0.30,
    "LIABILITY": 0.13,
}

# Relative likelihood that a compatible coverage responds to a loss.
COVERAGE_SELECTION_WEIGHT: dict[str, float] = {
    "COLL": 0.55,
    "PD": 0.25,
    "BI": 0.10,
    "MED": 0.05,
    "UM": 0.03,
    "UIM": 0.02,
    "COMP": 1.0,
    "DWELL": 0.60,
    "PERS": 0.25,
    "OTHS": 0.10,
    "LOU": 0.05,
    "PLIAB": 0.70,
    "MEDO": 0.30,
}

CLAIM_STATUSES = ("REPORTED", "OPEN", "IN_REVIEW", "CLOSED", "REOPENED")
PAYMENT_TYPES = ("INDEMNITY", "EXPENSE", "SUBROGATION_RECOVERY", "SALVAGE_RECOVERY", "VOID")
RESERVE_TRANSACTION_TYPES = ("INITIAL", "INCREASE", "DECREASE", "CLOSE", "REOPEN")
