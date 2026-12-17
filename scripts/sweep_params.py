#!/usr/bin/env python3
"""Grid/walk-forward parameter sweep with promote/reject stability gate."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.config import load_strategy_config
from src.research.sweep import DEFAULT_GRID, run_sweep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--config", default=str(ROOT / "configs" / "default.toml"))
    ap.add_argument("--out", default="")
    ap.add_argument("--train-frac", type=float, default=0.6)
    ap.add_argument(
        "--grid-json",
        default="",
        help='Optional JSON object of {dotted.key: [values...]}',
    )
    args = ap.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else ROOT / "runs" / f"sweep_{stamp}"
    cfg = load_strategy_config(args.config)
    grid = DEFAULT_GRID
    if args.grid_json:
        grid = json.loads(Path(args.grid_json).read_text() if args.grid_json.endswith(".json") and Path(args.grid_json).exists() else args.grid_json)

    report = run_sweep([args.input], out, grid=grid, base_cfg=cfg, train_frac=args.train_frac)
    print(f"candidates={len(report['candidates'])} promoted={len(report['promoted'])} rejected={len(report['rejected'])}")
    print(f"report -> {out / 'sweep_report.json'}")
    if report["promoted"]:
        print("promoted:", ", ".join(report["promoted"]))
    else:
        print("no candidates promoted (expected for tiny synthetic windows; gate is conservative)")


if __name__ == "__main__":
    main()
