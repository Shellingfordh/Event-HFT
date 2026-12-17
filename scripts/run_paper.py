#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.models import Event, MarketSnapshot
from src.core.pipeline import EventPipeline
from src.signals.baseline_alpha import BaselineAlpha


def main() -> None:
    pipeline = EventPipeline(BaselineAlpha())
    event = Event(
        "tweet",
        1_700_000_000_000_000_100,
        "demo",
        "demo-1",
        {
            "text": "$BTC BREAKING partnership surge https://example.com",
            "direction": "LONG",
            "relevance": 0.9,
            "novelty": 0.9,
            "credibility": 0.9,
            "impact": 0.9,
        },
    )
    market = MarketSnapshot("BTCUSDT", 1_700_000_000_000_000_200, 63800, 63801, 63800.5, 12, 4)
    print(pipeline.process(event, market))


if __name__ == "__main__":
    main()
