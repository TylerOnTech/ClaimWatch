from __future__ import annotations

import pytest

from claimwatch.config import GenerationConfig, load_config
from claimwatch.defects import inject_defects
from claimwatch.generator import generate_baseline


@pytest.fixture(scope="session")
def ci_config() -> GenerationConfig:
    return load_config(profile="ci")


@pytest.fixture(scope="session")
def baseline(ci_config):
    return generate_baseline(ci_config)


@pytest.fixture(scope="session")
def injected(ci_config, baseline):
    raw, manifest = inject_defects(baseline, ci_config)
    return raw, manifest
