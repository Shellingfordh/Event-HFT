from __future__ import annotations

from src.ingestion.binance_futures_book import BookState
from src.replay.align import align_feed


def test_book_snapshot_and_first_diff():
    book = BookState("BTCUSDT")
    book.apply_snapshot({"lastUpdateId": 100, "bids": [["100.0", "1"]], "asks": [["100.1", "1"]]})
    # Bridge snapshot: U <= lastUpdateId+1 <= u
    ok, reason = book.try_apply_diff({"U": 95, "u": 101, "b": [["100.0", "2"]], "a": []})
    assert ok and reason == "none"
    assert book.synced
    assert book.bids[100.0] == 2.0
    # Steady chain
    ok2, reason2 = book.try_apply_diff({"U": 102, "u": 103, "pu": 101, "b": [["100.0", "2.5"]], "a": []})
    assert ok2 and reason2 == "none"
    assert book.bids[100.0] == 2.5


def test_book_gap_triggers_resync_flag():
    book = BookState("BTCUSDT")
    book.apply_snapshot({"lastUpdateId": 10, "bids": [["1", "1"]], "asks": [["2", "1"]]})
    ok, _ = book.try_apply_diff({"U": 9, "u": 11, "b": [], "a": []})
    assert ok
    ok2, reason = book.try_apply_diff({"U": 20, "u": 21, "pu": 15, "b": [], "a": []})
    assert not ok2
    assert reason == "id_gap"
    assert book.gap_count >= 1
    assert not book.synced


def test_align_dedupes_events_and_keeps_earliest():
    rows = [
        {"kind": "market", "symbol": "BTCUSDT", "received_ts_ns": 100, "seq": 1, "bid": 1, "ask": 2, "last": 1.5},
        {"kind": "event", "event_id": "e1", "received_ts_ns": 50, "seq": 2, "event_type": "tweet", "payload": {}},
        {"kind": "event", "event_id": "e1", "received_ts_ns": 80, "seq": 3, "event_type": "tweet", "payload": {}},
        {"kind": "trade", "symbol": "BTCUSDT", "received_ts_ns": 60, "seq": 4, "price": 1.1, "size": 1, "side": "BUY"},
    ]
    out, stats = align_feed(rows)
    events = [r for r in out if r.get("kind") == "event"]
    assert len(events) == 1
    assert events[0]["received_ts_ns"] == 50
    assert stats.deduped >= 1


def test_align_drops_severely_late_ingest_event():
    rows = [
        {
            "kind": "event",
            "event_id": "late",
            "received_ts_ns": 10_000_000_000,
            "exchange_ts_ns": 1,
            "event_type": "tweet",
            "payload": {},
        },
        {"kind": "market", "symbol": "BTCUSDT", "received_ts_ns": 10_000_000_000, "seq": 1, "bid": 1, "ask": 2, "last": 1.5},
    ]
    out, stats = align_feed(rows, drop_late_events=True, max_event_lag_ms=1500)
    assert stats.late_events_dropped == 1
    assert not any(r.get("event_id") == "late" for r in out)
