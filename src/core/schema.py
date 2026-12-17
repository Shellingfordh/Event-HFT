from __future__ import annotations

from typing import Any

from src.core.models import (
    BookLevel,
    Event,
    EventSignal,
    Fill,
    MarketSnapshot,
    OrderIntent,
    TradeTick,
)

REQUIRED_TS = ("received_ts_ns", "timestamp_ns")


def _ts(row: dict[str, Any]) -> int:
    for key in ("received_ts_ns", "timestamp_ns"):
        if key in row and row[key] is not None:
            return int(row[key])
    raise KeyError("row missing received_ts_ns/timestamp_ns")


def parse_market(row: dict[str, Any]) -> MarketSnapshot:
    bids = tuple(BookLevel(**b) if isinstance(b, dict) else BookLevel(*b) for b in row.get("bids", ()))
    asks = tuple(BookLevel(**a) if isinstance(a, dict) else BookLevel(*a) for a in row.get("asks", ()))
    return MarketSnapshot(
        symbol=str(row.get("symbol", "BTCUSDT")),
        timestamp_ns=_ts(row),
        bid=float(row["bid"]),
        ask=float(row["ask"]),
        last=float(row.get("last", (float(row["bid"]) + float(row["ask"])) / 2)),
        bid_size=float(row.get("bid_size", 0.0)),
        ask_size=float(row.get("ask_size", 0.0)),
        exchange_ts_ns=row.get("exchange_ts_ns"),
        seq=int(row.get("seq", 0)),
        bids=bids,
        asks=asks,
        source=str(row.get("source", "market")),
    )


def parse_trade(row: dict[str, Any]) -> TradeTick:
    return TradeTick(
        symbol=str(row.get("symbol", "BTCUSDT")),
        timestamp_ns=_ts(row),
        price=float(row["price"]),
        size=float(row["size"]),
        side=row.get("side", "BUY"),
        exchange_ts_ns=row.get("exchange_ts_ns"),
        seq=int(row.get("seq", 0)),
        source=str(row.get("source", "trade")),
    )


def parse_event(row: dict[str, Any]) -> Event:
    payload = dict(row.get("payload", {}))
    # Allow flattened event-alpha fields in synthetic feeds.
    for key in (
        "text",
        "asset",
        "direction",
        "relevance",
        "novelty",
        "credibility",
        "impact",
        "expected_duration_ms",
    ):
        if key in row and key not in payload:
            payload[key] = row[key]
    return Event(
        event_type=row.get("event_type", "tweet"),
        timestamp_ns=_ts(row),
        source=str(row.get("source", "x")),
        event_id=str(row.get("event_id", row.get("id", "unknown"))),
        payload=payload,
        exchange_ts_ns=row.get("exchange_ts_ns"),
        seq=int(row.get("seq", 0)),
    )


def parse_event_signal(row: dict[str, Any]) -> EventSignal:
    return EventSignal(
        event_id=str(row.get("event_id", "unknown")),
        asset=str(row.get("asset", "BTC")),
        direction=row.get("direction", "FLAT"),
        relevance=float(row.get("relevance", 0.0)),
        novelty=float(row.get("novelty", 0.0)),
        credibility=float(row.get("credibility", 0.0)),
        impact=float(row.get("impact", 0.0)),
        expected_duration_ms=int(row.get("expected_duration_ms", 1000)),
        received_ts_ns=_ts(row),
        source=str(row.get("source", "event_alpha")),
        seq=int(row.get("seq", 0)),
    )


def parse_intent(row: dict[str, Any]) -> OrderIntent:
    return OrderIntent(
        symbol=str(row["symbol"]),
        side=row["side"],
        quantity=float(row["quantity"]),
        limit_price=row.get("limit_price"),
        reduce_only=bool(row.get("reduce_only", False)),
        client_tag=str(row.get("client_tag", "event-hft")),
        signal_id=str(row.get("signal_id", "")),
        timestamp_ns=int(row.get("timestamp_ns", row.get("received_ts_ns", 0))),
        order_type=str(row.get("order_type", "marketable_limit")),
        max_slippage_bps=float(row.get("max_slippage_bps", 5.0)),
        seq=int(row.get("seq", 0)),
    )


def parse_fill(row: dict[str, Any]) -> Fill:
    return Fill(
        fill_id=str(row["fill_id"]),
        order_id=str(row["order_id"]),
        symbol=str(row["symbol"]),
        side=row["side"],
        price=float(row["price"]),
        quantity=float(row["quantity"]),
        fee=float(row.get("fee", 0.0)),
        timestamp_ns=_ts(row),
        mode=row.get("mode", "paper"),
        simulated=bool(row.get("simulated", True)),
        seq=int(row.get("seq", 0)),
    )


def feed_kind(row: dict[str, Any]) -> str:
    explicit = row.get("record_type") or row.get("kind") or row.get("type")
    if explicit:
        return str(explicit)
    if "bid" in row and "ask" in row:
        return "market"
    if "price" in row and "size" in row and "side" in row and "event_id" not in row:
        return "trade"
    if "event_id" in row or row.get("event_type") == "tweet":
        return "event"
    raise ValueError(f"cannot infer feed kind for row keys={sorted(row)}")
