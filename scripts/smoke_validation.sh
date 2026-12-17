#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

python3 scripts/gen_synthetic_feed.py --out testdata/synthetic/feed.jsonl
python3 scripts/replay.py --input testdata/synthetic/feed.jsonl --out runs/smoke_replay
python3 scripts/run_ab.py --input testdata/synthetic/feed.jsonl --out runs/smoke_ab --modes A,B,C,D,E
python3 scripts/compare_fills.py --input testdata/synthetic/feed.jsonl --out runs/smoke_fills
python3 scripts/fetch_binance_sample.py --from-fixture testdata/binance/fixture.json --out testdata/binance/sample_feed.jsonl
python3 scripts/replay.py --input testdata/binance/sample_feed.jsonl --out runs/smoke_binance
python3 scripts/iterate_method.py --out runs/smoke_iterate
python3 -m pytest -q
echo "smoke_validation ok"
