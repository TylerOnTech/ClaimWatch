"""Inject controlled data quality defects into a generated clean baseline.

Reads   data/generated/<profile>/clean/*.parquet
Writes  data/generated/<profile>/raw/*.parquet          (loaded to the warehouse)
        data/generated/<profile>/manifest/defect_manifest.csv  (ground truth, never loaded)

Usage:
    python scripts/inject_defects.py --profile dev
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from collections import Counter
from pathlib import Path

from claimwatch.config import DEFAULT_CONFIG_PATH, DEFAULT_OUTPUT_ROOT, ConfigError, load_config
from claimwatch.defects import inject_defects
from claimwatch.io import clean_dir, manifest_path, raw_dir, read_tables, write_tables

log = logging.getLogger("claimwatch.inject")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--profile", default="dev")
    parser.add_argument(
        "--seed", type=int, default=None, help="Must match the seed used for generation"
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    try:
        cfg = load_config(args.config, profile=args.profile, seed=args.seed)
        clean = read_tables(clean_dir(cfg.profile, args.output_root))
    except (ConfigError, FileNotFoundError) as exc:
        log.error("%s", exc)
        return 2

    raw, manifest = inject_defects(clean, cfg)
    counts = write_tables(raw, raw_dir(cfg.profile, args.output_root))

    path = manifest_path(cfg.profile, args.output_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(manifest[0]) if manifest else ["defect_id"])
        writer.writeheader()
        writer.writerows(manifest)

    for name, n in counts.items():
        log.info("  %-34s %8d rows", name, n)
    for defect_type, n in sorted(Counter(m["defect_type"] for m in manifest).items()):
        log.info("  injected %-34s %5d", defect_type, n)
    log.info("%d defects injected; manifest written to %s", len(manifest), path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
