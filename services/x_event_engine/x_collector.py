#!/usr/bin/env python3
"""X/Twitter filtered stream collector. Default requires token; --demo needs none."""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

TOKEN = os.getenv("X_BEARER_TOKEN", "")
URL = os.getenv("X_STREAM_URL", "https://api.x.com/2/tweets/search/stream")
OUT = Path("data/x_raw.jsonl")


def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}", "User-Agent": "event-hft-v5"}


def write_row(path: Path, raw: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(raw, separators=(",", ":"), ensure_ascii=False) + "\n")


def demo(path: Path, n: int = 5) -> None:
    samples = [
        {"text": "$BTC BREAKING partnership surge https://example.com", "direction": "LONG", "impact": 0.9},
        {"text": "$ETH hack exploit rumors", "direction": "SHORT", "impact": 0.85},
        {"text": "random chat no signal", "direction": "FLAT", "impact": 0.1},
        {"text": "$BTC ETF approve bullish", "direction": "LONG", "impact": 0.88},
        {"text": "$BTC dump fear", "direction": "SHORT", "impact": 0.8},
    ]
    for i in range(n):
        s = samples[i % len(samples)]
        now = time.time_ns()
        raw = {
            "data": {
                "id": f"demo-{i}",
                "text": s["text"],
                "author_id": "demo",
                "created_at": "1970-01-01T00:00:00.000Z",
            },
            "_received_ns": now,
            "_demo": True,
            "event_id": f"demo-{i}",
            "direction": s["direction"],
            "impact": s["impact"],
        }
        write_row(path, raw)
        print(json.dumps(raw, ensure_ascii=False))
        time.sleep(0.05)


def stream(path: Path) -> None:
    if not TOKEN:
        raise SystemExit("X_BEARER_TOKEN is required (or pass --demo)")
    req = urllib.request.Request(
        URL + "?tweet.fields=id,text,author_id,created_at,public_metrics&expansions=author_id&user.fields=username,public_metrics,verified",
        headers=headers(),
    )
    while True:
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                for line in r:
                    if not line.strip():
                        continue
                    raw = json.loads(line)
                    raw["_received_ns"] = time.time_ns()
                    write_row(path, raw)
                    print(json.dumps(raw, ensure_ascii=False))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as ex:
            print("stream reconnect:", ex)
            time.sleep(2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="Write local demo events; no API token")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--n", type=int, default=5)
    args = ap.parse_args()
    path = Path(args.out)
    if args.demo:
        demo(path, n=args.n)
    else:
        stream(path)


if __name__ == "__main__":
    main()
