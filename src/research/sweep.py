from __future__ import annotations

import itertools
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from src.core.config import StrategyConfig, apply_overrides, load_strategy_config
from src.replay.engine import ReplayEngine, load_feed
from src.research.metrics import composite_score


@dataclass(frozen=True)
class SweepCandidate:
    name: str
    overrides: dict[str, Any]


@dataclass
class GateResult:
    promote: bool
    reasons: list[str]
    train_metrics: dict[str, Any]
    test_metrics: dict[str, Any]


DEFAULT_GRID: dict[str, list[Any]] = {
    "signal.entry_threshold": [0.60, 0.70, 0.80],
    "signal.event_weight": [0.35, 0.45, 0.55],
    "decision.max_event_age_ms": [800, 1500, 2500],
}


def expand_grid(grid: dict[str, list[Any]] | None = None) -> list[SweepCandidate]:
    grid = grid or DEFAULT_GRID
    keys = list(grid.keys())
    values = [grid[k] for k in keys]
    out: list[SweepCandidate] = []
    for i, combo in enumerate(itertools.product(*values)):
        overrides = dict(zip(keys, combo))
        if "signal.event_weight" in overrides:
            overrides["signal.micro_weight"] = round(1.0 - float(overrides["signal.event_weight"]), 4)
        name = "cand_" + "_".join(f"{k.split('.')[-1]}={v}" for k, v in overrides.items())
        out.append(SweepCandidate(name=f"{i:03d}_{name}", overrides=overrides))
    return out


def split_feed_time(
    rows: list[dict[str, Any]], train_frac: float = 0.6
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not rows:
        return [], []
    times = [int(r.get("received_ts_ns", r.get("timestamp_ns", 0))) for r in rows]
    t0, t1 = min(times), max(times)
    cut = t0 + int((t1 - t0) * train_frac)
    train = [r for r in rows if int(r.get("received_ts_ns", r.get("timestamp_ns", 0))) <= cut]
    test = [r for r in rows if int(r.get("received_ts_ns", r.get("timestamp_ns", 0))) > cut]
    return train, test


def split_feed_event_balanced(
    rows: list[dict[str, Any]], train_frac: float = 0.5
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Split so both windows contain event rows when possible.
    Uses event timestamps as anchors; falls back to time split.
    """
    events = [
        r
        for r in rows
        if (r.get("kind") in {"event", "tweet"} or r.get("record_type") in {"event", "tweet"})
    ]
    if len(events) < 2:
        return split_feed_time(rows, train_frac=train_frac)

    events_sorted = sorted(events, key=lambda r: int(r.get("received_ts_ns", r.get("timestamp_ns", 0))))
    cut_idx = max(1, min(len(events_sorted) - 1, int(len(events_sorted) * train_frac)))
    cut_ts = int(events_sorted[cut_idx - 1].get("received_ts_ns", events_sorted[cut_idx - 1].get("timestamp_ns", 0)))
    # Include a small buffer after the cut event so post-event books stay with train
    # Actually: train = up to midpoint between cut event and next event
    next_ts = int(events_sorted[cut_idx].get("received_ts_ns", events_sorted[cut_idx].get("timestamp_ns", 0)))
    cut = (cut_ts + next_ts) // 2
    train = [r for r in rows if int(r.get("received_ts_ns", r.get("timestamp_ns", 0))) <= cut]
    test = [r for r in rows if int(r.get("received_ts_ns", r.get("timestamp_ns", 0))) > cut]
    return train, test


def write_temp_feed(rows: list[dict[str, Any]], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n")
    return path


def stability_gate(
    train: dict[str, Any],
    test: dict[str, Any],
    *,
    min_test_fills: int = 1,
    max_late_ratio: float = 0.25,
    min_test_path_1s: float = 0.0,
) -> GateResult:
    """
    Promote only when holdout shows real activity and non-negative path quality.
    Never promote on train-only PnL.
    """
    reasons: list[str] = []
    train_fills = int(train.get("n_fills", 0))
    test_fills = int(test.get("n_fills", 0))

    if train_fills < 1:
        reasons.append("insufficient_train_fills")
    if test_fills < min_test_fills:
        reasons.append("insufficient_test_fills")

    if float(test.get("late_ratio", 0)) > max_late_ratio:
        reasons.append("test_late_ratio_too_high")

    # Classic leak/overfit pattern
    if float(train.get("pnl", 0)) > 0 and float(test.get("pnl", 0)) < 0 and test_fills > 0:
        reasons.append("train_positive_but_test_negative")

    if test_fills > 0 and float(test.get("avg_path_1s", 0)) < min_test_path_1s:
        reasons.append("test_path_1s_too_weak")

    train_dd = abs(float(train.get("max_drawdown", 0.0)))
    test_dd = abs(float(test.get("max_drawdown", 0.0)))
    if train_dd > 0 and test_dd > 3.0 * train_dd and test_dd > 0:
        reasons.append("test_drawdown_unstable")

    # Prefer configs that keep fill_rate sane (not endless entries)
    if float(test.get("fill_rate", 1.0)) < 0.15 and test_fills > 0 and int(test.get("n_entries", 0)) > 5:
        reasons.append("test_fill_rate_too_low")

    return GateResult(promote=not reasons, reasons=reasons, train_metrics=train, test_metrics=test)


def run_sweep(
    feed_paths: Iterable[str | Path],
    out_dir: str | Path,
    grid: dict[str, list[Any]] | None = None,
    base_cfg: StrategyConfig | None = None,
    train_frac: float = 0.5,
    split_mode: str = "event_balanced",
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base_cfg = base_cfg or load_strategy_config()
    rows = load_feed(feed_paths)
    if split_mode == "event_balanced":
        train_rows, test_rows = split_feed_event_balanced(rows, train_frac=train_frac)
    else:
        train_rows, test_rows = split_feed_time(rows, train_frac=train_frac)
    train_path = write_temp_feed(train_rows, out_dir / "_split" / "train.jsonl")
    test_path = write_temp_feed(test_rows, out_dir / "_split" / "test.jsonl")

    report: dict[str, Any] = {
        "train_frac": train_frac,
        "split_mode": split_mode,
        "n_train_rows": len(train_rows),
        "n_test_rows": len(test_rows),
        "n_train_events": sum(1 for r in train_rows if r.get("kind") == "event"),
        "n_test_events": sum(1 for r in test_rows if r.get("kind") == "event"),
        "candidates": [],
        "promoted": [],
        "rejected": [],
        "ranking": [],
    }

    ranked: list[dict[str, Any]] = []
    for cand in expand_grid(grid):
        cfg = apply_overrides(base_cfg, cand.overrides)
        train_dir = out_dir / cand.name / "train"
        test_dir = out_dir / cand.name / "test"
        train_res = ReplayEngine(cfg, train_dir).run([train_path])
        test_res = ReplayEngine(cfg, test_dir).run([test_path])
        gate = stability_gate(train_res.metrics, test_res.metrics)
        score = composite_score(test_res.metrics)
        entry = {
            "name": cand.name,
            "overrides": cand.overrides,
            "promote": gate.promote,
            "reasons": gate.reasons,
            "train_metrics": gate.train_metrics,
            "test_metrics": gate.test_metrics,
            "test_composite_score": score,
        }
        report["candidates"].append(entry)
        ranked.append(entry)
        (out_dir / cand.name / "gate.json").write_text(
            json.dumps(entry, indent=2, sort_keys=True) + "\n"
        )
        if gate.promote:
            report["promoted"].append(cand.name)
        else:
            report["rejected"].append({"name": cand.name, "reasons": gate.reasons})

    ranked.sort(key=lambda e: e["test_composite_score"], reverse=True)
    report["ranking"] = [
        {
            "name": e["name"],
            "promote": e["promote"],
            "test_composite_score": e["test_composite_score"],
            "test_pnl": e["test_metrics"].get("pnl"),
            "test_fills": e["test_metrics"].get("n_fills"),
            "overrides": e["overrides"],
            "reasons": e["reasons"],
        }
        for e in ranked
    ]
    # Best promoted, else best ranked for shadow only (not auto-promoted)
    best_promoted = next((e for e in ranked if e["promote"]), None)
    report["best_promoted"] = best_promoted
    report["best_shadow"] = ranked[0] if ranked else None

    (out_dir / "sweep_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report
