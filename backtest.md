# QQQ 0DTE GEX & Order Flow 系统 — 回测可行性分析

> 分析日期: 2026-06-28 | 基于当前代码库与 Futu OpenAPI 能力

---

## 1. 算法回测可行性总览

| 算法 | 引擎模块 | 回测可行性 | 数据来源 | 说明 |
|------|----------|-----------|----------|------|
| **B-S Greeks** | `bs_greeks.py` | ✅ 完全可行 | 任何快照数据 | 纯数学函数，有 S/K/T/r/q/σ 即可 |
| **GEX 分布** | `gex_model.py` | ⚠️ 仅本地数据 | `gex_profiles` / `market_quotes_history` | Futu 无历史期权链 API |
| **OFI** | `micro_calculators.py` | ⚠️ 仅本地数据 | `micro_metrics_history` / `orderbook_snapshots` | Futu 无历史摆盘 API |
| **OBI** | `micro_calculators.py` | ⚠️ 仅本地数据 | `micro_metrics_history` / `orderbook_snapshots` | Futu 无历史摆盘 API |
| **VPIN** | `micro_calculators.py` | ⚠️ 仅本地数据 | `micro_metrics_history` / `ticker_history` | Futu 无历史逐笔 API |
| **CVD** | `ticker_handler.py` | ⚠️ 仅本地数据 | `micro_metrics_history` / `ticker_history` | Futu 无历史逐笔 API |
| **Quantile Normalizer** | `micro_calculators.py` | ✅ 已有 | `micro_metrics_history` (source='live') | 已使用 30 天本地历史 |
| **Signal Engine** | `signal_engine.py` | ⚠️ 部分可行 | `signal_history` + `gex_profiles` | 仅 GEX/价格信号可回测 |
| **Strategy Engine** | `strategy_engine.py` | ⚠️ 部分可行 | `strategy_history` + 已有数据 | 仅已有数据覆盖的信号可回测 |
| **价格趋势 (K线)** | N/A | ✅ 完全可行 | Futu `request_history_kline` | 8年日内/20年日线历史 |

---

## 2. Futu API 历史数据能力矩阵

| 数据类型 | API 方法 | 历史深度 | 回测直接可用? |
|---------|----------|---------|-------------|
| **K 线** (1m/5m/15m/30m/60m/日/周/月) | `request_history_kline` | 日内 8 年 / 日线 20 年 | ✅ 是 |
| **逐笔成交** (Tick) | `get_rt_ticker` | ❌ 仅实时 | ❌ 否 |
| **摆盘深度** (Order Book) | `get_order_book` | ❌ 仅实时 | ❌ 否 |
| **期权链** | `get_option_chain` | ❌ 仅实时 | ❌ 否 |
| **市场快照** (OI/IV) | `get_market_snapshot` | ❌ 仅实时 | ❌ 否 |
| **末日期权筛选** | `get_option_zero_dte_screener` | ❌ 仅实时 | ❌ 否 |
| **末日期权合约** | `get_option_zero_dte_contract` | ❌ 仅实时 | ❌ 否 |

**核心结论**: Futu API **仅提供历史 K 线数据**。所有微观结构数据（OFI/OBI/VPIN）和期权结构数据（GEX/OI/IV per strike）**必须通过本地系统持续运行来积累**。

---

## 3. 本地 DuckDB 数据资产（更新后）

经过本次数据库完善，系统现在持久化以下 11 张表的数据：

| 表名 | 数据粒度 | 写入频率 | 回测价值 |
|------|---------|---------|---------|
| `market_quotes_history` | 秒级行情+ Greeks | 每笔 Quote 推送 | ⭐⭐⭐⭐⭐ 期权链回放 |
| `micro_metrics_history` | 秒级 OBI(L1/L5/L20/L40)/OFI/VPIN/CVD/IV_Shift | 每帧摆盘+逐笔 | ⭐⭐⭐⭐⭐ 微观指标回放 |
| `gex_profiles` | 2秒级 per-strike GEX | 每 2 秒（在线+离线均写） | ⭐⭐⭐⭐⭐ GEX 分布回放 |
| `ticker_history` | 逐笔成交明细 | 每笔 Ticker | ⭐⭐⭐⭐⭐ VPIN 独立重建 |
| `orderbook_snapshots` | 秒级 top 5 档快照 | 每帧摆盘 | ⭐⭐⭐⭐ OBI 独立重建 |
| `signal_history` | 信号触发事件 | 每次触发 | ⭐⭐⭐⭐ 信号准确率验证 |
| `strategy_history` | 策略推荐 | 每次推荐 | ⭐⭐⭐⭐ 策略绩效验证 |
| `deal_history` | 成交记录 | 每笔成交 | ⭐⭐⭐⭐⭐ 实盘交易回测 |
| `order_history` | 订单状态变更 | 每次状态变化 | ⭐⭐⭐ 订单行为分析 |
| `position_inventory` | 当前持仓快照 | 每笔成交更新 | ⭐⭐⭐ 持仓状态恢复 |
| `trade_reviews` | 盘后复盘报告 | 手动触发 | ⭐⭐ AI 评价参考 |

### 数据积累时间线

| 运行时长 | 可回测内容 |
|---------|-----------|
| **1 天** | 单日 OFI/OBI/VPIN/GEX 完整微观画像 |
| **7 天** | 一周微观节奏模式，日间对比 |
| **30 天** | QuantileNormalizer 全量校准，分位数回测 |
| **90 天+** | 跨事件回测（FOMC/CPI/财报季等） |

---

## 4. 回测数据缺口总结

### 可以回测的（已有数据支撑）

1. **价格行为策略** — 通过 Futu K 线 API 获取 8 年 1 分钟 K 线，可回测任何基于价格+成交量的策略
2. **GEX 分布分析** — 使用本地 `gex_profiles` 表中积累的 per-strike GEX 历史
3. **微观指标回放** — 使用 `micro_metrics_history` 中已计算的 OFI/OBI/VPIN/CVD
4. **信号准确率** — 使用 `signal_history` + 后续价格走势验证
5. **策略绩效** — 使用 `strategy_history` + `deal_history` 验证
6. **B-S Greeks 计算** — 纯数学引擎，任何快照数据作为输入即可

### 无法回测的（Futu API 不支持）

1. **历史逐笔成交重建 VPIN** — 除非系统在那些时段实际运行并记录到 `ticker_history`
2. **历史摆盘重建 OFI/OBI** — 除非有 `orderbook_snapshots` 记录
3. **历史期权链重建 GEX** — 除非有 `market_quotes_history` 记录
4. **盘中其他标的的历史数据** — 系统目前仅订阅 `US.QQQ`

### 改善方向

- **数据采集覆盖**: 确保系统在交易时段持续运行，最大化数据积累
- **外部数据源**: 如需补充历史 GEX/Options 数据，可考虑购买专业数据（如 CBOE LiveVol、OptionMetrics）
- **K 线代理**: 对于没有微观数据的时期，可使用 K 线量价关系作为弱代理信号

---

## 5. 短期回测架构建议

基于现有数据能力，建议的回测模块架构：

```
┌─────────────────────────────────────────────────┐
│                  Backtest Engine                  │
│  (新建 backend/backtest/)                         │
├─────────────────────────────────────────────────┤
│  DataLoader         ← DuckDB (本地历史数据)        │
│  KlineLoader        ← Futu request_history_kline  │
│  StrategyRunner     ← 策略定义（复用现有引擎）       │
│  PerformanceCalc    ← 收益/回撤/Sharpe 等指标       │
│  ReportGenerator    ← Markdown/JSON 回测报告        │
└─────────────────────────────────────────────────┘
```

### 立即可行的回测场景

1. **GEX 支撑/阻力位回测**: 回放历史 GEX 分布，验证 Gamma Flip / Call Wall / Put Wall 对价格的磁吸效应
2. **VPIN 极端值预警回测**: 使用 `micro_metrics_history` 验证 VPIN > 0.8 后价格的短期方向性
3. **OFI/OBI 多空信号回测**: 验证 OFI 和 OBI 的极端分位数交叉信号的实际胜率
4. **信号引擎准确率**: 用 `signal_history` + 历史价格验证 SignalEngine 的准确率和时效性

---

## 6. 数据保留策略

为防止 `storage.db` 无限膨胀，系统已配置自动清理策略（`backend/db/connection.py:run_data_retention_cleanup()`）：

| 表 | 默认保留天数 | 可配置项 |
|----|-----------|---------|
| `ticker_history` | 90 天 | `DATA_RETENTION_TICKER_DAYS` |
| `orderbook_snapshots` | 90 天 | `DATA_RETENTION_ORDERBOOK_DAYS` |
| `market_quotes_history` | 365 天 | `DATA_RETENTION_QUOTES_DAYS` |
| `micro_metrics_history` | 365 天 | `DATA_RETENTION_METRICS_DAYS` |
| `gex_profiles` | 365 天 | `DATA_RETENTION_GEX_DAYS` |
| `signal_history` | 365 天 | `DATA_RETENTION_SIGNALS_DAYS` |
| `strategy_history` | 365 天 | `DATA_RETENTION_STRATEGY_DAYS` |

清理任务每 6 小时自动执行一次。可通过 `.env` 文件调整保留天数。
