from __future__ import annotations

from src.core.config import StrategyConfig, load_strategy_config
from src.core.models import Event, MarketSnapshot, Signal
from src.features.microstructure import MicrostructureEngine
from src.features.temporal_memory import TemporalMemory
from src.signals.alpha_interface import AlphaEngine
from src.strategy.event_alpha import build_event_signal
from src.strategy.fusion import fuse


class BaselineAlpha(AlphaEngine):
    """Public engineering baseline used for replay / method validation."""

    def __init__(self, cfg: StrategyConfig | None = None):
        self.cfg = cfg or load_strategy_config()
        self.micro = MicrostructureEngine()
        self.temporal = TemporalMemory()

    def evaluate(self, event: Event, market: MarketSnapshot) -> Signal:
        es = build_event_signal(event, self.cfg.event)
        ms = self.micro.compute(market)
        if es is not None:
            strength = (
                0.25 * es.relevance
                + 0.20 * es.novelty
                + 0.20 * es.credibility
                + 0.35 * es.impact
            )
            self.temporal.on_event(es.direction, strength, es.received_ts_ns)
        persistence = ms.persistence
        if self.cfg.signal.use_temporal_memory:
            persistence = self.temporal.update(ms.persistence, market.timestamp_ns).persistence
        d = fuse(es, ms, persistence, market.timestamp_ns, self.cfg)
        action = "FLAT"
        if d.action == "ENTER_LONG":
            action = "LONG"
        elif d.action == "ENTER_SHORT":
            action = "SHORT"
        return Signal(
            action=action,
            score=d.score,
            reason_code=d.reason,
            timestamp_ns=d.timestamp_ns,
            ttl_ms=self.cfg.decision.max_event_age_ms,
            event_score=d.event_score,
            micro_score=d.micro_score,
            late=d.late,
        )
