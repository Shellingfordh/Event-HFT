# Validation Method（快速验效 + 调参迭代）

目标：改参数 → 同 feed 重跑 → 看固定指标卡 → 只有 holdout gate 通过才晋级。

**不要只看胜率或单次 PnL。**

## 一键迭代（主入口）

```bash
python3 scripts/iterate_method.py --out runs/iterate_manual
```

它会自动完成：

1. 生成多 episode 合成 feed（含确认成功 / 假突破 / 空头确认）
2. A/B A–E，按 `composite_score` 排名，并输出 confirmation lift（E/D − C）
3. 参数网格 + **event-balanced** train/test 切分 + promote/reject 门禁
4. 写出 `promoted.toml`（或 shadow）
5. 用选中配置再 Replay，并对比 mid vs 队列成交
6. 产出 `iterate_report.json` + `ITERATE_REPORT.md`

冒烟（含 iterate + pytest）：

```bash
bash scripts/smoke_validation.sh
```

## 指标卡

| 指标 | 用途 |
|------|------|
| `composite_score` | 主排序：path + fill_rate − late − slip − DD |
| `avg_path_1s` / `avg_path_5s` | 成交后路径质量 |
| `fill_rate` | fills/entries，打压 entry 滥发 |
| `late_ratio` | decision clock 健康度 |
| `avg_slippage` | mid vs queue-aware 差异 |
| `pnl` | 仅辅助，不可单独晋级 |

## A/B 诊断

| Mode | 含义 |
|------|------|
| A micro_only | 只有微观结构 |
| B micro_temporal | + 时间记忆 |
| C event_only | 只有事件（易在假事件上误触发） |
| D event_micro | 事件 + 微观确认 |
| E full | 事件 + 微观 + 时间记忆 |

健康信号：`confirmation_lift_E_minus_C > 0`（假事件 feed 上 E 应打过 C）。

## 晋级门禁

拒绝条件包括：

- train/test 成交不足
- train 正 PnL 且 test 负 PnL
- test `avg_path_1s` 过弱
- late_ratio / drawdown / fill_rate 失控

**禁止**：仅因 train 赚钱就写入默认配置。

## 手工单步

```bash
python3 scripts/gen_synthetic_feed.py --out testdata/synthetic/feed.jsonl
python3 scripts/replay.py --input testdata/synthetic/feed.jsonl --override signal.entry_threshold=0.7
python3 scripts/run_ab.py --input testdata/synthetic/feed.jsonl
python3 scripts/sweep_params.py --input testdata/synthetic/feed.jsonl
python3 scripts/compare_fills.py --input testdata/synthetic/feed.jsonl
```

## 本轮自迭代结论（已写入默认配置）

在多 episode 合成 feed 上：

- E 的 `composite_score` 高于 C（confirmation 有价值）
- C 虽 path 看着不差，但 `fill_rate` 极低（entry 滥发）→ 综合排名靠后
- 晋级簇：`entry_threshold=0.70`，`event_weight=0.35`，`micro_weight=0.65`，`one_entry_per_event=true`
- 已写回 [`configs/default.toml`](../configs/default.toml)

再用真实 Binance L2 时：先 `fetch_binance_sample` / 自备 JSONL，再跑同一套 `iterate_method.py`（把 `--` feed 换成真实路径前，可先 `replay.py --input ...`）。
