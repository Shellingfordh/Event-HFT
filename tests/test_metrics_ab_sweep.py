from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.core.config import load_strategy_config
from src.execution.hftbacktest_adapter import HAS_HFTBACKTEST, QueueAwareFillSimulator, build_fill_engine
from src.core.models import MarketSnapshot, OrderIntent, TradeTick
from src.research.ab import run_ab_matrix
from src.research.sweep import expand_grid, run_sweep, stability_gate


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


def test_ab_matrix_writes_summary(tmp_path: Path):
    summary = run_ab_matrix([SYNTH], tmp_path / "ab", modes=["A", "C", "E"])
    assert (tmp_path / "ab" / "ab_summary.json").exists()
    assert set(summary["runs"]) >= {"A", "C", "E"}
    for payload in summary["runs"].values():
        assert "pnl" in payload["metrics"]
        assert "late_ratio" in payload["metrics"]


def test_sweep_gate_rejects_train_only_edge():
    gate = stability_gate(
        {"pnl": 1.0, "late_ratio": 0.0, "n_fills": 2, "max_drawdown": 0.0, "avg_path_1s": 0.01, "fill_rate": 1.0, "n_entries": 2},
        {"pnl": -0.1, "late_ratio": 0.0, "n_fills": 2, "max_drawdown": 0.0, "avg_path_1s": -0.01, "fill_rate": 1.0, "n_entries": 2},
    )
    assert not gate.promote
    assert "train_positive_but_test_negative" in gate.reasons or "test_path_1s_too_weak" in gate.reasons


def test_sweep_gate_requires_test_fills():
    gate = stability_gate(
        {"pnl": 1.0, "late_ratio": 0.0, "n_fills": 2, "max_drawdown": 0.0, "avg_path_1s": 0.01, "fill_rate": 1.0},
        {"pnl": 0.0, "late_ratio": 0.0, "n_fills": 0, "max_drawdown": 0.0, "avg_path_1s": 0.0, "fill_rate": 0.0},
    )
    assert not gate.promote
    assert "insufficient_test_fills" in gate.reasons


def test_expand_grid_sets_complementary_weights():
    cands = expand_grid({"signal.entry_threshold": [0.6], "signal.event_weight": [0.4]})
    assert len(cands) == 1
    assert cands[0].overrides["signal.micro_weight"] == pytest.approx(0.6)


def test_sweep_runs(tmp_path: Path):
    grid = {
        "signal.entry_threshold": [0.55, 0.75],
        "signal.event_weight": [0.45],
        "decision.max_event_age_ms": [1500],
    }
    report = run_sweep([SYNTH], tmp_path / "sweep", grid=grid, base_cfg=load_strategy_config())
    assert (tmp_path / "sweep" / "sweep_report.json").exists()
    assert len(report["candidates"]) == 2


def test_queue_aware_fill_crosses_ask():
    eng = QueueAwareFillSimulator()
    market = MarketSnapshot("BTCUSDT", 100, 100.0, 100.1, 100.05, 5, 5)
    intent = OrderIntent("BTCUSDT", "BUY", 0.001, 100.2, timestamp_ns=100)
    fill = eng.execute(intent, market)
    assert fill is not None
    assert fill.price >= market.ask
    assert fill.mode == "hftbacktest"


def test_queue_aware_resting_fill_on_trade():
    eng = QueueAwareFillSimulator()
    market = MarketSnapshot("BTCUSDT", 100, 100.0, 100.1, 100.05, 5, 5)
    intent = OrderIntent(
        "BTCUSDT",
        "BUY",
        0.001,
        99.9,
        timestamp_ns=100,
        order_type="limit",
    )
    assert eng.execute(intent, market) is None
    fills = eng.on_trade(TradeTick("BTCUSDT", 200, 99.8, 1.0, "SELL"))
    assert len(fills) == 1


def test_build_fill_engine_modes():
    assert build_fill_engine("mid") is not None
    assert build_fill_engine("hftbacktest") is not None
    assert isinstance(HAS_HFTBACKTEST, bool)


def test_binance_fixture_convert(tmp_path: Path):
    from scripts.fetch_binance_sample import convert_fixture

    rows = convert_fixture(ROOT / "testdata" / "binance" / "fixture.json", "BTCUSDT")
    assert any(r["kind"] == "market" for r in rows)
    assert any(r["kind"] == "trade" for r in rows)
    out = tmp_path / "binance.jsonl"
    with out.open("w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    from src.replay.engine import ReplayEngine

    res = ReplayEngine(load_strategy_config(), tmp_path / "binance_run").run([out])
    assert res.stats.markets >= 1
    assert res.stats.trades >= 1
