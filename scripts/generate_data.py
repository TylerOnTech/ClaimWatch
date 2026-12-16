"""Generate the clean synthetic baseline for a profile.

Usage:
    python scripts/generate_data.py --profile dev [--seed 123] [--config config/claimwatch.yml]
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from claimwatch.config import DEFAULT_CONFIG_PATH, DEFAULT_OUTPUT_ROOT, ConfigError, load_config
from claimwatch.generator import generate_baseline
from claimwatch.io import clean_dir, write_tables

log = logging.getLogger("claimwatch.generate")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--profile", default="dev", help="Volume profile from the config (full, dev, ci)"
    )
    parser.add_argument(
        "--seed", type=int, default=None, help="Override the configured random seed"
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    try:
        cfg = load_config(args.config, profile=args.profile, seed=args.seed)
    except ConfigError as exc:
        log.error("Invalid configuration: %s", exc)
        return 2

    started = time.perf_counter()
    tables = generate_baseline(cfg)
    out = clean_dir(cfg.profile, args.output_root)
    counts = write_tables(tables, out)
    log.info(
        "Profile=%s seed=%s window=%s..%s",
        cfg.profile,
        cfg.seed,
        cfg.history_start_date,
        cfg.as_of_date,
    )
    for name, n in counts.items():
        log.info("  %-34s %8d rows", name, n)
    log.info("Clean baseline written to %s in %.1fs", out, time.perf_counter() - started)
    return 0


if __name__ == "__main__":
    sys.exit(main())
