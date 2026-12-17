from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

EventType = Literal["tweet", "market", "system", "trade", "book"]
Side = Literal["BUY", "SELL"]
Action = Literal["LONG", "SHORT", "FLAT", "HOLD", "ENTER_LONG", "ENTER_SHORT", "EXIT"]
FillMode = Literal["mid", "hftbacktest", "paper"]


@dataclass(frozen=True)
class Event:
    event_type: EventType
    timestamp_ns: int  # received_ts_ns — strategy clock
    source: str
    event_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    exchange_ts_ns: int | None = None
    seq: int = 0

    @property
    def received_ts_ns(self) -> int:
        return self.timestamp_ns


@dataclass(frozen=True)
class BookLevel:
    price: float
    size: float


@dataclass(frozen=True)
class MarketSnapshot:
    symbol: str
    timestamp_ns: int  # received_ts_ns
    bid: float
    ask: float
    last: float
    bid_size: float = 0.0
    ask_size: float = 0.0
    exchange_ts_ns: int | None = None
    seq: int = 0
    bids: tuple[BookLevel, ...] = ()
    asks: tuple[BookLevel, ...] = ()
    source: str = "market"

    @property
    def received_ts_ns(self) -> int:
        return self.timestamp_ns

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def spread(self) -> float:
        return self.ask - self.bid

    @property
    def spread_bps(self) -> float:
        m = self.mid
        if m <= 0:
            return 0.0
        return (self.spread / m) * 10_000.0


@dataclass(frozen=True)
class TradeTick:
    symbol: str
    timestamp_ns: int
    price: float
    size: float
    side: Side
    exchange_ts_ns: int | None = None
    seq: int = 0
    source: str = "trade"

    @property
    def received_ts_ns(self) -> int:
        return self.timestamp_ns


@dataclass(frozen=True)
class EventSignal:
    event_id: str
    asset: str
    direction: Literal["LONG", "SHORT", "FLAT"]
    relevance: float
    novelty: float
    credibility: float
    impact: float
    expected_duration_ms: int
    received_ts_ns: int
    source: str = "event_alpha"
    seq: int = 0


@dataclass(frozen=True)
class MicroSignal:
    imbalance: float
    ofi: float
    pressure: float
    persistence: float
    liquidity: float
    microprice: float
    spread_bps: float
    velocity: float
    timestamp_ns: int


@dataclass(frozen=True)
class Signal:
    action: Action
    score: float
    reason_code: str
    timestamp_ns: int
    ttl_ms: int
    event_score: float = 0.0
    micro_score: float = 0.0
    late: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Decision:
    action: Action
    score: float
    reason: str
    timestamp_ns: int
    late: bool = False
    in_flight_blocked: bool = False
    event_score: float = 0.0
    micro_score: float = 0.0
    decision_us: int = 0
    signal_id: str = ""
    seq: int = 0


@dataclass(frozen=True)
class OrderIntent:
    symbol: str
    side: Side
    quantity: float
    limit_price: float | None
    reduce_only: bool = False
    client_tag: str = "event-hft"
    signal_id: str = ""
    timestamp_ns: int = 0
    order_type: str = "marketable_limit"
    max_slippage_bps: float = 5.0
    seq: int = 0


@dataclass(frozen=True)
class Fill:
    fill_id: str
    order_id: str
    symbol: str
    side: Side
    price: float
    quantity: float
    fee: float
    timestamp_ns: int
    mode: FillMode = "paper"
    simulated: bool = True
    seq: int = 0


@dataclass
class PositionState:
    symbol: str
    quantity: float = 0.0
    avg_entry: float = 0.0
    realized_pnl: float = 0.0
    last_update_ns: int = 0


def to_record(obj: Any, record_type: str) -> dict[str, Any]:
    """Serialize a dataclass-like object into a JSONL-friendly dict."""
    if hasattr(obj, "__dataclass_fields__"):
        payload = asdict(obj)
    elif isinstance(obj, dict):
        payload = dict(obj)
    else:
        raise TypeError(f"unsupported record object: {type(obj)}")
    payload["record_type"] = record_type
    return payload
