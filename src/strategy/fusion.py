from __future__ import annotations

from src.core.config import StrategyConfig
from src.core.models import Decision, EventSignal, MicroSignal
from src.strategy.event_alpha import event_score


def fuse(
    event: EventSignal | None,
    micro: MicroSignal,
    persistence: float,
    now_ns: int,
    cfg: StrategyConfig,
    signal_id: str = "",
) -> Decision:
    mode = cfg.signal.ab_mode
    e_score = event_score(event) if event is not None else 0.0
    m_score = max(
        0.0,
        min(
            1.0,
            0.5
            + 0.5
            * (
                0.55 * micro.imbalance
                + 0.25 * micro.pressure
                + 0.20 * micro.ofi
            ),
        ),
    )

    ew = cfg.signal.event_weight
    mw = cfg.signal.micro_weight
    if mode == "event_only":
        ew, mw = 1.0, 0.0
    elif mode in {"micro_only", "micro_temporal"}:
        ew, mw = 0.0, 1.0

    score = ew * e_score + mw * m_score

    # Directional agreement / confirmation rules.
    event_dir = 0.0
    if event is not None:
        event_dir = 1.0 if event.direction == "LONG" else -1.0 if event.direction == "SHORT" else 0.0
    micro_dir = 1.0 if (micro.imbalance + micro.pressure + micro.ofi) >= 0 else -1.0

    if mode == "event_only":
        if event is None or event_dir == 0.0 or score < cfg.signal.entry_threshold:
            return Decision(
                action="HOLD",
                score=score,
                reason="event_only below threshold",
                timestamp_ns=now_ns,
                event_score=e_score,
                micro_score=m_score,
                signal_id=signal_id,
            )
        action = "ENTER_LONG" if event_dir > 0 else "ENTER_SHORT"
        return Decision(
            action=action,
            score=score,
            reason="event_only trigger",
            timestamp_ns=now_ns,
            event_score=e_score,
            micro_score=m_score,
            signal_id=signal_id,
        )

    if mode in {"micro_only", "micro_temporal"}:
        if micro.liquidity < 0.25 or persistence < cfg.signal.persistence_threshold:
            return Decision(
                action="HOLD",
                score=score,
                reason="micro liquidity/persistence weak",
                timestamp_ns=now_ns,
                event_score=e_score,
                micro_score=m_score,
                signal_id=signal_id,
            )
        if score < cfg.signal.entry_threshold:
            return Decision(
                action="HOLD",
                score=score,
                reason="micro below threshold",
                timestamp_ns=now_ns,
                event_score=e_score,
                micro_score=m_score,
                signal_id=signal_id,
            )
        action = "ENTER_LONG" if micro_dir > 0 else "ENTER_SHORT"
        return Decision(
            action=action,
            score=score,
            reason="microstructure trigger",
            timestamp_ns=now_ns,
            event_score=e_score,
            micro_score=m_score,
            signal_id=signal_id,
        )

    # event_micro / full
    if event is None or event_dir == 0.0:
        return Decision(
            action="HOLD",
            score=score,
            reason="no event hypothesis",
            timestamp_ns=now_ns,
            event_score=e_score,
            micro_score=m_score,
            signal_id=signal_id,
        )

    if cfg.event.confirmation_required and micro_dir != event_dir:
        return Decision(
            action="HOLD",
            score=score,
            reason="event/market not confirmed",
            timestamp_ns=now_ns,
            event_score=e_score,
            micro_score=m_score,
            signal_id=signal_id,
        )

    if micro.liquidity < 0.25:
        return Decision(
            action="HOLD",
            score=score,
            reason="liquidity too low",
            timestamp_ns=now_ns,
            event_score=e_score,
            micro_score=m_score,
            signal_id=signal_id,
        )

    if score >= cfg.signal.entry_threshold and persistence >= cfg.signal.persistence_threshold:
        action = "ENTER_LONG" if event_dir > 0 else "ENTER_SHORT"
        return Decision(
            action=action,
            score=score,
            reason="event confirmed by microstructure",
            timestamp_ns=now_ns,
            event_score=e_score,
            micro_score=m_score,
            signal_id=signal_id,
        )

    return Decision(
        action="HOLD",
        score=score,
        reason="below confirmation threshold",
        timestamp_ns=now_ns,
        event_score=e_score,
        micro_score=m_score,
        signal_id=signal_id,
    )
