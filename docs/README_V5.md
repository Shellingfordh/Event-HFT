# Event-Driven Microstructure Trading System V5

X/Twitter events form a **hypothesis**. Microstructure confirms or rejects it. Risk gates execution. Default mode is paper/dry-run.

```text
X/Twitter -> Event Intelligence -> Event Alpha
                                   \
                                    -> Signal Fusion -> Risk -> Execution
Market Data -> Order Book -> Microstructure /
                             Temporal Memory
```

Engineering pattern inspired by [jev-trader](https://github.com/jarrodwatts/jev-trader): bounded decision clock, one-in-flight, late → HOLD, receipts off the hot path.

## Quick validation

See [VALIDATION_METHOD.md](VALIDATION_METHOD.md).

```bash
python3 -m pip install -r requirements.txt
bash scripts/smoke_validation.sh
```

Key scripts:

- `scripts/gen_synthetic_feed.py` — synthetic L2/trades/events
- `scripts/replay.py` — deterministic replay → `runs/<id>/`
- `scripts/run_ab.py` — A–E matrix
- `scripts/sweep_params.py` — grid + holdout promote/reject gate
- `scripts/compare_fills.py` — mid vs queue/latency fills
- `scripts/fetch_binance_sample.py` — Binance sample or offline fixture

## Safety

No credentials in repo. Live adapters must be explicitly enabled outside defaults. Alpha formulas here are engineering baselines, not a validated proprietary strategy.
