from __future__ import annotations

"""
OrderIntent <-> higher-fidelity fill adapter.

If `hftbacktest` is installed, HAS_HFTBACKTEST is True for future native wiring.
Today the research loop uses QueueAwareFillSimulator as a deterministic
queue/latency-aware approximation so verification does not require the optional dep.
"""

from dataclasses import dataclass
from typing import Any, Protocol

from src.core.models import Fill, MarketSnapshot, OrderIntent, TradeTick

try:
    import hftbacktest  # noqa: F401

    HAS_HFTBACKTEST = True
except Exception:  # pragma: no cover - optional dependency
    HAS_HFTBACKTEST = False


@dataclass
class LatencyModel:
    feed_latency_us: int = 50
    order_latency_us: int = 200


class FillEngine(Protocol):
    def execute(self, intent: OrderIntent, market: MarketSnapshot) -> Fill | None: ...

    def on_trade(self, trade: TradeTick) -> list[Fill]: ...


class QueueAwareFillSimulator:
    """
    Lightweight stand-in for hftbacktest fill realism:
    - marketable buy fills at ask (+ optional slip)
    - marketable sell fills at bid
    - resting limit only fills if a trade prints through the price
    - order latency shifts fill timestamp
    """

    def __init__(self, latency: LatencyModel | None = None, fee_bps: float = 2.0):
        self.latency = latency or LatencyModel()
        self.fee_bps = fee_bps
        self._n = 0
        self._resting: list[OrderIntent] = []

    def on_trade(self, trade: TradeTick) -> list[Fill]:
        fills: list[Fill] = []
        still: list[OrderIntent] = []
        for intent in self._resting:
            hit = False
            if intent.side == "BUY" and intent.limit_price is not None and trade.price <= intent.limit_price:
                hit = True
            if intent.side == "SELL" and intent.limit_price is not None and trade.price >= intent.limit_price:
                hit = True
            if hit:
                fills.append(self._make_fill(intent, trade.price, trade.timestamp_ns))
            else:
                still.append(intent)
        self._resting = still
        return fills

    def execute(self, intent: OrderIntent, market: MarketSnapshot) -> Fill | None:
        self._n += 1
        fill_ts = intent.timestamp_ns + self.latency.order_latency_us * 1000
        if intent.order_type == "marketable_limit" or intent.limit_price is None:
            if intent.side == "BUY":
                slip = market.ask * (intent.max_slippage_bps / 10_000.0)
                px = market.ask + slip * 0.25
                if intent.limit_price is not None and px > intent.limit_price:
                    return None
            else:
                slip = market.bid * (intent.max_slippage_bps / 10_000.0)
                px = market.bid - slip * 0.25
                if intent.limit_price is not None and px < intent.limit_price:
                    return None
            return self._make_fill(intent, px, fill_ts)

        self._resting.append(intent)
        return None

    def _make_fill(self, intent: OrderIntent, px: float, ts_ns: int) -> Fill:
        fee = abs(px * intent.quantity) * (self.fee_bps / 10_000.0)
        return Fill(
            fill_id=f"HB-{self._n}",
            order_id=f"HB-ORD-{self._n}",
            symbol=intent.symbol,
            side=intent.side,
            price=px,
            quantity=intent.quantity,
            fee=fee,
            timestamp_ns=ts_ns,
            mode="hftbacktest",
            simulated=True,
            seq=intent.seq,
        )


def build_fill_engine(fill_mode: str) -> Any:
    from src.execution.paper_fill import MidFillSimulator

    if fill_mode == "mid":
        engine: Any = MidFillSimulator()
        # MidFillSimulator has no on_trade; wrap lightly.
        return _MidWrapper(engine)
    return QueueAwareFillSimulator()


class _MidWrapper:
    def __init__(self, inner: Any):
        self.inner = inner

    def execute(self, intent: OrderIntent, market: MarketSnapshot) -> Fill | None:
        return self.inner.execute(intent, market)

    def on_trade(self, trade: TradeTick) -> list[Fill]:
        return []
