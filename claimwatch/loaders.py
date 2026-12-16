"""Warehouse loaders for the raw layer.

Both loaders replace each table's contents on every run (truncate-and-load of a
full extract), so reruns never append duplicate rows. Each run stamps every row
with the same ``_ingested_at`` timestamp and logs per-table outcomes.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import logging
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from claimwatch.config import REPO_ROOT
from claimwatch.schemas import RAW_TABLE_NAMES, RAW_TABLES

log = logging.getLogger("claimwatch.load")

DEFAULT_DUCKDB_PATH = REPO_ROOT / "data" / "warehouse" / "claimwatch.duckdb"


class LoadError(RuntimeError):
    pass


@dataclass(frozen=True)
class LoadResult:
    table: str
    rows: int
    ok: bool
    message: str = ""


def resolve_tables(requested: Iterable[str] | None) -> list[str]:
    if not requested:
        return list(RAW_TABLE_NAMES)
    unknown = [t for t in requested if t not in RAW_TABLES]
    if unknown:
        raise LoadError(f"Unknown table(s): {unknown}. Valid: {list(RAW_TABLE_NAMES)}")
    return list(requested)


def validate_source_files(directory: Path, tables: list[str]) -> dict[str, Path]:
    if not directory.exists():
        raise LoadError(
            f"Source directory {directory} does not exist. Run `make data PROFILE=<profile>` first."
        )
    paths = {t: directory / f"{t}.parquet" for t in tables}
    missing = [str(p) for p in paths.values() if not p.exists()]
    if missing:
        raise LoadError(f"Missing source files: {missing}")
    for table, path in paths.items():
        file_cols = pq.read_schema(path).names
        expected = RAW_TABLES[table].column_names
        if file_cols != expected:
            raise LoadError(f"{path.name}: columns {file_cols} do not match schema {expected}")
    return paths


def _with_ingested_at(path: Path, table: str, ingested_at: dt.datetime) -> pa.Table:
    data = pq.read_table(path, schema=RAW_TABLES[table].arrow_schema())
    column = pa.array([ingested_at] * data.num_rows, type=pa.timestamp("us", tz="UTC"))
    return data.append_column(pa.field("_ingested_at", column.type), column)


# ------------------------------------------------------------------- DuckDB
def load_duckdb(
    source_dir: Path,
    database: Path = DEFAULT_DUCKDB_PATH,
    schema: str = "claimwatch_raw",
    tables: Iterable[str] | None = None,
) -> list[LoadResult]:
    import duckdb

    names = resolve_tables(tables)
    paths = validate_source_files(source_dir, names)
    database.parent.mkdir(parents=True, exist_ok=True)
    ingested_at = dt.datetime.now(dt.UTC).replace(microsecond=0)
    results = []
    with duckdb.connect(str(database)) as con:
        con.execute(f'create schema if not exists "{schema}"')
        for table in names:
            spec = RAW_TABLES[table]
            try:
                arrow_table = _with_ingested_at(paths[table], table, ingested_at)
                columns = ", ".join(f'"{n}" {t}' for n, t in spec.duckdb_columns())
                con.execute("begin transaction")
                con.execute(f'create or replace table "{schema}"."{table}" ({columns})')
                con.register("incoming", arrow_table)
                con.execute(f'insert into "{schema}"."{table}" select * from incoming')
                con.unregister("incoming")
                con.execute("commit")
                (count,) = con.execute(f'select count(*) from "{schema}"."{table}"').fetchone()
                if count != arrow_table.num_rows:
                    raise LoadError(
                        f"row count mismatch: file={arrow_table.num_rows} table={count}"
                    )
                results.append(LoadResult(table, count, True))
                log.info("Loaded %-34s %8d rows -> duckdb %s.%s", table, count, schema, table)
            except (duckdb.Error, LoadError, OSError) as exc:
                with contextlib.suppress(duckdb.Error):  # no open transaction
                    con.execute("rollback")
                results.append(LoadResult(table, 0, False, str(exc)))
                log.error("Failed to load %s: %s", table, exc)
    return results


# ----------------------------------------------------------------- BigQuery
@dataclass(frozen=True)
class BigQuerySettings:
    project: str
    dataset: str
    location: str

    @classmethod
    def from_env(cls) -> BigQuerySettings:
        project = os.getenv("CLAIMWATCH_GCP_PROJECT", "").strip()
        if not project:
            raise LoadError(
                "CLAIMWATCH_GCP_PROJECT is not set. "
                "Copy .env.example to .env and set your project ID."
            )
        return cls(
            project=project,
            dataset=os.getenv("CLAIMWATCH_RAW_DATASET", "claimwatch_raw"),
            location=os.getenv("CLAIMWATCH_BQ_LOCATION", "US"),
        )


def bigquery_load_plan(settings: BigQuerySettings, tables: list[str]) -> list[str]:
    lines = []
    for t in tables:
        spec = RAW_TABLES[t]
        part = (
            f"partition MONTH({spec.partition_column})"
            if spec.partition_column
            else "unpartitioned"
        )
        clus = f"cluster({', '.join(spec.cluster_columns)})" if spec.cluster_columns else ""
        lines.append(
            f"{settings.project}.{settings.dataset}.{t}: WRITE_TRUNCATE, {part} {clus}".rstrip()
        )
    return lines


def load_bigquery(
    source_dir: Path,
    settings: BigQuerySettings,
    tables: Iterable[str] | None = None,
    create_dataset: bool = False,
) -> list[LoadResult]:
    """Load raw tables with Application Default Credentials. Never reads key files itself."""
    try:
        from google.api_core.exceptions import GoogleAPIError, NotFound
        from google.auth.exceptions import DefaultCredentialsError
        from google.cloud import bigquery
    except ImportError as exc:
        raise LoadError(
            "google-cloud-bigquery is not installed: pip install -e '.[bigquery]'"
        ) from exc

    names = resolve_tables(tables)
    paths = validate_source_files(source_dir, names)
    try:
        client = bigquery.Client(project=settings.project, location=settings.location)
    except DefaultCredentialsError as exc:
        raise LoadError(
            "No Google credentials found. Run `gcloud auth application-default login` "
            "or set GOOGLE_APPLICATION_CREDENTIALS outside the repository."
        ) from exc

    dataset_ref = f"{settings.project}.{settings.dataset}"
    try:
        client.get_dataset(dataset_ref)
    except NotFound as exc:
        if not create_dataset:
            raise LoadError(
                f"Dataset {dataset_ref} does not exist. Create it, or rerun with --create-dataset."
            ) from exc
        ds = bigquery.Dataset(dataset_ref)
        ds.location = settings.location
        client.create_dataset(ds)
        log.info("Created dataset %s in %s", dataset_ref, settings.location)

    ingested_at = dt.datetime.now(dt.UTC).replace(microsecond=0)
    results = []
    for table in names:
        spec = RAW_TABLES[table]
        try:
            arrow_table = _with_ingested_at(paths[table], table, ingested_at)
            buffer = io.BytesIO()
            pq.write_table(arrow_table, buffer)
            buffer.seek(0)
            job_config = bigquery.LoadJobConfig(
                source_format=bigquery.SourceFormat.PARQUET,
                write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
                schema=[
                    bigquery.SchemaField(name, bq_type, mode="NULLABLE", description=desc)
                    for name, bq_type, desc in spec.bigquery_fields()
                ],
                decimal_target_types=["NUMERIC", "BIGNUMERIC"],
            )
            if spec.partition_column:
                job_config.time_partitioning = bigquery.TimePartitioning(
                    type_=bigquery.TimePartitioningType.MONTH, field=spec.partition_column
                )
            if spec.cluster_columns:
                job_config.clustering_fields = list(spec.cluster_columns)
            job = client.load_table_from_file(
                buffer, f"{dataset_ref}.{table}", job_config=job_config
            )
            job.result()
            loaded = client.get_table(f"{dataset_ref}.{table}").num_rows
            if loaded != arrow_table.num_rows:
                raise LoadError(f"row count mismatch: file={arrow_table.num_rows} table={loaded}")
            results.append(LoadResult(table, loaded, True))
            log.info("Loaded %-34s %8d rows -> %s.%s", table, loaded, dataset_ref, table)
        except (GoogleAPIError, LoadError, OSError) as exc:
            results.append(LoadResult(table, 0, False, str(exc)))
            log.error("Failed to load %s: %s", table, exc)
    return results
