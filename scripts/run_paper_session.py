#!/usr/bin/env python3
"""
Paper session: record live Binance futures market briefly and run paper Replay.

Still NO live orders. Requires network.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.config import apply_overrides, load_strategy_config
from src.ingestion.binance_futures_recorder import record_blocking
from src.replay.align import align_feed
from src.replay.engine import ReplayEngine, load_feed
from src.core.recorder import write_jsonl


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--duration-sec", type=float, default=120.0)
    ap.add_argument("--out", default="")
    ap.add_argument("--config", default=str(ROOT / "configs" / "default.toml"))
    ap.add_argument("--market", choices=["futures", "spot"], default="spot")
    args = ap.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else ROOT / "runs" / f"paper_session_{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "raw_market.jsonl"
    raw.write_text("")
    stats = record_blocking(args.symbol, raw, args.duration_sec, market_type=args.market)
    rows = load_feed([raw])
    aligned, align_stats = align_feed(rows)
    feed = out / "aligned.jsonl"
    write_jsonl(feed, aligned)

    cfg = apply_overrides(
        load_strategy_config(args.config),
        {
            "execution.mode": "paper",
            "risk.dry_run": True,
            "execution.fill_mode": "hftbacktest",
        },
    )
    result = ReplayEngine(cfg, out / "paper_replay").run([feed])
    report = {
        "record_stats": stats.__dict__,
        "align_stats": align_stats.__dict__,
        "metrics": result.metrics,
        "note": "Paper only. Live trading disabled.",
    }
    (out / "paper_session.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
