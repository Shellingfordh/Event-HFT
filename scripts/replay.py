#!/usr/bin/env python3
"""Deterministic event/market replay harness."""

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
from src.replay.engine import ReplayEngine


def main() -> None:
    ap = argparse.ArgumentParser(description="Replay Event-HFT feed in paper mode")
    ap.add_argument("--input", required=True, help="JSONL file or directory of JSONL feeds")
    ap.add_argument("--config", default=str(ROOT / "configs" / "default.toml"))
    ap.add_argument("--out", default="", help="Output run directory (default runs/<timestamp>)")
    ap.add_argument("--fill-mode", choices=["mid", "hftbacktest"], default="")
    ap.add_argument("--ab-mode", default="", help="micro_only|micro_temporal|event_only|event_micro|full")
    ap.add_argument("--override", action="append", default=[], help="dotted.key=value (repeatable)")
    args = ap.parse_args()

    cfg = load_strategy_config(args.config)
    overrides: dict = {}
    if args.fill_mode:
        overrides["execution.fill_mode"] = args.fill_mode
    if args.ab_mode:
        overrides["signal.ab_mode"] = args.ab_mode
        if args.ab_mode in {"micro_only", "event_only"}:
            overrides["signal.use_temporal_memory"] = False
        if args.ab_mode in {"micro_temporal", "full"}:
            overrides["signal.use_temporal_memory"] = True
    for item in args.override:
        if "=" not in item:
            raise SystemExit(f"bad --override {item}, expected key=value")
        k, v = item.split("=", 1)
        try:
            parsed: object = json.loads(v)
        except json.JSONDecodeError:
            parsed = v
        overrides[k] = parsed
    if overrides:
        cfg = apply_overrides(cfg, overrides)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else ROOT / "runs" / f"replay_{stamp}"
    result = ReplayEngine(cfg, out).run([args.input])
    print(json.dumps({"run_dir": str(result.run_dir), "metrics": result.metrics, "stats": result.stats.__dict__}, indent=2))


if __name__ == "__main__":
    main()
