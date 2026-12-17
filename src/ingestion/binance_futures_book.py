from __future__ import annotations

"""
Binance USDT-M futures order book sync (snapshot + depth diff).

Follows the exchange sync rules:
  - REST snapshot provides lastUpdateId
  - Drop diffs with u < lastUpdateId
  - First applied diff must satisfy U <= lastUpdateId+1 <= u
  - Later diffs require pu == previous u; else GAP → resync
"""

from dataclasses import dataclass, field
from typing import Any, Literal


GapReason = Literal["none", "id_gap", "snapshot_stale", "bootstrap"]


@dataclass
class BookLevel:
    price: float
    size: float


@dataclass
class BookState:
    symbol: str
    bids: dict[float, float] = field(default_factory=dict)
    asks: dict[float, float] = field(default_factory=dict)
    last_u: int | None = None
    synced: bool = False
    gap_count: int = 0
    apply_count: int = 0
    last_gap_reason: GapReason = "none"

    def apply_snapshot(self, snapshot: dict[str, Any]) -> None:
        self.bids.clear()
        self.asks.clear()
        for px, qty in snapshot.get("bids", []):
            q = float(qty)
            p = float(px)
            if q > 0:
                self.bids[p] = q
        for px, qty in snapshot.get("asks", []):
            q = float(qty)
            p = float(px)
            if q > 0:
                self.asks[p] = q
        self.last_u = int(snapshot["lastUpdateId"])
        self.synced = False  # wait for first valid diff
        self.last_gap_reason = "bootstrap"

    def _set_side(self, side: dict[float, float], px: float, qty: float) -> None:
        if qty <= 0:
            side.pop(px, None)
        else:
            side[px] = qty

    def try_apply_diff(self, diff: dict[str, Any]) -> tuple[bool, GapReason]:
        """
        Apply one depthUpdate. Returns (applied, reason).
        reason != none means caller should resync when applied is False and reason is id_gap.
        """
        U = int(diff["U"])
        u = int(diff["u"])
        pu = diff.get("pu")
        pu_i = int(pu) if pu is not None else None

        if self.last_u is None:
            return False, "bootstrap"

        # Not yet past snapshot
        if u < self.last_u:
            return False, "snapshot_stale"

        if not self.synced:
            # First event bridging the snapshot
            if U <= self.last_u + 1 <= u:
                self._apply_levels(diff)
                self.last_u = u
                self.synced = True
                self.apply_count += 1
                self.last_gap_reason = "none"
                return True, "none"
            if u < self.last_u + 1:
                return False, "snapshot_stale"
            # Diff jumped ahead of snapshot → gap
            self.gap_count += 1
            self.last_gap_reason = "id_gap"
            self.synced = False
            return False, "id_gap"

        # Steady state: pu must chain
        if pu_i is not None and pu_i != self.last_u:
            self.gap_count += 1
            self.last_gap_reason = "id_gap"
            self.synced = False
            return False, "id_gap"

        self._apply_levels(diff)
        self.last_u = u
        self.apply_count += 1
        self.last_gap_reason = "none"
        return True, "none"

    def _apply_levels(self, diff: dict[str, Any]) -> None:
        for px, qty in diff.get("b", diff.get("bids", [])):
            self._set_side(self.bids, float(px), float(qty))
        for px, qty in diff.get("a", diff.get("asks", [])):
            self._set_side(self.asks, float(px), float(qty))

    def top(self, levels: int = 10) -> tuple[list[BookLevel], list[BookLevel]]:
        bids = [BookLevel(p, self.bids[p]) for p in sorted(self.bids.keys(), reverse=True)[:levels]]
        asks = [BookLevel(p, self.asks[p]) for p in sorted(self.asks.keys())[:levels]]
        return bids, asks

    def to_market_row(
        self,
        *,
        received_ts_ns: int,
        exchange_ts_ns: int | None,
        seq: int,
        source: str = "binance_futures",
        levels: int = 10,
    ) -> dict[str, Any] | None:
        bids, asks = self.top(levels)
        if not bids or not asks:
            return None
        bid, ask = bids[0], asks[0]
        return {
            "record_type": "market",
            "kind": "market",
            "symbol": self.symbol,
            "received_ts_ns": received_ts_ns,
            "timestamp_ns": received_ts_ns,
            "exchange_ts_ns": exchange_ts_ns,
            "seq": seq,
            "bid": bid.price,
            "ask": ask.price,
            "last": (bid.price + ask.price) / 2.0,
            "bid_size": bid.size,
            "ask_size": ask.size,
            "bids": [[b.price, b.size] for b in bids],
            "asks": [[a.price, a.size] for a in asks],
            "source": source,
            "book_synced": self.synced,
            "book_last_u": self.last_u,
            "book_gap_count": self.gap_count,
        }
