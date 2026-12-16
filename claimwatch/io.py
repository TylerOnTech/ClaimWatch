"""Reading and writing generated datasets as Parquet with explicit schemas."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from claimwatch.config import DEFAULT_OUTPUT_ROOT
from claimwatch.schemas import RAW_TABLES

Row = dict[str, Any]


def profile_dir(profile: str, root: Path = DEFAULT_OUTPUT_ROOT) -> Path:
    return Path(root) / profile


def clean_dir(profile: str, root: Path = DEFAULT_OUTPUT_ROOT) -> Path:
    return profile_dir(profile, root) / "clean"


def raw_dir(profile: str, root: Path = DEFAULT_OUTPUT_ROOT) -> Path:
    return profile_dir(profile, root) / "raw"


def manifest_path(profile: str, root: Path = DEFAULT_OUTPUT_ROOT) -> Path:
    # Stored outside raw/ so that loaders never pick it up.
    return profile_dir(profile, root) / "manifest" / "defect_manifest.csv"


def write_tables(tables: dict[str, list[Row]], directory: Path) -> dict[str, int]:
    directory.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, spec in RAW_TABLES.items():
        rows = tables[name]
        schema = spec.arrow_schema()
        columns = {col: [r.get(col) for r in rows] for col in schema.names}
        table = pa.Table.from_pydict(columns, schema=schema)
        pq.write_table(table, directory / f"{name}.parquet")
        counts[name] = table.num_rows
    (directory / "_counts.json").write_text(json.dumps(counts, indent=2) + "\n")
    return counts


def read_tables(directory: Path) -> dict[str, list[Row]]:
    missing = [n for n in RAW_TABLES if not (directory / f"{n}.parquet").exists()]
    if missing:
        raise FileNotFoundError(
            f"Missing source files in {directory}: {', '.join(missing)}. "
            "Run `make data PROFILE=<profile>` first."
        )
    return {
        name: pq.read_table(directory / f"{name}.parquet", schema=spec.arrow_schema()).to_pylist()
        for name, spec in RAW_TABLES.items()
    }
