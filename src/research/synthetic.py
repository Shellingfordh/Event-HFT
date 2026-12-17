from __future__ import annotations

import math


def _book(symbol: str, ts: int, mid_px: float, imb: float, seq: int) -> dict:
    bid_sz = 10 * (1 + imb)
    ask_sz = 10 * (1 - imb)
    spread = 0.02
    bid = mid_px - spread / 2
    ask = mid_px + spread / 2
    return {
        "record_type": "market",
        "kind": "market",
        "symbol": symbol,
        "received_ts_ns": ts,
        "timestamp_ns": ts,
        "exchange_ts_ns": ts - 1_000_000,
        "seq": seq,
        "bid": round(bid, 4),
        "ask": round(ask, 4),
        "last": round(mid_px, 4),
        "bid_size": round(bid_sz, 4),
        "ask_size": round(ask_sz, 4),
        "bids": [[round(bid, 4), round(bid_sz, 4)]],
        "asks": [[round(ask, 4), round(ask_sz, 4)]],
        "source": "synthetic",
    }


def _trade(symbol: str, ts: int, px: float, size: float, side: str, seq: int) -> dict:
    return {
        "record_type": "trade",
        "kind": "trade",
        "symbol": symbol,
        "received_ts_ns": ts,
        "timestamp_ns": ts,
        "exchange_ts_ns": ts - 500_000,
        "seq": seq,
        "price": round(px, 4),
        "size": size,
        "side": side,
        "source": "synthetic",
    }


def _event(
    *,
    event_id: str,
    ts: int,
    direction: str,
    relevance: float,
    novelty: float,
    credibility: float,
    impact: float,
    seq: int,
    text: str,
) -> dict:
    return {
        "record_type": "event",
        "kind": "event",
        "event_type": "tweet",
        "event_id": event_id,
        "source": "synthetic_x",
        "received_ts_ns": ts,
        "timestamp_ns": ts,
        "seq": seq,
        "asset": "BTC",
        "direction": direction,
        "relevance": relevance,
        "novelty": novelty,
        "credibility": credibility,
        "impact": impact,
        "expected_duration_ms": 1500,
        "payload": {
            "text": text,
            "asset": "BTC",
            "direction": direction,
            "relevance": relevance,
            "novelty": novelty,
            "credibility": credibility,
            "impact": impact,
            "expected_duration_ms": 1500,
        },
    }


def gen_feed(
    *,
    n_books: int = 120,
    start_ns: int = 1_700_000_000_000_000_000,
    step_ns: int = 50_000_000,
    symbol: str = "BTCUSDT",
    inject_anomalies: bool = True,
) -> list[dict]:
    """
    Multi-episode synthetic feed so train/test splits both see tradeable events.

    Episodes (approx index):
      ~20  bullish + confirming micro (should favor event+micro)
      ~45  bullish + NON-confirming micro (event_only may false-fire)
      ~70  bearish + confirming micro (in later half for OOS)
      ~95  weak noise event
    """
    rows: list[dict] = []
    seq = 0
    mid = 100.0

    for i in range(n_books):
        ts = start_ns + i * step_ns
        mid = 100.0 + 0.008 * i + 0.03 * math.sin(i / 9.0)
        imb = 0.15 * math.sin(i / 6.0)
        seq += 1
        rows.append(_book(symbol, ts, mid, imb, seq))
        if i % 4 == 0:
            seq += 1
            rows.append(_trade(symbol, ts + 1_000_000, mid, 0.4, "BUY" if imb >= 0 else "SELL", seq))

    def episode_confirm_long(center: int, event_id: str) -> None:
        nonlocal seq, mid
        ets = start_ns + center * step_ns + 5_000_000
        seq += 1
        rows.append(
            _event(
                event_id=event_id,
                ts=ets,
                direction="LONG",
                relevance=0.9,
                novelty=0.85,
                credibility=0.9,
                impact=0.88,
                seq=seq,
                text="$BTC BREAKING partnership surge https://example.com",
            )
        )
        for j in range(6):
            i = center + 1 + j
            ts = start_ns + i * step_ns
            mid = 100.0 + 0.008 * i + 0.12 * (j + 1)
            seq += 1
            rows.append(_book(symbol, ts, mid, imb=0.55, seq=seq))
            seq += 1
            rows.append(_trade(symbol, ts + 2_000_000, mid + 0.01, 1.0, "BUY", seq))

    def episode_false_long(center: int, event_id: str) -> None:
        """Strong event text but market sells off / negative imbalance."""
        nonlocal seq, mid
        ets = start_ns + center * step_ns + 5_000_000
        seq += 1
        rows.append(
            _event(
                event_id=event_id,
                ts=ets,
                direction="LONG",
                relevance=0.9,
                novelty=0.9,
                credibility=0.85,
                impact=0.9,
                seq=seq,
                text="$BTC ETF approve bullish https://example.com",
            )
        )
        for j in range(6):
            i = center + 1 + j
            ts = start_ns + i * step_ns
            mid = 100.0 + 0.008 * i - 0.10 * (j + 1)
            seq += 1
            rows.append(_book(symbol, ts, mid, imb=-0.55, seq=seq))
            seq += 1
            rows.append(_trade(symbol, ts + 2_000_000, mid - 0.01, 1.0, "SELL", seq))

    def episode_confirm_short(center: int, event_id: str) -> None:
        nonlocal seq, mid
        ets = start_ns + center * step_ns + 5_000_000
        seq += 1
        rows.append(
            _event(
                event_id=event_id,
                ts=ets,
                direction="SHORT",
                relevance=0.9,
                novelty=0.85,
                credibility=0.88,
                impact=0.87,
                seq=seq,
                text="$BTC hack exploit dump https://example.com",
            )
        )
        for j in range(6):
            i = center + 1 + j
            ts = start_ns + i * step_ns
            mid = 100.0 + 0.008 * i - 0.12 * (j + 1)
            seq += 1
            rows.append(_book(symbol, ts, mid, imb=-0.55, seq=seq))
            seq += 1
            rows.append(_trade(symbol, ts + 2_000_000, mid - 0.01, 1.0, "SELL", seq))

    # Train-side episodes
    episode_confirm_long(18, "evt-bull-confirm-1")
    episode_false_long(42, "evt-bull-false-1")
    # Test-side / later episodes (OOS)
    episode_confirm_short(72, "evt-bear-confirm-1")
    episode_confirm_long(96, "evt-bull-confirm-2")

    # Weak noise
    seq += 1
    rows.append(
        _event(
            event_id="evt-weak-1",
            ts=start_ns + 55 * step_ns + 3_000_000,
            direction="SHORT",
            relevance=0.2,
            novelty=0.2,
            credibility=0.3,
            impact=0.1,
            seq=seq,
            text="random noise",
        )
    )

    if inject_anomalies:
        dup = dict(rows[5])
        seq += 1
        dup["seq"] = seq
        rows.append(dup)
        seq += 1
        rows.append(_trade(symbol, start_ns + 2 * step_ns + 500_000, 100.02, 0.1, "SELL", seq))
        # Late-decision marker
        late_ts = start_ns + 110 * step_ns
        seq += 1
        rows.append(_book(symbol, late_ts, 101.2, 0.1, -abs(seq)))
        # Stale event
        stale_ts = start_ns + 112 * step_ns
        seq += 1
        rows.append(
            _event(
                event_id="evt-stale-1",
                ts=stale_ts,
                direction="LONG",
                relevance=0.9,
                novelty=0.9,
                credibility=0.9,
                impact=0.9,
                seq=seq,
                text="$BTC stale",
            )
        )
        seq += 1
        rows.append(_book(symbol, stale_ts + 3_000_000_000, 102.0, 0.6, seq))

    rows.sort(key=lambda r: (r["received_ts_ns"], r.get("seq", 0)))
    return rows
