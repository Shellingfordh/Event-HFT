from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TemporalState:
    persistence: float
    decay: float
    age_ms: float


class TemporalMemory:
    """Tracks how long a directional impulse persists after an event."""

    def __init__(self, half_life_ms: float = 800.0):
        self.half_life_ms = half_life_ms
        self._dir = 0.0
        self._strength = 0.0
        self._start_ns: int | None = None

    def on_event(self, direction: str, strength: float, ts_ns: int) -> None:
        self._dir = 1.0 if direction == "LONG" else -1.0 if direction == "SHORT" else 0.0
        self._strength = max(0.0, min(1.0, strength))
        self._start_ns = ts_ns

    def update(self, micro_persistence: float, ts_ns: int) -> TemporalState:
        if self._start_ns is None or self._dir == 0.0:
            return TemporalState(persistence=micro_persistence, decay=1.0, age_ms=0.0)
        age_ms = (ts_ns - self._start_ns) / 1e6
        decay = 0.5 ** (age_ms / max(self.half_life_ms, 1.0))
        blended = 0.5 * micro_persistence + 0.5 * self._strength * decay
        return TemporalState(persistence=min(1.0, blended), decay=decay, age_ms=age_ms)
