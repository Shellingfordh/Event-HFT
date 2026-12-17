#!/usr/bin/env python3
"""Generate a deterministic synthetic L2 + trades + X-like event feed for replay."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.research.synthetic import gen_feed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="testdata/synthetic/feed.jsonl")
    ap.add_argument("--n-books", type=int, default=80)
    ap.add_argument("--no-anomalies", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = gen_feed(n_books=args.n_books, inject_anomalies=not args.no_anomalies)
    with out.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n")
    print(f"wrote {len(rows)} rows -> {out}")


if __name__ == "__main__":
    main()
