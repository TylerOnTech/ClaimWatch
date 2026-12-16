from __future__ import annotations

import pytest

from claimwatch.io import write_tables
from claimwatch.loaders import (
    BigQuerySettings,
    LoadError,
    bigquery_load_plan,
    load_duckdb,
    resolve_tables,
    validate_source_files,
)

duckdb = pytest.importorskip("duckdb")


@pytest.fixture()
def raw_files(tmp_path, injected):
    raw, _ = injected
    directory = tmp_path / "raw"
    write_tables(raw, directory)
    return directory, raw


def test_duckdb_load_is_rerunnable_without_duplicates(tmp_path, raw_files):
    directory, raw = raw_files
    db = tmp_path / "wh.duckdb"
    load_duckdb(directory, db)
    results = load_duckdb(directory, db)  # second run must replace, not append
    assert all(r.ok for r in results)
    with duckdb.connect(str(db), read_only=True) as con:
        for name, rows in raw.items():
            (count,) = con.execute(f"select count(*) from claimwatch_raw.{name}").fetchone()
            assert count == len(rows), name
        (ingested,) = con.execute(
            "select count(distinct _ingested_at) from claimwatch_raw.raw_claims"
        ).fetchone()
        assert ingested == 1


def test_single_table_load(tmp_path, raw_files):
    directory, raw = raw_files
    results = load_duckdb(directory, tmp_path / "wh.duckdb", tables=["raw_claims"])
    assert [r.table for r in results] == ["raw_claims"]


def test_unknown_table_is_rejected():
    with pytest.raises(LoadError, match="Unknown table"):
        resolve_tables(["raw_nope"])


def test_missing_source_files_are_reported(tmp_path):
    with pytest.raises(LoadError, match="does not exist"):
        validate_source_files(tmp_path / "missing", ["raw_claims"])
    (tmp_path / "empty").mkdir()
    with pytest.raises(LoadError, match="Missing source files"):
        validate_source_files(tmp_path / "empty", ["raw_claims"])


def test_bigquery_settings_require_project(monkeypatch):
    monkeypatch.delenv("CLAIMWATCH_GCP_PROJECT", raising=False)
    with pytest.raises(LoadError, match="CLAIMWATCH_GCP_PROJECT"):
        BigQuerySettings.from_env()


def test_bigquery_plan_partitions_transactional_tables():
    settings = BigQuerySettings(project="p", dataset="d", location="US")
    plan = "\n".join(bigquery_load_plan(settings, ["raw_claims", "raw_customers"]))
    assert (
        "p.d.raw_claims: WRITE_TRUNCATE, partition MONTH(_extracted_at) cluster(claim_id)" in plan
    )
    assert "p.d.raw_customers: WRITE_TRUNCATE, unpartitioned" in plan
