#!/usr/bin/env python3
"""Run A/B matrix A–E on the same feed and write comparison summary."""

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
from src.research.ab import run_ab_matrix


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--config", default=str(ROOT / "configs" / "default.toml"))
    ap.add_argument("--out", default="")
    ap.add_argument("--modes", default="A,B,C,D,E")
    args = ap.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else ROOT / "runs" / f"ab_{stamp}"
    cfg = load_strategy_config(args.config)
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    summary = run_ab_matrix([args.input], out, base_cfg=cfg, modes=modes)

    print("rank mode label composite pnl fills entries fill_rate path1s late")
    for i, row in enumerate(summary["ranking"], 1):
        print(
            f"{i} {row['mode']} {row['label']} {row['composite_score']:.4f} {row['pnl']:.6f} "
            f"{row['n_fills']} {row['n_entries']} {row['fill_rate']:.2f} "
            f"{row['avg_path_1s']:.5f}"
        )
    print("diagnostics:", json.dumps(summary.get("diagnostics", {}), sort_keys=True))
    print(f"summary -> {out / 'ab_summary.json'}")


if __name__ == "__main__":
    main()
