#!/usr/bin/env python3
"""Pick the same spot-check rows for the same seed. Human fields stay empty."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from payloq_benchmark.spotcheck import sample_spotcheck_rows, write_spotcheck_csv


def _load(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        if not row.get("interpretation_score") and row.get("code_interpretation_score"):
            row["interpretation_score"] = row["code_interpretation_score"]
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sample spot-check rows. The same seed selects the same row ids."
    )
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--every", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--batch-id", default="sample")
    args = parser.parse_args(argv)
    rows = _load(args.csv_path)
    picked = sample_spotcheck_rows(rows, seed=args.seed, every=args.every)
    write_spotcheck_csv(args.out, picked, batch_id=args.batch_id)
    print(f"sampled {len(picked)} of {len(rows)} rows seed={args.seed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
