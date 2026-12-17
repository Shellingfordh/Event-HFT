#!/usr/bin/env python3
"""Align/dedupe/drop-late events for production Replay inputs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.recorder import read_jsonl, write_jsonl
from src.replay.align import align_feed
from src.replay.engine import load_feed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, nargs="+", help="JSONL file(s) or dirs (market/events)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-event-lag-ms", type=int, default=1500)
    ap.add_argument("--keep-late-events", action="store_true")
    args = ap.parse_args()

    rows = load_feed(args.input)
    aligned, stats = align_feed(
        rows,
        drop_late_events=not args.keep_late_events,
        max_event_lag_ms=args.max_event_lag_ms,
        dedupe=True,
    )
    write_jsonl(args.out, aligned)
    print(json.dumps({"out": args.out, "stats": stats.__dict__}, indent=2))


if __name__ == "__main__":
    main()
