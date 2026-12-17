# Production-grade **data** testing（仍禁止 Live 下单）

本阶段目标：用真实永续 L2+trades（或长时段录制）跑同一套 `iterate_method` 调参环。  
**不是**上实盘。

## 你现在可以直接跑

### A. 离线先打通（无外网 / 先验证管线）

```bash
bash scripts/run_prod_data_prep.sh
# 默认 DURATION_SEC=0 → prod-shaped 合成长 feed + align + bench + compare_fills + iterate
```

### B. 真生产级行情采样（推荐 ≥1 小时）

若本机访问 Binance 返回 **HTTP 451**（地区限制；本开发机 futures/spot 均可能被拒）：

```bash
# 必须先能访问公开 REST，再录制。优先开 VPN/代理，然后：
export BINANCE_REST_BASE=https://fapi.binance.com
export BINANCE_WS_BASE=wss://fstream.binance.com/stream
# 或现货：
# export BINANCE_SPOT_REST_BASE=https://api.binance.com
# export BINANCE_SPOT_WS_BASE=wss://stream.binance.com:9443/stream

python3 scripts/record_binance_futures.py --market futures --symbol BTCUSDT --duration-sec 300
# 或 --market spot
```

无外网时先用离线管线（`DURATION_SEC=0`）把 align/bench/iterate 跑通，联网后再换真录制文件。

```bash
# 5 分钟冒烟（futures；被墙则加 MARKET=spot）
DURATION_SEC=300 OUT=runs/prod_5m MARKET=spot bash scripts/run_prod_data_prep.sh

# 1 小时（真正开始调参用）
DURATION_SEC=3600 OUT=runs/prod_1h MARKET=futures bash scripts/run_prod_data_prep.sh
```

或手动：

```bash
python3 scripts/record_binance_futures.py --symbol BTCUSDT --duration-sec 3600 \
  --out data/binance_futures/btcusdt_1h.jsonl

# 可选：合并 X demo/真实事件 JSONL
python3 scripts/align_feed.py \
  --input data/binance_futures/btcusdt_1h.jsonl data/x_events.jsonl \
  --out data/binance_futures/btcusdt_1h_aligned.jsonl

python3 scripts/iterate_method.py \
  --input data/binance_futures/btcusdt_1h_aligned.jsonl \
  --align \
  --out runs/iterate_prod_1h

python3 scripts/compare_fills.py --input data/binance_futures/btcusdt_1h_aligned.jsonl
python3 scripts/bench_replay.py --input data/binance_futures/btcusdt_1h_aligned.jsonl
```

### C. Paper 短会话（真行情 + paper replay）

```bash
python3 scripts/run_paper_session.py --symbol BTCUSDT --duration-sec 180
```

仍然 `dry_run` / paper fill，不会下单。

### D. 更长历史成交（无完整 L2）

Binance Vision 提供 aggTrades，**没有**完整历史 L2：

```bash
python3 scripts/download_binance_vision_trades.py --symbol BTCUSDT --date 2024-06-01
```

用途：成交分布 / 容量；微观结构确认仍以录制 L2 为准。

## 已补齐的缺口

| 缺口 | 状态 |
|------|------|
| 连续 depth + trade 录制 | `record_binance_futures.py`（WS depth@100ms + aggTrade） |
| sequence gap / 断流重建 | `BookState` + snapshot resync |
| 事件对齐 / 去重 / 迟到 | `align_feed.py` + `iterate --align` |
| mid vs 队列成交 | `compare_fills.py`（可选装 `hftbacktest`） |
| 容量 / p50–p99 | `bench_replay.py` |
| Paper 路径 | `run_paper_session.py` |
| Live | **未做，默认禁止** |

## 调参怎么用真数据

```bash
python3 scripts/iterate_method.py --input path/to/aligned.jsonl --align --out runs/iterate_real
```

看 `ITERATE_REPORT.md` / `promoted.toml`。只有 gate 通过才考虑改 `configs/default.toml`。

## 诚实边界

- 免费公开接口拿不到多年完整 L2 历史；生产级微观结构以**自录 WS**为主。
- 未安装 `hftbacktest` 时用队列近似成交，不是交易所撮合 1:1。
- 录制期间断网会触发 reconnect/resync，检查 JSONL 里 `book_gap_count` / meta stats。
