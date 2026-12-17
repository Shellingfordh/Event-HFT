from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore


@dataclass(frozen=True)
class DecisionConfig:
    clock_us: int = 100_000
    max_decision_us: int = 70_000
    max_event_age_ms: int = 1500
    one_in_flight: bool = True


@dataclass(frozen=True)
class MarketConfig:
    levels: int = 10
    windows_us: tuple[int, ...] = (100, 500, 1000, 5000, 20000)


@dataclass(frozen=True)
class EventConfig:
    min_relevance: float = 0.55
    min_novelty: float = 0.45
    min_impact: float = 0.60
    confirmation_required: bool = True


@dataclass(frozen=True)
class SignalConfig:
    event_weight: float = 0.45
    micro_weight: float = 0.55
    entry_threshold: float = 0.65
    exit_threshold: float = 0.35
    persistence_threshold: float = 0.55
    # A/B mode: micro_only | micro_temporal | event_only | event_micro | full
    ab_mode: str = "full"
    use_temporal_memory: bool = True
    # Prevent entry spam on the same event hypothesis
    one_entry_per_event: bool = True


@dataclass(frozen=True)
class RiskConfig:
    dry_run: bool = True
    max_position: float = 1.0
    max_spread_bps: float = 15.0
    max_event_age_ms: int = 1500
    cooldown_ms: int = 1000
    max_daily_loss: float = 5.0
    max_open_notional: float = 50.0
    max_consecutive_losses: int = 3


@dataclass(frozen=True)
class ExecutionConfig:
    mode: str = "paper"
    order_type: str = "marketable_limit"
    max_slippage_bps: float = 5.0
    fill_mode: str = "mid"  # mid | hftbacktest
    default_qty: float = 0.001


@dataclass(frozen=True)
class StrategyConfig:
    decision: DecisionConfig = field(default_factory=DecisionConfig)
    market: MarketConfig = field(default_factory=MarketConfig)
    event: EventConfig = field(default_factory=EventConfig)
    signal: SignalConfig = field(default_factory=SignalConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    symbol: str = "BTCUSDT"

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision.__dict__,
            "market": {
                **{k: v for k, v in self.market.__dict__.items() if k != "windows_us"},
                "windows_us": list(self.market.windows_us),
            },
            "event": self.event.__dict__,
            "signal": self.signal.__dict__,
            "risk": self.risk.__dict__,
            "execution": self.execution.__dict__,
            "symbol": self.symbol,
        }


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    value = raw.get(name, {})
    return value if isinstance(value, dict) else {}


def load_strategy_config(path: str | Path | None = None) -> StrategyConfig:
    if path is None:
        path = Path(__file__).resolve().parents[2] / "configs" / "default.toml"
    path = Path(path)
    with path.open("rb") as f:
        raw = tomllib.load(f)

    market_raw = _section(raw, "market")
    windows = market_raw.get("windows_us", [100, 500, 1000, 5000, 20000])
    return StrategyConfig(
        decision=DecisionConfig(**_section(raw, "decision")),
        market=MarketConfig(
            levels=int(market_raw.get("levels", 10)),
            windows_us=tuple(int(x) for x in windows),
        ),
        event=EventConfig(**_section(raw, "event")),
        signal=SignalConfig(**_section(raw, "signal")),
        risk=RiskConfig(**_section(raw, "risk")),
        execution=ExecutionConfig(**_section(raw, "execution")),
    )


def apply_overrides(cfg: StrategyConfig, overrides: dict[str, Any]) -> StrategyConfig:
    """Apply dotted overrides like {"signal.entry_threshold": 0.7}."""
    decision = cfg.decision
    market = cfg.market
    event = cfg.event
    signal = cfg.signal
    risk = cfg.risk
    execution = cfg.execution
    symbol = cfg.symbol

    for key, value in overrides.items():
        if "." not in key:
            if key == "symbol":
                symbol = str(value)
            continue
        section, field_name = key.split(".", 1)
        if section == "decision":
            decision = replace(decision, **{field_name: value})
        elif section == "market":
            if field_name == "windows_us":
                value = tuple(value)
            market = replace(market, **{field_name: value})
        elif section == "event":
            event = replace(event, **{field_name: value})
        elif section == "signal":
            signal = replace(signal, **{field_name: value})
        elif section == "risk":
            risk = replace(risk, **{field_name: value})
        elif section == "execution":
            execution = replace(execution, **{field_name: value})
        else:
            raise KeyError(f"unknown override section: {section}")

    return StrategyConfig(
        decision=decision,
        market=market,
        event=event,
        signal=signal,
        risk=risk,
        execution=execution,
        symbol=symbol,
    )


def ab_mode_overrides(mode: str) -> dict[str, Any]:
    mode = mode.lower()
    mapping = {
        "a": "micro_only",
        "b": "micro_temporal",
        "c": "event_only",
        "d": "event_micro",
        "e": "full",
        "micro_only": "micro_only",
        "micro_temporal": "micro_temporal",
        "event_only": "event_only",
        "event_micro": "event_micro",
        "full": "full",
    }
    if mode not in mapping:
        raise ValueError(f"unknown ab mode: {mode}")
    resolved = mapping[mode]
    base = {"signal.ab_mode": resolved}
    if resolved == "micro_only":
        base.update(
            {
                "signal.event_weight": 0.0,
                "signal.micro_weight": 1.0,
                "signal.use_temporal_memory": False,
                "event.confirmation_required": False,
            }
        )
    elif resolved == "micro_temporal":
        base.update(
            {
                "signal.event_weight": 0.0,
                "signal.micro_weight": 1.0,
                "signal.use_temporal_memory": True,
                "event.confirmation_required": False,
            }
        )
    elif resolved == "event_only":
        base.update(
            {
                "signal.event_weight": 1.0,
                "signal.micro_weight": 0.0,
                "signal.use_temporal_memory": False,
                "event.confirmation_required": False,
            }
        )
    elif resolved == "event_micro":
        base.update(
            {
                "signal.event_weight": 0.45,
                "signal.micro_weight": 0.55,
                "signal.use_temporal_memory": False,
                "event.confirmation_required": True,
            }
        )
    else:  # full
        base.update(
            {
                "signal.event_weight": 0.45,
                "signal.micro_weight": 0.55,
                "signal.use_temporal_memory": True,
                "event.confirmation_required": True,
            }
        )
    return base


def dump_config(cfg: StrategyConfig, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg.to_dict(), indent=2, sort_keys=True) + "\n")
