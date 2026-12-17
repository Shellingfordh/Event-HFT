from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ClockResult:
    late: bool
    reason: str
    elapsed_us: int


class DecisionClock:
    """Bounded decision window + one-in-flight guard (jev-trader pattern)."""

    def __init__(self, budget_us: int, one_in_flight: bool = True):
        self.budget_us = budget_us
        self.one_in_flight = one_in_flight
        self._in_flight = False

    @property
    def in_flight(self) -> bool:
        return self._in_flight

    def begin(self) -> ClockResult | None:
        if self.one_in_flight and self._in_flight:
            return ClockResult(late=True, reason="decision already in flight", elapsed_us=0)
        self._in_flight = True
        return None

    def check(self, start_ns: int, now_ns: int) -> ClockResult:
        elapsed_us = max(0, int((now_ns - start_ns) / 1000))
        if elapsed_us > self.budget_us:
            return ClockResult(late=True, reason="decision deadline exceeded", elapsed_us=elapsed_us)
        return ClockResult(late=False, reason="ok", elapsed_us=elapsed_us)

    def end(self) -> None:
        self._in_flight = False
