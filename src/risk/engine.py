from __future__ import annotations

from dataclasses import dataclass

from src.core.config import RiskConfig
from src.core.models import Decision, EventSignal, MarketSnapshot, PositionState
from src.risk.gates import RiskLimits, RiskState, allow_new_trade


@dataclass
class RiskVerdict:
    allow: bool
    reason: str


class RiskEngine:
    def __init__(self, cfg: RiskConfig):
        self.cfg = cfg
        self.state = RiskState()
        self._last_order_ns: int | None = None

    def check(
        self,
        decision: Decision,
        market: MarketSnapshot,
        event: EventSignal | None,
        position: PositionState,
        proposed_qty: float,
    ) -> RiskVerdict:
        if decision.action in {"HOLD", "FLAT"}:
            return RiskVerdict(False, "no trade action")
        if decision.late:
            return RiskVerdict(False, "late decision")

        if market.spread_bps > self.cfg.max_spread_bps:
            return RiskVerdict(False, "spread too wide")

        if event is not None:
            age_ms = (decision.timestamp_ns - event.received_ts_ns) / 1e6
            if age_ms > self.cfg.max_event_age_ms:
                return RiskVerdict(False, "stale event")

        if self._last_order_ns is not None:
            cooldown = (decision.timestamp_ns - self._last_order_ns) / 1e6
            if cooldown < self.cfg.cooldown_ms:
                return RiskVerdict(False, "cooldown")

        signed = proposed_qty if decision.action == "ENTER_LONG" else -proposed_qty
        new_pos = position.quantity + signed
        if abs(new_pos) > self.cfg.max_position + 1e-12:
            return RiskVerdict(False, "max position")

        limits = RiskLimits(
            max_daily_loss=self.cfg.max_daily_loss,
            max_open_notional=self.cfg.max_open_notional,
            max_consecutive_losses=self.cfg.max_consecutive_losses,
        )
        notional = abs(proposed_qty * market.mid)
        if not allow_new_trade(self.state, limits, notional):
            return RiskVerdict(False, "risk limits")

        return RiskVerdict(True, "ok")

    def mark_order(self, ts_ns: int) -> None:
        self._last_order_ns = ts_ns
