"""Load generated raw tables into a local DuckDB warehouse file.

This is the credential-free execution path used for local development, the
local demo, and CI. BigQuery remains the primary deployment target.

Usage:
    python scripts/load_duckdb.py --profile dev [--database data/warehouse/claimwatch.duckdb]
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from claimwatch.config import DEFAULT_OUTPUT_ROOT
from claimwatch.io import raw_dir
from claimwatch.loaders import DEFAULT_DUCKDB_PATH, LoadError, load_duckdb

log = logging.getLogger("claimwatch.load_duckdb")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--profile", default="dev")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(os.getenv("CLAIMWATCH_DUCKDB_PATH", DEFAULT_DUCKDB_PATH)),
    )
    parser.add_argument("--schema", default=os.getenv("CLAIMWATCH_RAW_DATASET", "claimwatch_raw"))
    parser.add_argument("--tables", nargs="*")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    try:
        results = load_duckdb(
            raw_dir(args.profile, args.output_root), args.database, args.schema, args.tables
        )
    except LoadError as exc:
        log.error("%s", exc)
        return 2
    failed = [r for r in results if not r.ok]
    log.info(
        "DuckDB load finished (%s): %d succeeded, %d failed",
        args.database,
        len(results) - len(failed),
        len(failed),
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
