#!/usr/bin/env python3
"""
Download public Binance Vision aggTrades (USDT-M futures) and convert to JSONL trades.

Note: Vision does not publish full historical L2. This path is for long-horizon *trade*
coverage; pair with recorded L2 sessions for production microstructure tests.

Example:
  python3 scripts/download_binance_vision_trades.py --symbol BTCUSDT --date 2024-01-01 \\
    --out data/binance_vision/btcusdt_trades_20240101.jsonl
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def vision_url(symbol: str, date: str) -> str:
    # daily aggTrades futures um
    return (
        "https://data.binance.vision/data/futures/um/daily/aggTrades/"
        f"{symbol.upper()}/{symbol.upper()}-aggTrades-{date}.zip"
    )


def convert_csv(text: str, symbol: str) -> list[dict]:
    rows: list[dict] = []
    reader = csv.reader(io.StringIO(text))
    # header may or may not exist depending on file vintage
    first = next(reader, None)
    if first is None:
        return []
    has_header = first and first[0].lower().startswith("agg")
    if not has_header:
        # treat first as data
        batch = [first]
    else:
        batch = []
    batch.extend(reader)
    seq = 0
    for cols in batch:
        if len(cols) < 6:
            continue
        # agg_trade_id, price, quantity, first_id, last_id, timestamp, is_buyer_maker
        price = float(cols[1])
        qty = float(cols[2])
        ts_ms = int(cols[5])
        buyer_maker = str(cols[6]).lower() in {"true", "1"}
        seq += 1
        ts_ns = ts_ms * 1_000_000
        rows.append(
            {
                "record_type": "trade",
                "kind": "trade",
                "symbol": symbol.upper(),
                "received_ts_ns": ts_ns,
                "timestamp_ns": ts_ns,
                "exchange_ts_ns": ts_ns,
                "seq": seq,
                "price": price,
                "size": qty,
                "side": "SELL" if buyer_maker else "BUY",
                "source": "binance_vision",
                "agg_trade_id": int(cols[0]) if cols[0].isdigit() else cols[0],
            }
        )
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--date", required=True, help="UTC date YYYY-MM-DD")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    out = Path(args.out) if args.out else ROOT / "data" / "binance_vision" / f"{args.symbol.lower()}_trades_{args.date}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    url = vision_url(args.symbol, args.date)
    print(f"GET {url}")
    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        r = client.get(url)
        r.raise_for_status()
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        name = zf.namelist()[0]
        text = zf.read(name).decode("utf-8", errors="replace")
    rows = convert_csv(text, args.symbol)
    with out.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n")
    print(json.dumps({"out": str(out), "n_trades": len(rows)}, indent=2))


if __name__ == "__main__":
    main()
