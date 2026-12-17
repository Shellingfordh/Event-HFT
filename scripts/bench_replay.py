#!/usr/bin/env python3
"""Capacity / latency bench for ReplayEngine on a feed."""

from __future__ import annotations

import argparse
import json
import resource
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.config import load_strategy_config
from src.replay.engine import ReplayEngine, load_feed


def rss_mb() -> float:
    # macOS ru_maxrss is bytes; Linux is KB — normalize roughly
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return rss / (1024 * 1024)
    return rss / 1024.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--config", default=str(ROOT / "configs" / "default.toml"))
    args = ap.parse_args()

    rows = load_feed([args.input])
    cfg = load_strategy_config(args.config)
    times_ms: list[float] = []
    decision_us: list[int] = []

    out_root = Path(args.out) if args.out else ROOT / "runs" / "bench_replay"
    for i in range(args.repeat):
        t0 = time.perf_counter()
        res = ReplayEngine(cfg, out_root / f"run_{i}").run([args.input])
        elapsed_ms = (time.perf_counter() - t0) * 1000
        times_ms.append(elapsed_ms)
        for d in res.decisions:
            if d.decision_us:
                decision_us.append(int(d.decision_us))

    def pct(xs: list[float] | list[int], p: float) -> float:
        if not xs:
            return 0.0
        s = sorted(xs)
        idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
        return float(s[idx])

    report = {
        "n_rows": len(rows),
        "repeat": args.repeat,
        "wall_ms": {
            "mean": statistics.mean(times_ms) if times_ms else 0.0,
            "p50": pct(times_ms, 50),
            "p95": pct(times_ms, 95),
            "p99": pct(times_ms, 99),
            "max": max(times_ms) if times_ms else 0.0,
        },
        "rows_per_sec": (len(rows) / (statistics.mean(times_ms) / 1000.0)) if times_ms and statistics.mean(times_ms) > 0 else 0.0,
        "decision_us": {
            "count": len(decision_us),
            "p50": pct(decision_us, 50),
            "p95": pct(decision_us, 95),
            "p99": pct(decision_us, 99),
            "max": max(decision_us) if decision_us else 0,
        },
        "rss_mb_max": rss_mb(),
    }
    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / "bench.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
