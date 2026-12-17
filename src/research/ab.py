from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.core.config import StrategyConfig, ab_mode_overrides, apply_overrides, load_strategy_config
from src.replay.engine import ReplayEngine

AB_LABELS = {
    "A": "micro_only",
    "B": "micro_temporal",
    "C": "event_only",
    "D": "event_micro",
    "E": "full",
}


def run_ab_matrix(
    feed_paths: list[str | Path],
    out_dir: str | Path,
    base_cfg: StrategyConfig | None = None,
    modes: list[str] | None = None,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base_cfg = base_cfg or load_strategy_config()
    modes = modes or list(AB_LABELS.keys())

    summary: dict[str, Any] = {"runs": {}, "ranking": [], "diagnostics": {}}
    for mode in modes:
        key = mode.upper() if len(mode) == 1 else mode
        label = AB_LABELS.get(key, mode)
        overrides = ab_mode_overrides(key if key in AB_LABELS else label)
        cfg = apply_overrides(base_cfg, overrides)
        run_dir = out_dir / f"ab_{key}_{label}"
        result = ReplayEngine(cfg, run_dir).run(feed_paths)
        summary["runs"][key] = {
            "label": label,
            "run_dir": str(run_dir),
            "metrics": result.metrics,
            "stats": result.stats.__dict__,
        }

    ranking = sorted(
        (
            {
                "mode": k,
                "label": v["label"],
                "composite_score": v["metrics"].get("composite_score", 0.0),
                "pnl": v["metrics"].get("pnl", 0.0),
                "avg_path_1s": v["metrics"].get("avg_path_1s", 0.0),
                "fill_rate": v["metrics"].get("fill_rate", 0.0),
                "n_fills": v["metrics"].get("n_fills", 0),
                "n_entries": v["metrics"].get("n_entries", 0),
            }
            for k, v in summary["runs"].items()
        ),
        key=lambda x: x["composite_score"],
        reverse=True,
    )
    summary["ranking"] = ranking

    # Confirmation lift: full/event_micro should beat event_only on false-event feeds
    def _score(mode: str) -> float:
        if mode not in summary["runs"]:
            return 0.0
        return float(summary["runs"][mode]["metrics"].get("composite_score", 0.0))

    summary["diagnostics"] = {
        "confirmation_lift_E_minus_C": _score("E") - _score("C"),
        "confirmation_lift_D_minus_C": _score("D") - _score("C"),
        "temporal_lift_B_minus_A": _score("B") - _score("A"),
        "winner": ranking[0]["mode"] if ranking else None,
        "note": (
            "On feeds with false events, E/D should beat C (confirmation value). "
            "If C wins on composite_score, the feed or thresholds are wrong for this methodology."
        ),
    }

    (out_dir / "ab_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary
