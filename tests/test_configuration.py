from __future__ import annotations

import copy
import datetime as dt

import pytest
import yaml

from claimwatch.config import (
    DEFAULT_CONFIG_PATH,
    DEFECT_TYPES,
    ConfigError,
    build_config,
    load_config,
)
from claimwatch.defects import EXPECTED_RULE


@pytest.fixture()
def raw_config() -> dict:
    return yaml.safe_load(DEFAULT_CONFIG_PATH.read_text())


@pytest.mark.parametrize("profile", ["full", "dev", "ci"])
def test_every_shipped_profile_is_valid(profile):
    cfg = load_config(profile=profile)
    assert cfg.profile == profile
    assert cfg.history_days >= 3 * 365 - 1, "at least three years of history"


def test_full_profile_matches_target_entity_volumes():
    v = load_config(profile="full").volumes
    assert (v.customers, v.policies, v.claims, v.adjusters) == (10_000, 15_000, 25_000, 150)


def test_seed_override(raw_config):
    assert build_config(raw_config, profile="ci", seed=7).seed == 7
    assert build_config(raw_config, profile="ci").seed == raw_config["seed"]


def test_default_defect_rates_stay_within_one_to_three_percent_per_table(raw_config):
    rates = build_config(raw_config).defect_rates
    claim_types = [
        t
        for t in DEFECT_TYPES
        if EXPECTED_RULE[t]
        in (
            "DQ001",
            "DQ003",
            "DQ004",
            "DQ005",
            "DQ006",
            "DQ007",
            "DQ008",
            "DQ009",
            "DQ010",
            "DQ011",
            "DQ012",
            "DQ017",
        )
    ]
    assert 0.01 <= sum(rates[t] for t in claim_types) <= 0.03


def test_unknown_profile_is_rejected(raw_config):
    with pytest.raises(ConfigError, match="Unknown profile"):
        build_config(raw_config, profile="nope")


def test_weights_must_sum_to_one(raw_config):
    bad = copy.deepcopy(raw_config)
    bad["state_weights"]["IN"] = 0.9
    with pytest.raises(ConfigError, match="sum to 1.0"):
        build_config(bad)


def test_unknown_defect_type_is_rejected(raw_config):
    bad = copy.deepcopy(raw_config)
    bad["defect_rates"]["made_up_defect"] = 0.01
    with pytest.raises(ConfigError, match="Unknown defect types"):
        build_config(bad)


def test_defect_rate_upper_bound(raw_config):
    bad = copy.deepcopy(raw_config)
    bad["defect_rates"]["duplicate_claim_id"] = 0.5
    with pytest.raises(ConfigError, match="must be between"):
        build_config(bad)


def test_policies_cannot_be_fewer_than_customers(raw_config):
    bad = copy.deepcopy(raw_config)
    bad["profiles"]["ci"]["policies"] = 10
    with pytest.raises(ConfigError, match="policies must be >= customers"):
        build_config(bad, profile="ci")


def test_history_window_must_cover_a_year(raw_config):
    bad = copy.deepcopy(raw_config)
    bad["as_of_date"] = (
        dt.date.fromisoformat(bad["history_start_date"]) + dt.timedelta(days=100)
    ).isoformat()
    with pytest.raises(ConfigError, match="at least one year"):
        build_config(bad)


def test_missing_config_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.yml")


def test_every_defect_type_maps_to_a_detection_rule():
    assert set(EXPECTED_RULE) == set(DEFECT_TYPES)
    assert len(set(EXPECTED_RULE.values())) == len(DEFECT_TYPES)


def test_dbt_as_of_date_matches_generator_config(raw_config):
    from claimwatch.config import REPO_ROOT

    project = yaml.safe_load((REPO_ROOT / "dbt_claimwatch" / "dbt_project.yml").read_text())
    assert project["vars"]["as_of_date"] == raw_config["as_of_date"]
