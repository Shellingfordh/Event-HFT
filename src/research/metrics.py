from __future__ import annotations

from typing import Any

from src.core.models import Decision, Fill, PositionState


def _max_drawdown(equity: list[float]) -> float:
    if not equity:
        return 0.0
    peak = equity[0]
    max_dd = 0.0
    for x in equity:
        peak = max(peak, x)
        max_dd = min(max_dd, x - peak)
    return float(max_dd)


def _path_moves(
    fill_paths: list[dict[str, Any]],
    mids: list[tuple[int, float]],
    horizon_ns: int,
) -> list[float]:
    if not mids:
        return []
    moves: list[float] = []
    for fp in fill_paths:
        ts = int(fp["fill_ts"])
        px = float(fp["price"])
        side = fp["side"]
        target = ts + horizon_ns
        future = None
        for t, mid in mids:
            if t >= target:
                future = mid
                break
        if future is None:
            continue
        raw = (future - px) / px if px else 0.0
        signed = raw if side == "BUY" else -raw
        moves.append(signed)
    return moves


def composite_score(metrics: dict[str, Any]) -> float:
    """
    Rank configs for quick iteration. Not a claim of real edge.

    Rewards: OOS-ish path quality, fill efficiency, controlled late ratio.
    Penalizes: entry spam without fills, slippage, drawdown.
    """
    path = float(metrics.get("avg_path_1s", 0.0))
    path5 = float(metrics.get("avg_path_5s", 0.0))
    fill_rate = float(metrics.get("fill_rate", 0.0))
    late = float(metrics.get("late_ratio", 0.0))
    slip = float(metrics.get("avg_slippage", 0.0))
    dd = abs(float(metrics.get("max_drawdown", 0.0)))
    pnl = float(metrics.get("pnl", 0.0))
    n_fills = int(metrics.get("n_fills", 0))

    if n_fills <= 0:
        return -1.0 + 0.1 * pnl  # almost no activity → bottom

    score = (
        3.0 * path
        + 1.5 * path5
        + 0.5 * fill_rate
        + 0.2 * pnl
        - 2.0 * late
        - 1.0 * abs(slip)
        - 0.5 * dd
    )
    return float(score)


def compute_metrics(
    *,
    decisions: list[Decision],
    fills: list[Fill],
    mids: list[tuple[int, float]],
    equity: list[float],
    position: PositionState,
    fill_paths: list[dict[str, Any]],
) -> dict[str, Any]:
    late = sum(1 for d in decisions if d.late)
    entries = [d for d in decisions if d.action in {"ENTER_LONG", "ENTER_SHORT"}]
    holds = [d for d in decisions if d.action == "HOLD"]

    path_1s = _path_moves(fill_paths, mids, int(1e9))
    path_5s = _path_moves(fill_paths, mids, int(5e9))
    mfe = max(path_1s) if path_1s else 0.0
    mae = min(path_1s) if path_1s else 0.0

    hold_ms: list[float] = []
    if len(fills) >= 2:
        for a, b in zip(fills, fills[1:]):
            hold_ms.append((b.timestamp_ns - a.timestamp_ns) / 1e6)

    slips: list[float] = []
    for f in fills:
        nearest = None
        best = None
        for t, mid in mids:
            dist = abs(t - f.timestamp_ns)
            if best is None or dist < best:
                best = dist
                nearest = mid
        if nearest and nearest > 0:
            if f.side == "BUY":
                slips.append((f.price - nearest) / nearest)
            else:
                slips.append((nearest - f.price) / nearest)

    pnl = position.realized_pnl
    if mids and position.quantity != 0:
        pnl += position.quantity * (mids[-1][1] - position.avg_entry)

    n_entries = len(entries)
    n_fills = len(fills)
    fill_rate = (n_fills / n_entries) if n_entries else 0.0

    metrics: dict[str, Any] = {
        "pnl": pnl,
        "realized_pnl": position.realized_pnl,
        "final_position": position.quantity,
        "n_decisions": len(decisions),
        "n_entries": n_entries,
        "n_holds": len(holds),
        "n_fills": n_fills,
        "fill_rate": fill_rate,
        "late_ratio": (late / len(decisions)) if decisions else 0.0,
        "max_drawdown": _max_drawdown(equity),
        "mfe_1s": mfe,
        "mae_1s": mae,
        "avg_path_1s": (sum(path_1s) / len(path_1s)) if path_1s else 0.0,
        "avg_path_5s": (sum(path_5s) / len(path_5s)) if path_5s else 0.0,
        "avg_hold_ms": (sum(hold_ms) / len(hold_ms)) if hold_ms else 0.0,
        "avg_slippage": (sum(slips) / len(slips)) if slips else 0.0,
        "win_rate_path_1s": (
            sum(1 for x in path_1s if x > 0) / len(path_1s) if path_1s else 0.0
        ),
    }
    metrics["composite_score"] = composite_score(metrics)
    return metrics
