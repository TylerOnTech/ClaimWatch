"""Load generated raw tables into BigQuery (truncate-and-load, explicit schemas).

Authentication uses Google Application Default Credentials. Configuration comes
from environment variables (see .env.example):

    CLAIMWATCH_GCP_PROJECT   required
    CLAIMWATCH_RAW_DATASET   default claimwatch_raw
    CLAIMWATCH_BQ_LOCATION   default US

Usage:
    python scripts/load_bigquery.py --profile dev
    python scripts/load_bigquery.py --profile dev --tables raw_claims raw_claim_payments
    python scripts/load_bigquery.py --profile dev --dry-run
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

from claimwatch.config import DEFAULT_OUTPUT_ROOT, REPO_ROOT
from claimwatch.io import raw_dir
from claimwatch.loaders import (
    BigQuerySettings,
    LoadError,
    bigquery_load_plan,
    load_bigquery,
    resolve_tables,
    validate_source_files,
)

log = logging.getLogger("claimwatch.load_bigquery")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--profile", default="dev")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--tables", nargs="*", help="Subset of raw tables to load")
    parser.add_argument(
        "--dry-run", action="store_true", help="Validate files and print the load plan only"
    )
    parser.add_argument(
        "--create-dataset", action="store_true", help="Create the raw dataset if missing"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    load_dotenv(REPO_ROOT / ".env")

    source = raw_dir(args.profile, args.output_root)
    try:
        tables = resolve_tables(args.tables)
        validate_source_files(source, tables)
        settings = BigQuerySettings.from_env()
        if args.dry_run:
            for line in bigquery_load_plan(settings, tables):
                log.info("PLAN %s", line)
            log.info("Dry run only: no data was sent to BigQuery.")
            return 0
        results = load_bigquery(source, settings, tables, create_dataset=args.create_dataset)
    except LoadError as exc:
        log.error("%s", exc)
        return 2

    failed = [r for r in results if not r.ok]
    log.info(
        "BigQuery load finished: %d succeeded, %d failed", len(results) - len(failed), len(failed)
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
