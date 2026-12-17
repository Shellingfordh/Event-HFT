#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [[ "${1:-}" == "--demo" ]]; then
  python3 services/x_event_engine/x_collector.py --demo --out data/x_raw.jsonl
else
  python3 services/x_event_engine/x_collector.py --out data/x_raw.jsonl
fi
