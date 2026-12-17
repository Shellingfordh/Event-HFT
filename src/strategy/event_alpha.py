from __future__ import annotations

from src.core.config import EventConfig
from src.core.models import Event, EventSignal
from src.features.event_features import extract_event_features


def event_score(signal: EventSignal) -> float:
    return max(
        0.0,
        min(
            1.0,
            0.25 * signal.relevance
            + 0.20 * signal.novelty
            + 0.20 * signal.credibility
            + 0.35 * signal.impact,
        ),
    )


def build_event_signal(event: Event, cfg: EventConfig) -> EventSignal | None:
    payload = event.payload
    direction = str(payload.get("direction", "FLAT")).upper()
    if direction not in {"LONG", "SHORT", "FLAT"}:
        # Heuristic from cashtags / text if not provided.
        feats = extract_event_features(event)
        text = str(payload.get("text", "")).lower()
        if any(w in text for w in ("surge", "pump", "bull", "approve", "partnership")):
            direction = "LONG"
        elif any(w in text for w in ("hack", "ban", "dump", "bear", "exploit")):
            direction = "SHORT"
        else:
            direction = "LONG" if feats.cashtags else "FLAT"

    relevance = float(payload.get("relevance", 0.8 if direction != "FLAT" else 0.2))
    novelty = float(payload.get("novelty", 0.8))
    credibility = float(payload.get("credibility", 0.8))
    impact = float(payload.get("impact", 0.8 if direction != "FLAT" else 0.1))
    asset = str(payload.get("asset", "BTC"))

    if relevance < cfg.min_relevance or novelty < cfg.min_novelty or impact < cfg.min_impact:
        return None

    return EventSignal(
        event_id=event.event_id,
        asset=asset,
        direction=direction,  # type: ignore[arg-type]
        relevance=relevance,
        novelty=novelty,
        credibility=credibility,
        impact=impact,
        expected_duration_ms=int(payload.get("expected_duration_ms", 1500)),
        received_ts_ns=event.received_ts_ns,
        source=event.source,
        seq=event.seq,
    )
