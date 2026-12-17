#!/usr/bin/env python3
"""
Record Binance USDT-M futures L2 depth + aggTrades to JSONL (no trading keys).

Example (5 minutes smoke):
  python3 scripts/record_binance_futures.py --symbol BTCUSDT --duration-sec 300 \\
    --out data/binance_futures/btcusdt_5m.jsonl

For production-grade tuning windows use >= 3600 (1h). Still paper/research only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.ingestion.binance_futures_recorder import record_blocking


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--duration-sec", type=float, default=60.0)
    ap.add_argument("--out", default="")
    ap.add_argument("--emit-every-n-diffs", type=int, default=1)
    ap.add_argument("--depth-levels", type=int, default=10)
    ap.add_argument("--market", choices=["futures", "spot"], default="futures")
    args = ap.parse_args()

    out = args.out or str(
        ROOT / "data" / "binance_futures" / f"{args.symbol.lower()}_{args.market}_{int(args.duration_sec)}s.jsonl"
    )
    # Truncate previous file for a clean session
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text("")

    stats = record_blocking(
        args.symbol,
        out,
        args.duration_sec,
        emit_every_n_diffs=args.emit_every_n_diffs,
        depth_levels=args.depth_levels,
        market_type=args.market,
    )
    print(json.dumps({"out": out, "stats": stats.__dict__}, indent=2))
    if stats.markets < 1:
        raise SystemExit("recording produced no market rows — check network / symbol")


if __name__ == "__main__":
    main()
