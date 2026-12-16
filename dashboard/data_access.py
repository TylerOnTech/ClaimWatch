"""Read-only access to the ClaimWatch reporting marts.

The dashboard reads finished mart tables only; all business logic lives in dbt.
Backends:
  duckdb   (default) the local warehouse built by `make build`
  bigquery the deployed marts; requires CLAIMWATCH_GCP_PROJECT and ADC
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[1]

# mart name -> dbt schema suffix (see dbt_project.yml +schema settings)
MART_SCHEMAS = {
    "mart_claims_overview": "reporting",
    "mart_claims_kpi_summary": "reporting",
    "mart_claims_operations": "reporting",
    "mart_claims_financials": "reporting",
    "mart_adjuster_performance": "reporting",
    "mart_claims_data_quality": "data_quality",
    "mart_claims_quality_exceptions": "data_quality",
    "mart_claims_quality_trends": "data_quality",
    "dq_rule_catalog": "data_quality",
}


@dataclass(frozen=True)
class Source:
    backend: str
    location: str
    base_schema: str

    @property
    def label(self) -> str:
        if self.backend == "bigquery":
            return f"BigQuery · {self.location}"
        return f"Local DuckDB warehouse · {Path(self.location).name}"


def current_source() -> Source:
    backend = os.getenv("CLAIMWATCH_DASHBOARD_BACKEND", "duckdb").lower()
    if backend == "bigquery":
        project = os.environ.get("CLAIMWATCH_GCP_PROJECT", "")
        return Source("bigquery", project, os.getenv("CLAIMWATCH_DBT_DATASET", "claimwatch_dev"))
    path = os.getenv(
        "CLAIMWATCH_DUCKDB_PATH", str(REPO_ROOT / "data" / "warehouse" / "claimwatch.duckdb")
    )
    return Source("duckdb", str(Path(path).resolve()), "claimwatch")


@st.cache_data(ttl=600, show_spinner=False)
def load_mart(name: str, source: Source) -> pd.DataFrame:
    schema = f"{source.base_schema}_{MART_SCHEMAS[name]}"
    if source.backend == "bigquery":
        from google.cloud import bigquery

        client = bigquery.Client(project=source.location)
        return client.query(f"select * from `{source.location}.{schema}.{name}`").to_dataframe()

    import duckdb

    if not Path(source.location).exists():
        raise FileNotFoundError(
            f"Warehouse not found at {source.location}. Run `make demo` (or `make build`) first."
        )
    with duckdb.connect(source.location, read_only=True) as con:
        df = con.execute(f'select * from "{schema}"."{name}"').df()
    # DECIMAL/NUMERIC columns arrive as Python Decimal objects; convert for plotting.
    return df.apply(lambda s: pd.to_numeric(s) if s.dtype == object and _is_decimal(s) else s)


def _is_decimal(series: pd.Series) -> bool:
    from decimal import Decimal

    sample = series.dropna()
    return len(sample) > 0 and isinstance(sample.iloc[0], Decimal)


def evaluation_results() -> dict | None:
    """Detection evaluation written by scripts/evaluate_detection.py, if present."""
    import json

    profile = os.getenv("CLAIMWATCH_PROFILE", "dev")
    path = REPO_ROOT / "data" / "generated" / profile / "evaluation" / "detection_evaluation.json"
    return json.loads(path.read_text()) if path.exists() else None
