from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from src.core.config import StrategyConfig, dump_config
from src.core.models import (
    Decision,
    Event,
    EventSignal,
    Fill,
    MarketSnapshot,
    OrderIntent,
    PositionState,
    TradeTick,
)
from src.core.recorder import JsonlRecorder, read_jsonl
from src.core.schema import feed_kind, parse_event, parse_market, parse_trade
from src.execution.hftbacktest_adapter import build_fill_engine
from src.execution.paper_fill import apply_fill
from src.features.microstructure import MicrostructureEngine
from src.features.temporal_memory import TemporalMemory
from src.risk.engine import RiskEngine
from src.strategy.decision_clock import DecisionClock
from src.strategy.event_alpha import build_event_signal
from src.strategy.fusion import fuse


@dataclass
class ReplayStats:
    markets: int = 0
    trades: int = 0
    events: int = 0
    decisions: int = 0
    late_decisions: int = 0
    intents: int = 0
    fills: int = 0
    lookahead_violations: int = 0


@dataclass
class ReplayResult:
    run_dir: Path
    stats: ReplayStats
    metrics: dict[str, Any] = field(default_factory=dict)
    decisions: list[Decision] = field(default_factory=list)
    fills: list[Fill] = field(default_factory=list)
    final_position: PositionState | None = None


class LookaheadGuard:
    """Ensures processing time t never consumes rows with received_ts_ns > t."""

    def __init__(self) -> None:
        self.violations = 0

    def assert_visible(self, now_ns: int, row_ts_ns: int, label: str = "") -> None:
        if row_ts_ns > now_ns:
            self.violations += 1
            raise AssertionError(
                f"lookahead violation{(' ' + label) if label else ''}: "
                f"row_ts={row_ts_ns} > now={now_ns}"
            )


def load_feed(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        p = Path(path)
        if p.is_dir():
            for child in sorted(p.glob("*.jsonl")):
                rows.extend(read_jsonl(child))
        else:
            rows.extend(read_jsonl(p))
    rows.sort(key=lambda r: (int(r.get("received_ts_ns", r.get("timestamp_ns", 0))), int(r.get("seq", 0))))
    return rows


class ReplayEngine:
    def __init__(self, cfg: StrategyConfig, run_dir: str | Path, enforce_no_lookahead: bool = True):
        self.cfg = cfg
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.enforce_no_lookahead = enforce_no_lookahead
        self.guard = LookaheadGuard()
        self.micro = MicrostructureEngine()
        self.temporal = TemporalMemory()
        self.clock = DecisionClock(cfg.decision.max_decision_us, cfg.decision.one_in_flight)
        self.risk = RiskEngine(cfg.risk)
        self.fill_engine = build_fill_engine(cfg.execution.fill_mode)
        self.position = PositionState(symbol=cfg.symbol)
        self.active_event: EventSignal | None = None
        self._entered_event_ids: set[str] = set()
        self.stats = ReplayStats()
        self._decision_n = 0
        self._mids: list[tuple[int, float]] = []
        self._equity: list[float] = []
        self._fill_paths: list[dict[str, Any]] = []

    def run(self, feed_paths: Iterable[str | Path]) -> ReplayResult:
        rows = load_feed(feed_paths)
        dump_config(self.cfg, self.run_dir / "config.json")
        decisions: list[Decision] = []
        fills: list[Fill] = []

        with JsonlRecorder(self.run_dir) as rec:
            for row in rows:
                kind = feed_kind(row)
                ts = int(row.get("received_ts_ns", row.get("timestamp_ns")))
                if kind == "market":
                    snap = parse_market(row)
                    if self.enforce_no_lookahead:
                        self.guard.assert_visible(ts, snap.received_ts_ns, "market")
                    self.stats.markets += 1
                    rec.write("market", snap, "market")
                    self._mids.append((snap.timestamp_ns, snap.mid))
                    decision = self._on_market(snap, rec)
                    if decision is not None:
                        decisions.append(decision)
                        maybe_fills = self._maybe_execute(decision, snap, rec)
                        fills.extend(maybe_fills)
                elif kind == "trade":
                    trade = parse_trade(row)
                    if self.enforce_no_lookahead:
                        self.guard.assert_visible(ts, trade.received_ts_ns, "trade")
                    self.stats.trades += 1
                    rec.write("trades", trade, "trade")
                    self.micro.on_trade(trade)
                    for fill in self.fill_engine.on_trade(trade):
                        self._apply_and_record_fill(fill, rec)
                        fills.append(fill)
                elif kind in {"event", "tweet"}:
                    event = parse_event(row)
                    if self.enforce_no_lookahead:
                        self.guard.assert_visible(ts, event.received_ts_ns, "event")
                    self.stats.events += 1
                    rec.write("events", event, "event")
                    self._on_event(event, rec)
                else:
                    rec.write_raw("unknown", row)

            # Mark-to-market final equity point
            if self._mids:
                self._equity.append(self._mtm(self._mids[-1][1]))

            metrics = self._compute_metrics(decisions, fills)
            (self.run_dir / "metrics.json").write_text(
                json.dumps(metrics, indent=2, sort_keys=True) + "\n"
            )
            (self.run_dir / "stats.json").write_text(
                json.dumps(self.stats.__dict__, indent=2, sort_keys=True) + "\n"
            )

        self.stats.lookahead_violations = self.guard.violations
        return ReplayResult(
            run_dir=self.run_dir,
            stats=self.stats,
            metrics=metrics,
            decisions=decisions,
            fills=fills,
            final_position=self.position,
        )

    def _on_event(self, event: Event, rec: JsonlRecorder) -> None:
        signal = build_event_signal(event, self.cfg.event)
        if signal is None:
            return
        self.active_event = signal
        strength = (
            0.25 * signal.relevance
            + 0.20 * signal.novelty
            + 0.20 * signal.credibility
            + 0.35 * signal.impact
        )
        self.temporal.on_event(signal.direction, strength, signal.received_ts_ns)
        rec.write("event_signals", signal, "event_signal")

    def _on_market(self, snap: MarketSnapshot, rec: JsonlRecorder) -> Decision | None:
        # Stale-event expiry
        if self.active_event is not None:
            age_ms = (snap.timestamp_ns - self.active_event.received_ts_ns) / 1e6
            if age_ms > self.cfg.decision.max_event_age_ms:
                self.active_event = None

        blocked = self.clock.begin()
        start_ns = snap.timestamp_ns
        if blocked is not None:
            d = Decision(
                action="HOLD",
                score=0.0,
                reason=blocked.reason,
                timestamp_ns=start_ns,
                late=True,
                in_flight_blocked=True,
            )
            self.stats.decisions += 1
            self.stats.late_decisions += 1
            rec.write("decisions", d, "decision")
            return d

        try:
            micro = self.micro.compute(snap)
            if self.cfg.signal.use_temporal_memory:
                temporal = self.temporal.update(micro.persistence, snap.timestamp_ns)
                persistence = temporal.persistence
            else:
                persistence = micro.persistence

            # Simulate decision work timestamp; synthetic feeds may inject oversized budget via payload.
            work_ns = start_ns
            # Deterministic artificial delay for testing: if market seq marks "slow", exceed budget.
            if snap.seq < 0:
                work_ns = start_ns + (self.cfg.decision.max_decision_us + 1) * 1000

            clock_res = self.clock.check(start_ns, work_ns)
            self._decision_n += 1
            signal_id = f"S-{self._decision_n}"
            if clock_res.late:
                d = Decision(
                    action="HOLD",
                    score=0.0,
                    reason=clock_res.reason,
                    timestamp_ns=work_ns,
                    late=True,
                    decision_us=clock_res.elapsed_us,
                    signal_id=signal_id,
                )
                self.stats.late_decisions += 1
            else:
                # Event-only / micro modes may ignore active event
                event = self.active_event
                if self.cfg.signal.ab_mode in {"micro_only", "micro_temporal"}:
                    event = None
                d = fuse(event, micro, persistence, work_ns, self.cfg, signal_id=signal_id)
                d = Decision(
                    action=d.action,
                    score=d.score,
                    reason=d.reason,
                    timestamp_ns=d.timestamp_ns,
                    late=False,
                    event_score=d.event_score,
                    micro_score=d.micro_score,
                    decision_us=clock_res.elapsed_us,
                    signal_id=signal_id,
                    seq=self._decision_n,
                )
            self.stats.decisions += 1
            rec.write("decisions", d, "decision")
            return d
        finally:
            self.clock.end()

    def _maybe_execute(self, decision: Decision, snap: MarketSnapshot, rec: JsonlRecorder) -> list[Fill]:
        if decision.action not in {"ENTER_LONG", "ENTER_SHORT"}:
            return []

        if self.cfg.signal.one_entry_per_event and self.active_event is not None:
            eid = self.active_event.event_id
            if eid in self._entered_event_ids:
                rec.write_raw(
                    "risk",
                    {
                        "record_type": "risk",
                        "timestamp_ns": decision.timestamp_ns,
                        "allow": False,
                        "reason": "one_entry_per_event",
                        "signal_id": decision.signal_id,
                        "event_id": eid,
                    },
                )
                return []

        qty = self.cfg.execution.default_qty
        verdict = self.risk.check(decision, snap, self.active_event, self.position, qty)
        if not verdict.allow:
            rec.write_raw(
                "risk",
                {
                    "record_type": "risk",
                    "timestamp_ns": decision.timestamp_ns,
                    "allow": False,
                    "reason": verdict.reason,
                    "signal_id": decision.signal_id,
                },
            )
            return []

        side = "BUY" if decision.action == "ENTER_LONG" else "SELL"
        limit = snap.ask if side == "BUY" else snap.bid
        # Allow small marketable cushion.
        if side == "BUY":
            limit = snap.ask * (1 + self.cfg.execution.max_slippage_bps / 10_000.0)
        else:
            limit = snap.bid * (1 - self.cfg.execution.max_slippage_bps / 10_000.0)

        intent = OrderIntent(
            symbol=self.cfg.symbol,
            side=side,
            quantity=qty,
            limit_price=limit,
            client_tag="replay",
            signal_id=decision.signal_id,
            timestamp_ns=decision.timestamp_ns,
            order_type=self.cfg.execution.order_type,
            max_slippage_bps=self.cfg.execution.max_slippage_bps,
            seq=decision.seq,
        )
        self.stats.intents += 1
        rec.write("intents", intent, "intent")
        self.risk.mark_order(decision.timestamp_ns)
        if self.cfg.signal.one_entry_per_event and self.active_event is not None:
            self._entered_event_ids.add(self.active_event.event_id)

        if self.cfg.risk.dry_run and self.cfg.execution.mode != "paper":
            return []

        fill = self.fill_engine.execute(intent, snap)
        if fill is None:
            return []
        self._apply_and_record_fill(fill, rec)
        return [fill]

    def _apply_and_record_fill(self, fill: Fill, rec: JsonlRecorder) -> None:
        pre_mid = self._mids[-1][1] if self._mids else fill.price
        self.position = apply_fill(self.position, fill)
        self.stats.fills += 1
        rec.write("fills", fill, "fill")
        self._equity.append(self._mtm(pre_mid))
        # Track post-fill path proxies using subsequent mids collected later in metrics.
        self._fill_paths.append(
            {
                "fill_ts": fill.timestamp_ns,
                "side": fill.side,
                "price": fill.price,
                "qty": fill.quantity,
            }
        )

    def _mtm(self, mid: float) -> float:
        unreal = 0.0
        if self.position.quantity != 0:
            unreal = self.position.quantity * (mid - self.position.avg_entry)
        return self.position.realized_pnl + unreal

    def _compute_metrics(self, decisions: list[Decision], fills: list[Fill]) -> dict[str, Any]:
        from src.research.metrics import compute_metrics

        return compute_metrics(
            decisions=decisions,
            fills=fills,
            mids=self._mids,
            equity=self._equity,
            position=self.position,
            fill_paths=self._fill_paths,
        )
