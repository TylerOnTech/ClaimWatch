"""Configuration loading and validation for synthetic data generation."""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "claimwatch.yml"
DEFAULT_OUTPUT_ROOT = REPO_ROOT / "data" / "generated"
SEEDS_DIR = REPO_ROOT / "dbt_claimwatch" / "seeds"

DEFECT_TYPES: tuple[str, ...] = (
    "duplicate_claim_id",
    "missing_policy_reference",
    "missing_required_field",
    "nonexistent_policy_id",
    "nonexistent_adjuster_id",
    "invalid_coverage_reference",
    "loss_date_outside_policy_period",
    "reported_before_loss",
    "closed_before_reported",
    "invalid_claim_status",
    "incompatible_claim_coverage",
    "closure_inconsistency",
    "duplicate_payment_id",
    "invalid_payment",
    "orphaned_payment",
    "payment_exceeds_coverage_limit",
    "orphaned_reserve_transaction",
    "invalid_reserve_balance",
)

REQUIRED_PROFILE_KEYS = ("customers", "policies", "claims", "adjusters")
MAX_DEFECT_RATE = 0.05


class ConfigError(ValueError):
    """Raised when the generation configuration is invalid."""


@dataclass(frozen=True)
class Volumes:
    customers: int
    policies: int
    claims: int
    adjusters: int


@dataclass(frozen=True)
class GenerationConfig:
    seed: int
    history_start_date: dt.date
    as_of_date: dt.date
    profile: str
    volumes: Volumes
    state_weights: dict[str, float]
    product_mix: dict[str, float]
    defect_rates: dict[str, float] = field(default_factory=dict)

    @property
    def history_days(self) -> int:
        return (self.as_of_date - self.history_start_date).days


def _parse_date(value: Any, key: str) -> dt.date:
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ConfigError(f"{key} must be an ISO date (YYYY-MM-DD), got {value!r}") from exc


def _validate_weights(weights: Any, key: str) -> dict[str, float]:
    if not isinstance(weights, dict) or not weights:
        raise ConfigError(f"{key} must be a non-empty mapping")
    parsed = {str(k): float(v) for k, v in weights.items()}
    if any(v < 0 for v in parsed.values()):
        raise ConfigError(f"{key} weights must be non-negative")
    total = sum(parsed.values())
    if not math.isclose(total, 1.0, abs_tol=0.01):
        raise ConfigError(f"{key} weights must sum to 1.0 (got {total:.3f})")
    return parsed


def build_config(
    raw: dict[str, Any],
    profile: str = "full",
    seed: int | None = None,
) -> GenerationConfig:
    """Validate a raw configuration mapping and resolve one profile."""
    profiles = raw.get("profiles") or {}
    if profile not in profiles:
        raise ConfigError(f"Unknown profile {profile!r}; available: {sorted(profiles)}")
    prof = profiles[profile]
    missing = [k for k in REQUIRED_PROFILE_KEYS if k not in prof]
    if missing:
        raise ConfigError(f"Profile {profile!r} is missing keys: {missing}")
    volumes = Volumes(**{k: int(prof[k]) for k in REQUIRED_PROFILE_KEYS})
    if min(volumes.__dict__.values()) <= 0:
        raise ConfigError("All entity volumes must be positive integers")
    if volumes.policies < volumes.customers:
        raise ConfigError("policies must be >= customers (every customer holds a policy)")

    start = _parse_date(raw.get("history_start_date"), "history_start_date")
    as_of = _parse_date(raw.get("as_of_date"), "as_of_date")
    if (as_of - start).days < 365:
        raise ConfigError("as_of_date must be at least one year after history_start_date")

    states = _validate_weights(raw.get("state_weights"), "state_weights")
    products = _validate_weights(raw.get("product_mix"), "product_mix")
    unknown_products = set(products) - {"PERSONAL_AUTO", "HOMEOWNERS"}
    if unknown_products:
        raise ConfigError(f"Unsupported products in product_mix: {sorted(unknown_products)}")

    rates_raw = raw.get("defect_rates") or {}
    unknown = set(rates_raw) - set(DEFECT_TYPES)
    if unknown:
        raise ConfigError(f"Unknown defect types: {sorted(unknown)}")
    rates: dict[str, float] = {}
    for name in DEFECT_TYPES:
        rate = float(rates_raw.get(name, 0.0))
        if not 0.0 <= rate <= MAX_DEFECT_RATE:
            raise ConfigError(f"defect rate {name}={rate} must be between 0 and {MAX_DEFECT_RATE}")
        rates[name] = rate

    resolved_seed = int(raw.get("seed", 0) if seed is None else seed)
    return GenerationConfig(
        seed=resolved_seed,
        history_start_date=start,
        as_of_date=as_of,
        profile=profile,
        volumes=volumes,
        state_weights=states,
        product_mix=products,
        defect_rates=rates,
    )


def load_config(
    path: Path | str = DEFAULT_CONFIG_PATH,
    profile: str = "full",
    seed: int | None = None,
) -> GenerationConfig:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Configuration file not found: {path}")
    with path.open() as fh:
        raw = yaml.safe_load(fh) or {}
    return build_config(raw, profile=profile, seed=seed)
