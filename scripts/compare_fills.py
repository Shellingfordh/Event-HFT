#!/usr/bin/env python3
"""Compare mid-fill vs queue/latency-aware (hftbacktest-style) fills on the same feed."""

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
from src.execution.hftbacktest_adapter import HAS_HFTBACKTEST
from src.replay.engine import ReplayEngine


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--config", default=str(ROOT / "configs" / "default.toml"))
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else ROOT / "runs" / f"fill_compare_{stamp}"
    base = load_strategy_config(args.config)

    results = {}
    for mode in ("mid", "hftbacktest"):
        cfg = apply_overrides(base, {"execution.fill_mode": mode})
        res = ReplayEngine(cfg, out / mode).run([args.input])
        results[mode] = {"metrics": res.metrics, "stats": res.stats.__dict__}

    delta = {
        "pnl_mid_minus_hb": results["mid"]["metrics"]["pnl"] - results["hftbacktest"]["metrics"]["pnl"],
        "slip_mid": results["mid"]["metrics"]["avg_slippage"],
        "slip_hb": results["hftbacktest"]["metrics"]["avg_slippage"],
        "has_native_hftbacktest": HAS_HFTBACKTEST,
        "note": (
            "QueueAwareFillSimulator used when native hftbacktest is unavailable; "
            "install hftbacktest for LOB-native fills later."
        ),
    }
    payload = {"results": results, "delta": delta}
    out.mkdir(parents=True, exist_ok=True)
    (out / "compare.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps(payload["delta"], indent=2))
    print(f"wrote {out / 'compare.json'}")


if __name__ == "__main__":
    main()
