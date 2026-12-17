from __future__ import annotations

from src.core.models import MarketSnapshot, MicroSignal, TradeTick
from src.features.orderbook import microprice, top_of_book_imbalance


class MicrostructureEngine:
    """Engineering-baseline microstructure features (not a validated alpha)."""

    def __init__(self) -> None:
        self._prev: MarketSnapshot | None = None
        self._trades: list[TradeTick] = []
        self._mids: list[tuple[int, float]] = []

    def on_trade(self, trade: TradeTick) -> None:
        self._trades.append(trade)
        if len(self._trades) > 512:
            self._trades = self._trades[-512:]

    def compute(self, snap: MarketSnapshot) -> MicroSignal:
        imb = top_of_book_imbalance(snap)
        ofi = 0.0
        if self._prev is not None:
            bid_delta = snap.bid_size - self._prev.bid_size
            ask_delta = snap.ask_size - self._prev.ask_size
            ofi = bid_delta - ask_delta
            # Normalize lightly by total size to keep score bounded-ish.
            denom = max(snap.bid_size + snap.ask_size, 1.0)
            ofi = ofi / denom

        buy_sz = sum(t.size for t in self._trades[-32:] if t.side == "BUY")
        sell_sz = sum(t.size for t in self._trades[-32:] if t.side == "SELL")
        tot = buy_sz + sell_sz
        pressure = ((buy_sz - sell_sz) / tot) if tot > 0 else 0.0

        self._mids.append((snap.timestamp_ns, snap.mid))
        if len(self._mids) > 256:
            self._mids = self._mids[-256:]
        velocity = 0.0
        if len(self._mids) >= 2:
            t0, m0 = self._mids[0]
            t1, m1 = self._mids[-1]
            dt_s = max((t1 - t0) / 1e9, 1e-9)
            velocity = ((m1 - m0) / m0) / dt_s if m0 else 0.0

        # Simple persistence proxy: sign agreement of imb and recent pressure.
        persistence = 0.5
        if imb * pressure > 0:
            persistence = min(1.0, 0.55 + abs(imb) * 0.5 + abs(pressure) * 0.3)
        elif imb * pressure < 0:
            persistence = max(0.0, 0.45 - abs(imb) * 0.3)

        depth = snap.bid_size + snap.ask_size
        liquidity = min(1.0, depth / 20.0)

        signal = MicroSignal(
            imbalance=imb,
            ofi=ofi,
            pressure=pressure,
            persistence=persistence,
            liquidity=liquidity,
            microprice=microprice(snap),
            spread_bps=snap.spread_bps,
            velocity=velocity,
            timestamp_ns=snap.timestamp_ns,
        )
        self._prev = snap
        return signal
