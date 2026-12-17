# Event-HFT

事件驱动微观结构交易系统（V5）。**X/新闻事件只产生假设，微观结构确认后才允许下单意图**；默认 paper / dry-run，不接真实资金。

详细开发入组说明见 [docs/TEAM_ONBOARDING_FULL.md](docs/TEAM_ONBOARDING_FULL.md)。验效调参流程见 [docs/VALIDATION_METHOD.md](docs/VALIDATION_METHOD.md)。

---

## 1. 怎么用（最快路径）

### 环境

- Python 3.10+
- （可选）CMake ≥ 3.20 + C++17：只跑 `hft_demo`
- （可选）Rust：parameter engine 接口壳
- 不要把 `.env` / API Key 提交进仓库

```bash
git clone https://github.com/Shellingfordh/Event-HFT.git
cd Event-HFT
python3 -m pip install -r requirements.txt
cp .env.example .env   # 需要真 X stream 时再填 X_BEARER_TOKEN
```

### 一键验效 + 调参迭代（主方法）

```bash
python3 scripts/iterate_method.py --out runs/iterate_manual
# 真数据：
python3 scripts/iterate_method.py --input data/binance_futures/btcusdt_1h_aligned.jsonl --align \
  --out runs/iterate_prod
```

自动：feed → A/B 按 `composite_score` 排名 → sweep 门禁晋级 → 写出 `promoted.toml` → 再 Replay → `ITERATE_REPORT.md`。

完整冒烟（含 iterate + pytest）：

```bash
bash scripts/smoke_validation.sh
```

### 生产级数据测试准备（仍非 Live）

详见 [docs/PROD_DATA_TESTING.md](docs/PROD_DATA_TESTING.md)。

```bash
# 离线打通管线（prod-shaped 长 feed）
bash scripts/run_prod_data_prep.sh

# 真录制 1 小时 BTCUSDT 永续 L2+trades 再 iterate
DURATION_SEC=3600 OUT=runs/prod_1h bash scripts/run_prod_data_prep.sh
```

### 日常单步改参

```bash
python3 scripts/gen_synthetic_feed.py --out testdata/synthetic/feed.jsonl
python3 scripts/replay.py --input testdata/synthetic/feed.jsonl --out runs/manual \
  --override signal.entry_threshold=0.7
python3 scripts/run_ab.py --input testdata/synthetic/feed.jsonl --out runs/ab
python3 scripts/sweep_params.py --input testdata/synthetic/feed.jsonl --out runs/sweep
python3 scripts/compare_fills.py --input testdata/synthetic/feed.jsonl --out runs/fills
```

每次 run 目录至少包含：`config.json`、`decisions.jsonl`、`fills.jsonl`、`metrics.json`。  
排序看 `composite_score`，晋级看 holdout gate，不看单次胜率。

### X 事件采集

```bash
# 无 token：本地 demo 事件
bash scripts/run_x_event_engine.sh --demo
# 或
python3 services/x_event_engine/x_collector.py --demo --out data/x_raw.jsonl

# 真 stream：先在 .env 填 X_BEARER_TOKEN
bash scripts/run_x_event_engine.sh
```

### Binance 小样本

```bash
# 离线 fixture（默认）
python3 scripts/fetch_binance_sample.py --from-fixture testdata/binance/fixture.json

# 在线拉一小段公开 REST（无需交易密钥）
python3 scripts/fetch_binance_sample.py --symbol BTCUSDT --out testdata/binance/sample_feed.jsonl
python3 scripts/replay.py --input testdata/binance/sample_feed.jsonl --out runs/binance
```

### C++ demo（可选）

```bash
./scripts/build.sh
./build/hft_demo
# 或
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j4
./build/hft_demo
```

主研究环在 **Python Replay**；C++ 目前是同契约的热路径 demo，不是完整回放引擎。

---

## 2. 怎么部署（当前阶段）

本阶段**没有生产 Live 部署**。推荐环境分层：

| 环境 | 做什么 | 怎么起 |
|------|--------|--------|
| Dev / CI | 合成 feed + pytest + smoke | `bash scripts/smoke_validation.sh` |
| Research | 录制/合成 JSONL → Replay / A/B / sweep | `scripts/replay.py` 等 |
| Paper（规划中） | 真行情 + paper 成交 | `execution.mode=paper`，仍 dry-run |
| Live | 显式开启、独立风控与 kill switch | **未实现，默认禁止** |

运行时产物：

- `testdata/` — 可提交的小样本
- `data/` — 本地采集（gitignore）
- `runs/` — 回放与扫参产物（gitignore）
- `.env` — 仅本机（gitignore）

配置入口：[`configs/default.toml`](configs/default.toml)。关键旋钮：`signal.entry_threshold`、`event_weight`/`micro_weight`、`decision.max_event_age_ms`、`execution.fill_mode`（`mid` | `hftbacktest`）。

---

## 3. 开发边界（什么做 / 什么不做）

**做**

- 可复现 Replay（按 `received_ts_ns` 排序，禁止未来数据）
- 事件假设 + 微观结构确认 + decision clock + risk → OrderIntent
- Paper / 仿真成交与 metrics / A/B / 参数门禁
- 模块解耦：Strategy 不直连交易所；Execution 不做 Alpha 判断

**不做（本阶段）**

- 真实下单 / 托管密钥 / 把私有 Alpha 公式写进公开仓
- 整体迁到 Nautilus / Barter 作主引擎
- Hot path 写 DB、dashboard、阻塞 HTTP/LLM
- 把「回测赚钱」当成可上线依据（必须过 holdout gate）

哲学一句话：**先 Replay，再 Paper，最后才 Live。**

---

## 4. 功能实现情况

| 模块 | 状态 | 说明 |
|------|------|------|
| JSONL schema / Recorder | 已实现 | market / event / decision / intent / fill |
| 合成 feed | 已实现 | 含 duplicate / OOO / late / stale 注入 |
| Python Replay 引擎 | 已实现 | 确定性；no-lookahead 断言 |
| Decision clock + one-in-flight | 已实现 | 超时 / 忙时 → HOLD |
| Event alpha + fusion（工程基线） | 已实现 | 公开启发式，非验证过的私有 Alpha |
| Microstructure + temporal memory | 已实现 | 工程基线特征 |
| Risk gates | 已实现 | 仓位 / 点差 / 事件过期 / cooldown 等 |
| Paper mid fill | 已实现 | `execution.fill_mode=mid` |
| 队列/延迟成交适配 | 已实现（近似） | 无 `hftbacktest` 包时用 QueueAware 近似；装上后可接真库 |
| A/B A–E | 已实现 | `scripts/run_ab.py` |
| 参数 sweep + promote/reject | 已实现 | 禁止「仅 train 正 PnL」晋级 |
| X collector | 部分 | `--demo` 可用；真 stream 需 token |
| Binance 永续 L2 录制 | 已实现 | WS depth+aggTrade、gap resync→JSONL；Vision 仅 trades |
| 事件对齐/去重/迟到 | 已实现 | `align_feed.py` / `iterate --align` |
| 回放 bench | 已实现 | `bench_replay.py`（wall / decision p50–p99 / RSS） |
| Paper 会话 | 已实现 | `run_paper_session.py`（真行情+paper，不下单） |
| Binance REST 小样本 | 已实现 | fixture / 短 REST |
| C++ hot-path demo | demo | 硬编码盘口冒烟，非完整 Replay |
| Rust parameter engine | 接口壳 | 逻辑 redacted / `valid=false` |
| 真交易所 Live adapter | 未做 | 默认 dry-run |
| 生产 dashboard / 延迟直方图运维 | 未做 | 属后续 P3 |

架构简图：

```text
Event JSONL ──┐
              ├─► ReplayEngine ─► Fusion ─► Risk ─► FillSim ─► metrics / runs/
Market JSONL ─┘
```

---

## 5. 测试用例测好了吗？

**结论：验效/调参方法环已自跑通并固化默认参数；不是生产级全覆盖。**

当前结果（本机）：

```bash
python3 scripts/iterate_method.py --out runs/iterate_check
python3 -m pytest -q
# 18 passed
```

自迭代已验证：`confirmation_lift(E−C)>0`，晋级簇写入 `configs/default.toml`（`entry_threshold=0.70`, `event_weight=0.35`, `one_entry_per_event=true`）。

| 文件 | 覆盖点 |
|------|--------|
| `tests/test_features.py` | 事件特征、盘口 imbalance / microprice |
| `tests/test_replay_no_lookahead.py` | 时间排序、确定性、lookahead 检测、late HOLD、one-in-flight、乱序输入重排 |
| `tests/test_metrics_ab_sweep.py` | A/B 产物、sweep gate、成交适配器、Binance fixture→replay |

一键集成：`bash scripts/smoke_validation.sh`（含上述 pytest）。

**已覆盖**

- 无未来函数（no-lookahead）
- 同一 feed 两次 metrics 一致
- late decision / in-flight 阻塞
- A/B 与参数门禁写入 `runs/`
- mid vs queue-aware fill 可对比

**尚未覆盖 / 弱项**

- C++ `ctest` 未接入主 CI 流程（本环境甚至可能无 cmake）
- 无大规模真实 L2 回归集
- 无 Live 下单、断线重连、对账的端到端测试
- 原生 `hftbacktest` 未作为强制依赖（可选）；当前用近似成交器保可跑
- X 真 stream 需人工 token，CI 只用 `--demo`

合并前最低门槛建议：`bash scripts/smoke_validation.sh` 全绿。

---

## 6. 目录速查

```text
configs/          默认策略与 paper 配置
src/core/         模型、配置、schema、recorder
src/features/     微观结构 / 时间记忆 / 事件特征
src/strategy/     event alpha、fusion、decision clock
src/risk/         风控
src/execution/    paper mid / hftbacktest 适配
src/replay/       回放引擎
src/research/     metrics、A/B、sweep、synthetic
scripts/          CLI：replay / ab / sweep / smoke …
services/         X collector 等
testdata/         合成与 Binance fixture
tests/            pytest
docs/             架构、验效方法、入组长文
cpp/              C++ demo
rust/             parameter engine 壳
```

---

## 7. 安全

- 默认 `risk.dry_run = true`，`execution.mode = "paper"`
- `.env` 不入库；只提交 `.env.example`
- Alpha / 参数晋级：**train 赚钱但 test 不赚钱 → reject**
