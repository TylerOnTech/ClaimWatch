"""Evaluate data quality detection against the synthetic defect manifest.

Reads exceptions from the warehouse (mart_claims_quality_exceptions) and the
manifest from data/generated/<profile>/manifest/. Writes JSON and Markdown
results to data/generated/<profile>/evaluation/ and exits non-zero when recall
falls below --min-recall, so CI can gate on detection effectiveness.

Usage:
    python scripts/evaluate_detection.py --profile dev
    python scripts/evaluate_detection.py --profile dev --backend bigquery
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from claimwatch.config import DEFAULT_OUTPUT_ROOT, REPO_ROOT
from claimwatch.evaluation import Exception_, evaluate, read_manifest, render_markdown
from claimwatch.io import manifest_path, profile_dir
from claimwatch.loaders import DEFAULT_DUCKDB_PATH

log = logging.getLogger("claimwatch.evaluate")

QUERY = """
select rule_id, rule_type, source_table, source_record_id
from {relation}
"""


def fetch_exceptions_duckdb(database: Path, schema: str) -> list[Exception_]:
    import duckdb

    if not database.exists():
        raise FileNotFoundError(f"DuckDB warehouse not found: {database}. Run `make build` first.")
    with duckdb.connect(str(database), read_only=True) as con:
        rows = con.execute(
            QUERY.format(relation=f'"{schema}".mart_claims_quality_exceptions')
        ).fetchall()
    return [Exception_(*r) for r in rows]


def fetch_exceptions_bigquery(project: str, dataset: str) -> list[Exception_]:
    from google.cloud import bigquery

    client = bigquery.Client(project=project)
    sql = QUERY.format(relation=f"`{project}.{dataset}.mart_claims_quality_exceptions`")
    return [
        Exception_(r.rule_id, r.rule_type, r.source_table, r.source_record_id)
        for r in client.query(sql)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--profile", default="dev")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--backend", choices=["duckdb", "bigquery"], default="duckdb")
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(os.getenv("CLAIMWATCH_DUCKDB_PATH", DEFAULT_DUCKDB_PATH)),
    )
    parser.add_argument(
        "--min-recall", type=float, default=0.0, help="Fail when record-level recall is below this"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    load_dotenv(REPO_ROOT / ".env")

    try:
        manifest = read_manifest(manifest_path(args.profile, args.output_root))
        if args.backend == "duckdb":
            exceptions = fetch_exceptions_duckdb(args.database, "claimwatch_data_quality")
        else:
            project = os.environ["CLAIMWATCH_GCP_PROJECT"]
            dataset = os.getenv("CLAIMWATCH_DBT_DATASET", "claimwatch_dev") + "_data_quality"
            exceptions = fetch_exceptions_bigquery(project, dataset)
    except (FileNotFoundError, KeyError) as exc:
        log.error("%s", exc)
        return 2

    result = evaluate(manifest, exceptions)
    out_dir = profile_dir(args.profile, args.output_root) / "evaluation"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "detection_evaluation.json").write_text(
        json.dumps(result.to_dict(), indent=2) + "\n"
    )
    markdown = render_markdown(result)
    (out_dir / "detection_evaluation.md").write_text(markdown + "\n")
    print(markdown)

    if result.record_recall < args.min_recall:
        log.error(
            "Record-level recall %.4f is below the required %.4f",
            result.record_recall,
            args.min_recall,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
