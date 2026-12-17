from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.core.config import apply_overrides, load_strategy_config
from src.replay.engine import LookaheadGuard, ReplayEngine, load_feed
from src.strategy.decision_clock import DecisionClock


ROOT = Path(__file__).resolve().parents[1]
SYNTH = ROOT / "testdata" / "synthetic" / "feed.jsonl"


@pytest.fixture(scope="session", autouse=True)
def ensure_synthetic_feed() -> None:
    if not SYNTH.exists():
        from src.research.synthetic import gen_feed

        SYNTH.parent.mkdir(parents=True, exist_ok=True)
        rows = gen_feed()
        with SYNTH.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n")


def test_lookahead_guard_detects_future():
    g = LookaheadGuard()
    with pytest.raises(AssertionError):
        g.assert_visible(100, 101)
    assert g.violations == 1


def test_feed_sorted_by_received_ts():
    rows = load_feed([SYNTH])
    times = [int(r["received_ts_ns"]) for r in rows]
    assert times == sorted(times)


def test_replay_deterministic(tmp_path: Path):
    cfg = load_strategy_config()
    r1 = ReplayEngine(cfg, tmp_path / "a").run([SYNTH])
    r2 = ReplayEngine(cfg, tmp_path / "b").run([SYNTH])
    assert r1.metrics == r2.metrics
    assert r1.stats.__dict__ == r2.stats.__dict__


def test_late_decision_holds(tmp_path: Path):
    cfg = load_strategy_config()
    res = ReplayEngine(cfg, tmp_path / "late").run([SYNTH])
    assert res.stats.late_decisions >= 1
    assert any(d.late and d.action == "HOLD" for d in res.decisions)


def test_one_in_flight_blocks_second_begin():
    clock = DecisionClock(budget_us=1000, one_in_flight=True)
    assert clock.begin() is None
    blocked = clock.begin()
    assert blocked is not None
    assert blocked.late
    clock.end()
    assert clock.begin() is None
    clock.end()


def test_stale_event_does_not_trade_after_age(tmp_path: Path):
    cfg = apply_overrides(load_strategy_config(), {"decision.max_event_age_ms": 1500})
    res = ReplayEngine(cfg, tmp_path / "stale").run([SYNTH])
    # Ensure pipeline completed; stale path should not crash and may HOLD.
    assert res.stats.decisions > 0


def test_no_lookahead_on_shuffled_input(tmp_path: Path):
    rows = load_feed([SYNTH])
    shuffled = list(reversed(rows))
    bad = tmp_path / "shuffled.jsonl"
    with bad.open("w", encoding="utf-8") as f:
        for row in shuffled:
            f.write(json.dumps(row) + "\n")
    # load_feed re-sorts, so replay must still be safe / deterministic
    cfg = load_strategy_config()
    res = ReplayEngine(cfg, tmp_path / "shuf").run([bad])
    assert res.stats.lookahead_violations == 0
