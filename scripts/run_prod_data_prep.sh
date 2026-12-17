#!/usr/bin/env bash
# Prepare + validate production-grade *data* testing path (still no Live orders).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

SYMBOL="${SYMBOL:-BTCUSDT}"
DURATION_SEC="${DURATION_SEC:-0}"   # 0 = skip live record; use prod-shaped synthetic
MARKET="${MARKET:-futures}"         # futures | spot (spot often works when futures returns 451)
OUT="${OUT:-runs/prod_prep}"

mkdir -p "$OUT" data/binance_futures
python3 -m pip install -q -r requirements.txt

echo "== unit/book/align/replay tests =="
python3 -m pytest -q tests/test_binance_book_align.py tests/test_replay_no_lookahead.py tests/test_metrics_ab_sweep.py

if [[ "$DURATION_SEC" != "0" ]]; then
  echo "== live record ${SYMBOL} market=${MARKET} for ${DURATION_SEC}s =="
  FEED="$OUT/${SYMBOL}_${MARKET}.jsonl"
  : > "$FEED"
  python3 scripts/record_binance_futures.py --symbol "$SYMBOL" --market "$MARKET" --duration-sec "$DURATION_SEC" --out "$FEED"
  python3 scripts/align_feed.py --input "$FEED" --out "$OUT/aligned.jsonl"
else
  echo "== no DURATION_SEC; generating prod-shaped synthetic capacity feed =="
  python3 scripts/gen_prod_shaped_feed.py --n-books 2000 --out "$OUT/prod_shaped.jsonl"
  python3 scripts/align_feed.py --input "$OUT/prod_shaped.jsonl" --out "$OUT/aligned.jsonl"
fi

FEED_ALIGNED="$OUT/aligned.jsonl"

echo "== bench =="
python3 scripts/bench_replay.py --input "$FEED_ALIGNED" --out "$OUT/bench" --repeat 2

echo "== compare fills =="
python3 scripts/compare_fills.py --input "$FEED_ALIGNED" --out "$OUT/fills"

echo "== iterate on feed =="
python3 scripts/iterate_method.py --input "$FEED_ALIGNED" --align --out "$OUT/iterate"

echo "prod_data_prep ok -> $OUT"
echo "For a real 1h capture: DURATION_SEC=3600 OUT=runs/prod_1h bash scripts/run_prod_data_prep.sh"
