# QQQ 期权 GEX & 市场微观结构系统主计划 (plan.md)

本计划旨在构建一个高端、多维度的 **QQQ 期权 GEX & 市场微观结构分析助手**。系统结合富途 API、DuckDB 分析引擎、Playwright 视觉抓取、大语言模型（Gemini & DeepSeek）以及企业微信智能推送。同时，为 Web 控制台提供极其丰富的**动态调参、手动调试触发、实时日志输出与模拟注入**空间。

---

## 1. 核心架构与模块设计

本系统采用 **React (Vite) 前端 + FastAPI 后端 + DuckDB 数据引擎 + Futu OpenD API 订阅** 的全栈架构。

### 1.1 系统数据与通信拓扑图
```mermaid
graph TD
    subgraph 数据源 (Data Sources)
        Futu[Futu OpenD API] -->|实时逐笔/买卖盘/行情| Conn[Futu Context Manager]
        Winner[WinnerStock 网页] -->|Playwright 截图| Vision[Vision Parser]
    end

    subgraph 后端核心 (FastAPI Core)
        Conn -->|行情/逐笔/买卖盘| Calc[Math Engines: GEX/OFI/OBI/VPIN]
        Conn -->|订单/成交回调| Sync[Zero-Polling Position Syncer]
        Calc -->|指标时序| DB[(DuckDB Storage)]
        Sync -->|持仓存量| DB
        
        DB -->|30天历史分位数归一化| Calc
        
        Scheduler[Dynamic Scheduler] -->|盘中 1m/5m 报告触发| LLM[LLM Router]
        LLM -->|DeepSeek v4 (Pro/Flash) / Gemini 3.5 Flash| WeChat[WeChat Queue & Throttler]
    end

    subgraph 调试与控制 (Web Console)
        WS[WebSocket Broadcaster] <-->|双向实时数据/日志/配置| UI[Glassmorphic React Console]
        UI -->|修改参数/手动触发/模拟注入| WS
    end
    
    WeChat -->|企业微信 Markdown 推送| WC[WeChat Server]
```

### 1.2 核心业务约束与成本预算 (System Constraints & Budget)
1. **服务与 API 费用预算限制**：
   - **大模型 API 消耗与自适应智能路由**：盘中高频调用大模型将产生明显的 Token 费用与响应延迟。系统为此设计多模态与数理自适应路由方案：
     - **多模态分析（如 Playwright 截图、GEX 图表、盘口热力图等视觉识别）**：统一分流至 **Gemini 3.5 Flash**，其拥有极其顶尖的多模态理解能力、极高的响应速度与极低廉的成本。
     - **数理与逻辑推算（只涉及时序数值、Greeks 计算、成交量毒性逻辑推理与衍生）**：统一分流至 **DeepSeek**。
     - **DeepSeek 性能档位自适应机制**：根据分析内容与行情的**紧急性/重要性**进行档位无缝调整：
       - *高紧急性 / 关键突发事件*（如突破 Gamma Flip 零点能级、OFI/OBI/VPIN 月度百分位触发爆表）：自动切换至 **DeepSeek V4-Pro**，输出专家级深度对冲报告与心理行为偏差解析。
       - *常规轮询 / 盘整冷稳行情*（如普通的 15m/30m 盘中例行汇报）：自动使用高速低成本的 **DeepSeek V4-Flash**，进行基础状态的纯数值逻辑推演，大幅压缩运行成本。
   - **富途行情权限**：本系统摆盘及微观指标默认基于 **美股 Level 3 (四十档摆盘)** 深度。运行此系统需确保富途账户已开通 Level 3 权限，对未开通用户提供优雅降级至 10 档深度（Level 2）的自适应调整逻辑。
2. **长连接配额限制 (Subscription Quotas)**：
   - 每一个 `(证券代码, SubType)` 订阅占用 1 个配额。系统严格遵守富途 Level 2 (300 额度) / Level 3 (100 额度) 的物理上限，并在订阅和反订阅间执行 60 秒的硬性 Cooldown 冷却时间，防止频繁操作被 OpenD 拒载。
3. **本地数据库与数据生命周期**：
   - 逐笔成交每秒写入频繁，为防止 DuckDB 数据库文件 `storage.db` 发生病态膨胀，系统入库前强制运行 “Data Shaving” 剃刀算法过滤冗余列。若本地 `storage.db` 文件丢失或重置，系统将在启动时自动触发 Phase A 进行重新 Bootstrap 初始化拉取。

### 1.3 黄金主路径验收标准 (Acceptance Criteria)
- **验收场景 1：控制台高阶调试（我做 X，应该看到 Y）**
  - **操作**：我打开局域网内的 Web 浏览器（本地或 iPad）访问控制台界面。
  - **期望效果**：页面呈现精美的玻璃磨砂极简暗黑风，能即时看到 QQQ 的实时 GEX 分布曲线与 OFI/OBI/VPIN indicators。在控制台顶部，应有显眼且发光的富途长连接状态指示灯（`🟢 Futu Conn: 在线`）。
  - **操作**：我在参数面板上滑动“模拟股价/IV”偏置条。
  - **期望效果**：图表应立刻出现**双曲线对比**（实线代表富途当前真实行情，虚线代表拖动滑动条后的模拟数据变动），本地数据库不写入任何新数据，也绝不触发微信推送报警，彻底隔绝生产风险。
- **验收场景 2：实盘成交零轮询同步（我做 X，应该看到 Y）**
  - **操作**：我在富途牛牛（或主操盘端）下单并成交一笔 QQQ 0DTE 期权。
  - **期望效果**：富途 OpenD 零时差捕获主动成交推送，Web 端的“持仓清单”和本地 DuckDB 的 `position_inventory` 记录应在 1s 内增量同步刷新，无需手动按 F5，且后台重算 Portfolio 整体敞口。
- **验收场景 3：微信智能降频推送（我做 X，应该看到 Y）**
  - **操作**：触发日内大波动或我手动在控制台点击“一键强启企微测试”。
  - **期望效果**：企业微信群应在 60s 内收到排版清晰的高级期权报告；当我连续点击或大行情爆发时，由于 Token 桶算法限流，推送队列会自动平滑排队（严格控制在每分钟 15 条以下），绝不被腾讯接口官封或返回 `40058` 错码。

---

## 2. 数据获取方案 (Data Acquisition)

根据 [futuapi/SKILL.md](file:///d:/kc/Desktop/OrderFlowTrade/SKILLS/futuapi/SKILL.md) 提供的 API 标准，我们采用**订阅推送 (Subscription-based Callbacks) 结合局部按需查询**的机制，确保高吞吐量并彻底规避频次限制 (Rate Limit)。

### 2.1 基础与期权行情获取
1. **QQQ 现货实时行情与末日期权获取**：
   - **二阶段数据获取模式**：
     - **Phase A: 每日启动/开盘 Bootstrap (每日 1 次)**：
       调用 `get_option_zero_dte_screener`（末日期权标的筛选），获取 QQQ 的 0DTE `chain_info` 与 `strike_date_timestamp`。
       - **方法签名**：`get_option_zero_dte_screener(market=OptionMarket.US_SECURITY)`
       - **返回关键字段**：`owner` (标的代码，过滤得到 `US.QQQ`), `iv` (隐波), `volume` (期权总成交量), `open_interest` (总持仓量), 以及核心的 **`chain_info`** 结构体（内含 `strike_date_timestamp`、`product_code`、`multiplier`）。
     - **Phase B: 10 秒极速 Polling (盘中循环触发)**：
       每 10 秒使用 Phase A 缓存的参数，调用 `get_option_zero_dte_contract`（末日期权合约列表），直连获取 QQQ 当前所有 0DTE 期权合约的实时最新行情与所有希腊字母。
       - **方法签名**：`get_option_zero_dte_contract(owner='US.QQQ', strike_date_timestamp, chain_info)`
       - **返回关键字段**：
         - `option` (合约代码，如 `US.QQQ260626C450000`), `name` (合约名称), `option_type` (看涨 `'CALL'` / 看跌 `'PUT'`)
         - `option_price` (实时权利金), `change_ratio` (涨跌幅), `volume` (单合约成交量), `open_interest` (未平仓合约量 OI)
         - **全套 GREEKS (实时计算值)**：`iv` (隐含波动率), `delta` (Δ), `gamma` (Γ), `vega` (Vega), `theta` (θ), `rho` (Rho)
         - `buy_break_even_point` (买方盈亏平衡点), `buy_profit_probability` (买方获利概率), `sell_profit_probability` (卖方获利概率)
   - **关键技术细节与处理算法 (Nuance & Regex Parse)**：
     - **行权价与到期日解析**：与常规期权链不同，`get_option_zero_dte_contract` 返回的 DataFrame **不含有独立的 `strike_price` (行权价) 或 `strike_date` (到期日) 字段**。
     - **处理逻辑**：系统必须通过正则表达式从 `option` 合约代码（如 `'US.QQQ260626C450000'`) 中解析提取出行权价。Futu 的格式为：`前缀 + YYMMDD + [C/P] + 行权价*1000`。
       ```python
       # 行权价解析正则：提取看涨或看跌标识符后面的数字并除以 1000.0
       import re
       def parse_strike_from_code(option_code: str) -> float:
           match = re.search(r"[CP](\d+)$", option_code)
           return int(match.group(1)) / 1000.0 if match else 0.0
       ```
     - **IV 偏移因子自适应修正 ($IV\_Shift\_Factor$)**：根据采样到的最靠近平值 (ATM) 的 5 个 0DTE 合约的实时 $IV^{\text{real}}$，计算其相比于盘前基准的偏移比率：
       $$ IV\_Shift\_Factor = \frac{\sum_{j=1}^{5} \sigma^{\text{real}}_{j}}{\sum_{j=1}^{5} \sigma^{\text{pre}}_{j}} $$
       以此因子校准非平值 Strike 的隐含波动率，确保盘中隐波剧烈崩塌或暴涨时，GEX 翻转点和阻力能级无位移误差。
   - **频次与额度开销分析**：
     - 每 10 秒轮询 1 次合约，30 秒消耗 3 次配额。
     - `get_option_zero_dte_contract` 额度为 60次/30s，轮询开销**仅占官方配额上限的 5%**，安全性极高。
3. **每日全期权链数据快照（盘前/盘后一次性获取）**：
   - 盘前 09:20 运行 `get_option_chain` 与 `get_market_snapshot` 获取 QQQ 所有在期权链上的合约数据（包含未平仓合约量 Open Interest, 行权价, 期权类型等），保存在本地计算。

### 2.2 实时行情数据流订阅与回调机制 (Real-Time Subscription & Push Channel)

为支撑 OFI、OBI、VPIN 算法，系统将**仅对现货标的**（即 `US.QQQ` 正股）进行高频实时行情数据订阅。对于 0DTE 期权合约，我们通过 10 秒级别的极速轮询（Phase B）直接获取其最新的期权链、权利金、希腊字母与隐含波动率，无需（也不应该）订阅其原始的高频四十档摆盘与逐笔成交。

#### 1) 订阅执行与配额限制
- **订阅接口**：使用 `quote_ctx.subscribe(code_list, sub_types, is_first_push=True)` 进行订阅。
- **订阅对象**：**仅限 `US.QQQ` 现货标的**。
- **订阅子类型 (SubType)**：
  - `SubType.QUOTE`（实时报价）：更新标的最新现价、今日开盘价、最高价、最低价、昨收价等。
  - `SubType.ORDER_BOOK`（实时摆盘）：获取买卖四十档高频挂单深度，用于计算现货 OBI。
  - `SubType.TICKER`（实时逐笔）：捕获现货每一笔主动买卖成交方向、数量，用于计算现货 OFI 与 VPIN 桶。
- **订阅配额 (Quota) 的极致优化**：
  - 每一个 `(证券代码, SubType)` 组合消耗 1 个 Quota 额度。
  - 在本系统中，由于**仅订阅现货标的 `US.QQQ`**，因此总共仅消耗 **3 个配额**（即 `US.QQQ` 的 `QUOTE`、`ORDER_BOOK` 和 `TICKER` 订阅）。
  - 这相比于订阅几十个期权合约的繁琐方案，**配额开销直接从 84 个暴降至 3 个（降幅 96.4%）**！这彻底释放了系统的物理额度配额压力，哪怕在最基础的富途账户（无任何资产门槛限制，配额上限 30 个）下运行也绝对安全、永远不会踩到配额红线，并为后续横向扩展其他指数标的（如 SPY, IWM）留出了几乎无限的富余空间。
- **防频繁订阅保护 (Cooldown)**：
  - 代码被订阅成功后，**必须间隔 60 秒以上**才允许对其执行 `unsubscribe` (反订阅)，否则 OpenD 拒绝调用。由于我们仅订阅现货 `US.QQQ` 且盘中从不进行反订阅操作，因此我们**物理上完美规避了 60 秒反订阅冷却惩罚**，彻底杜绝了因切换标的导致的 API 锁死风险。

#### 2) 断线重连与重新订阅状态机 (Reconnection & Resubscription Lifecycle)
由于富途 OpenD 采用 TCP 长连接，系统在 `backend/futu_manager.py` 中内置断线补连状态机：
- 当触发连接断开或 `on_error` 时，系统自动将全局状态置为 `🔴 断开`，并开始执行退避算法重试（1s, 2s, 4s, 8s, 16s，最大 30s）。
- 连接建立成功后，状态过渡为 `🟡 重连中`，系统立即从内存中调取活跃的 `active_subscriptions` 集合，并在 10 秒内**分批向富途补发订阅请求**。
- 一旦所有行情与摆盘回调订阅完成重建，系统指示灯重回 `🟢 在线`。重连真空期间产生的所有成交明细将由 API 进行同步。

#### 3) 回调类继承与数据格式解析
系统需建立专门的异步接收 Handler 类，覆盖 `on_recv_rsp` 方法（底层由 OpenD 异步工作线程触发，必须避免耗时阻塞，重要分析需丢入独立队列）：

1. **`StockQuoteHandlerBase`（实时报价回调）**：
   - **返回数据**：`ret, data`（`data` 为 **Pandas DataFrame**）。
   - **数据处理逻辑**：
     - 获取最新报价：`last_price = data.iloc[0]['last_price']`。
     - 单次推送成交增量计算：由于 `volume` 字段是今日累计成交量，需本地缓存前一帧量，做差求得此间隔内的成交变动：
       $$ \text{Interval\_Volume} = \text{Volume}_t - \text{Volume}_{t-1} $$
     - 期权专有字段提取：直接读取 `implied_volatility`、`delta`、`gamma`、`vega`、`theta`。

2. **`OrderBookHandlerBase`（实时摆盘/四十档深度回调）**：
   - **返回数据**：`ret, data`（`data` 为 **Python 字典**）。
   - **数据结构**：
     ```python
     {
         'code': 'US.QQQ',
         'svr_recv_time_bid': '...',
         'svr_recv_time_ask': '...',
         'Ask': [(ask_price_1, ask_vol_1, order_count_1), ...], # 卖单按价格升序，最高达 40 档
         'Bid': [(bid_price_1, bid_vol_1, order_count_1), ...]  # 买单按价格降序，最高达 40 档
     }
     ```
   - **数据处理与 OBI 计算**：
     - 提取买一/卖一：`bid_p1, bid_v1 = data['Bid'][0][0], data['Bid'][0][1]`；`ask_p1, ask_v1 = data['Ask'][0][0], data['Ask'][0][1]`。
     - 实时 L1 盘口不平衡度 (OBI L1) 计算：
       $$ OBI_{\text{L1}} = \frac{V_{\text{bid}, 1} - V_{\text{ask}, 1}}{V_{\text{bid}, 1} + V_{\text{ask}, 1}} $$
     - 实时五档、二十档和四十档深度不平衡度 (OBI Depth) 计算：
       $$ OBI_{\text{Depth}} = \frac{\sum_{i=1}^M V_{\text{bid}, i} - \sum_{i=1}^M V_{\text{ask}, i}}{\sum_{i=1}^M V_{\text{bid}, i} + \sum_{i=1}^M V_{\text{ask}, i}} \quad (M \in \{5, 20, 40\}) $$

3. **`TickerHandlerBase`（实时逐笔成交回调）**：
   - **返回数据**：`ret, data`（`data` 为 **Pandas DataFrame**）。
   - **数据处理与累计 CVD 计算**：
     - 逐笔行迭代，检测方向：`direction = row['ticker_direction']`（取值 `"BUY"` / `"SELL"` / `"NEUTRAL"`）。
     - 计算累计成交量偏差 (CVD, Cumulative Volume Delta)：
       - 若 `"BUY"`（买方主动吃单，撞向卖一）：$CVD = CVD + \text{volume}$。
       - 若 `"SELL"`（卖方主动砸单，撞向买一）：$CVD = CVD - \text{volume}$。
       - 若 `"NEUTRAL"`（中间价对倒/暗盘交叉成交）：忽略，不计入 CVD。
     - 获取当前推送块微观成交量加权均价 (Chunk VWAP)：
       $$ \text{Chunk\_VWAP} = \frac{\sum (Price_i \times Volume_i)}{\sum Volume_i} $$

### 2.3 交易与持仓实时推送（零轮询同步）
1. **持仓同步**：
   - 注册 `TradeOrderHandlerBase`（订单推送）与 `TradeDealHandlerBase`（成交推送）回调。
   - 当收到成交回调时（`on_recv_rsp` 触发），提取成交合约、成交数量、方向等，直接在 DuckDB 中增量更新当前持仓存量表（`position_inventory`），实现 **0% 轮询频次占用**。
2. **账户与订单初始对齐**：
   - 启动时调用一次 `get_acc_list()` 和 `position_list_query(refresh_cache=True)`，将本地内存与富途服务器持仓完成强对齐。

---

## 3. 数据存储方案 (Data Storage - DuckDB)

### 3.1 核心数据库表 Schema 设计
-- 实际生产环境共 11 张表（由 backend/db/connection.py 统一 Bootstrap 管理）
-- 其中 5 张为核心业务表，6 张为数据积累/回测支撑表

-- 1. QQQ 正股/期权价格与 Greeks 高频时序表 (秒级更新)
--    volume 字段存储区间增量（非 Futu 原始累计量），由 QuoteHandler 计算
CREATE TABLE IF NOT EXISTS market_quotes_history (
    timestamp TIMESTAMP,
    code VARCHAR(32),
    last_price DOUBLE,
    volume INTEGER,
    open_interest INTEGER,
    iv DOUBLE,
    delta DOUBLE,
    gamma DOUBLE,
    vega DOUBLE,
    theta DOUBLE,
    PRIMARY KEY (timestamp, code)
);

-- 2. 微观不平衡度指标历史表 (用于分位数滚动计算，支持多标的)
--    source 字段区分 'live'(真实行情) / 'simulated'(离线仿真)，QuantileNormalizer 仅取 'live'
CREATE TABLE IF NOT EXISTS micro_metrics_history (
    timestamp TIMESTAMP,
    ticker VARCHAR(16),
    ofi DOUBLE,
    obi DOUBLE,
    obi_l5 DOUBLE,
    obi_l20 DOUBLE,
    obi_l40 DOUBLE,
    vpin DOUBLE,
    cvd DOUBLE DEFAULT 0,
    iv_shift DOUBLE,
    source VARCHAR(8) DEFAULT 'live',
    PRIMARY KEY (timestamp, ticker)
);

-- 3. 期权日内 GEX 曲线快照表 (在线/离线模式均落库，供回测使用)
CREATE TABLE IF NOT EXISTS gex_profiles (
    timestamp TIMESTAMP,
    ticker VARCHAR(16),
    strike DOUBLE,
    call_gex DOUBLE,
    put_gex DOUBLE,
    total_gex DOUBLE,
    PRIMARY KEY (timestamp, ticker, strike)
);

-- 4. 实时持仓存量表 (由交易推送和启动强对齐实时维护)
CREATE TABLE IF NOT EXISTS position_inventory (
    acc_id VARCHAR(32),
    code VARCHAR(32),
    qty INTEGER,
    cost_price DOUBLE,
    updated_time TIMESTAMP,
    PRIMARY KEY (acc_id, code)
);

-- 5. 盘后交易导师点评表
CREATE TABLE IF NOT EXISTS trade_reviews (
    date DATE PRIMARY KEY,
    acc_id VARCHAR(32),
    grade VARCHAR(2),
    raw_review_md TEXT,
    psych_biases TEXT
);

-- 6. 逐笔成交历史表 (原始 tick 级别，供回测 VPIN/CVD 重建)
CREATE TABLE IF NOT EXISTS ticker_history (
    sequence BIGINT PRIMARY KEY,
    time TIMESTAMP,
    code VARCHAR(32),
    price DOUBLE,
    volume BIGINT,
    ticker_direction VARCHAR(16),
    type VARCHAR(32)
);

-- 7. 成交流水去重表 (deal_id 强幂等)
CREATE TABLE IF NOT EXISTS deal_history (
    deal_id VARCHAR(64) PRIMARY KEY,
    time TIMESTAMP,
    code VARCHAR(32),
    direction VARCHAR(16),
    qty INTEGER,
    price DOUBLE,
    acc_id VARCHAR(32)
);

-- 8. 订单状态变更历史表 (审计订单生命周期)
CREATE TABLE IF NOT EXISTS order_history (
    order_id VARCHAR(64) PRIMARY KEY,
    time TIMESTAMP,
    code VARCHAR(32),
    order_status VARCHAR(16),
    trd_side VARCHAR(8),
    qty INTEGER,
    dealt_qty INTEGER,
    price DOUBLE,
    dealt_avg_price DOUBLE,
    acc_id VARCHAR(32),
    status_desc VARCHAR(256)
);

-- 9. 摆盘快照表 (top 5 档周期性采样，供回测 OBI 重建)
CREATE TABLE IF NOT EXISTS orderbook_snapshots (
    timestamp TIMESTAMP,
    code VARCHAR(32),
    bid_price_1 DOUBLE, bid_vol_1 INTEGER,
    bid_price_2 DOUBLE, bid_vol_2 INTEGER,
    bid_price_3 DOUBLE, bid_vol_3 INTEGER,
    bid_price_4 DOUBLE, bid_vol_4 INTEGER,
    bid_price_5 DOUBLE, bid_vol_5 INTEGER,
    ask_price_1 DOUBLE, ask_vol_1 INTEGER,
    ask_price_2 DOUBLE, ask_vol_2 INTEGER,
    ask_price_3 DOUBLE, ask_vol_3 INTEGER,
    ask_price_4 DOUBLE, ask_vol_4 INTEGER,
    ask_price_5 DOUBLE, ask_vol_5 INTEGER,
    PRIMARY KEY (timestamp, code)
);

-- 10. 信号触发历史表 (供回测验证信号准确率)
CREATE TABLE IF NOT EXISTS signal_history (
    timestamp TIMESTAMP,
    ticker VARCHAR(16),
    signal_name VARCHAR(64),
    signal_level VARCHAR(16),
    spot_price DOUBLE,
    flip_point DOUBLE,
    ofi DOUBLE,
    obi DOUBLE,
    vpin DOUBLE,
    details TEXT,
    PRIMARY KEY (timestamp, ticker, signal_name)
);

-- 11. 策略推荐历史表 (供回测策略绩效)
CREATE TABLE IF NOT EXISTS strategy_history (
    timestamp TIMESTAMP,
    ticker VARCHAR(16),
    strategy_name VARCHAR(64),
    action VARCHAR(16),
    confidence DOUBLE,
    spot_price DOUBLE,
    details TEXT,
    PRIMARY KEY (timestamp, ticker, strategy_name)
);
```

### 3.2 DuckDB 读写最佳实践 (Pandas 完美融合)
由于 DuckDB 的本地执行引擎可以直接解析 Python 变量中的 Pandas DataFrame，我们不需要写繁琐的 `INSERT` 循环：
```python
import duckdb
import pandas as pd

con = duckdb.connect("backend/db/storage.db")

# 将 Pandas DataFrame 一键写入 DuckDB (如果表不存在会自动创建)
def save_metrics_to_db(df: pd.DataFrame):
    con.execute("INSERT INTO micro_metrics_history SELECT * FROM df")

# 查询过去30天的数据直接返回 Pandas DataFrame
def load_historical_metrics(days=30) -> pd.DataFrame:
    query = f"SELECT * FROM micro_metrics_history WHERE timestamp >= NOW() - INTERVAL '{days} days'"
    return con.execute(query).df()
```

---

## 4. 数据分析方案 (Data Analysis)

数据分析分为三个层级：
- **微观指标层**（OFI/OBI/VPIN 实时计算与归一化）
- **期权结构层**（Local B-S Greeks 与 ATM IV 校准）
- **组合重组层**（盘后持仓回溯与交易导师点评）

### 4.1 市场微观结构公式与计算 (Corrected LaTeX)

#### 1. OFI (Order Flow Imbalance，订单流不平衡)
OFI 用来捕捉买卖双方挂单流的瞬时力量不平衡度。

买方挂单流变化定义为：
$$ \Delta W_{\text{bid}, t} = \begin{cases} V_{\text{bid}, t}, & \text{若 } P_{\text{bid}, t} > P_{\text{bid}, t-1} \\ V_{\text{bid}, t} - V_{\text{bid}, t-1}, & \text{若 } P_{\text{bid}, t} = P_{\text{bid}, t-1} \\ -V_{\text{bid}, t-1}, & \text{若 } P_{\text{bid}, t} < P_{\text{bid}, t-1} \end{cases} $$

卖方挂单流变化定义为：
$$ \Delta W_{\text{ask}, t} = \begin{cases} -V_{\text{ask}, t}, & \text{若 } P_{\text{ask}, t} > P_{\text{ask}, t-1} \\ V_{\text{ask}, t-1} - V_{\text{ask}, t}, & \text{若 } P_{\text{ask}, t} = P_{\text{ask}, t-1} \\ V_{\text{ask}, t-1}, & \text{若 } P_{\text{ask}, t} < P_{\text{ask}, t-1} \end{cases} $$

订单流不平衡量为：
$$ OFI_t = \Delta W_{\text{bid}, t} - \Delta W_{\text{ask}, t} $$

#### 2. OBI (Order Book Imbalance，买卖盘口深度不平衡)
OBI 反映了 L2 买一和卖一处的相对排队量：
$$ OBI_t = \frac{V_{\text{bid}, t} - V_{\text{ask}, t}}{V_{\text{bid}, t} + V_{\text{ask}, t}} $$

#### 3. VPIN (Volume-Synchronized Probability of Toxicity，成交量同步毒性概率)
将逐笔成交按固定成交量 $V$ 进行分桶 (Volume Buckets)。在每个分桶内，用买卖盘方向（买方主导 vs 卖方主导）将成交量拆分为 $V^{\text{buy}}$ 和 $V^{\text{sell}}$：
$$ VPIN = \frac{\sum_{\tau=1}^{N} |V^{\text{buy}}_{\tau} - V^{\text{sell}}_{\tau}|}{N \cdot V} $$

#### 4. 30天滚动历史分位数归一化 (Rolling Quantile Normalization)
为消除市场环境变迁带来的误报，我们不使用绝对数值，而是利用 DuckDB 的时序窗口计算出各指标在过去 30 天历史中的相对分位数：
```sql
-- 一行 SQL 计算出指标在过去30天中的相对分位数 (0.00 ~ 1.00)
SELECT timestamp, 
       percent_rank() OVER (ORDER BY ofi) AS ofi_percentile,
       percent_rank() OVER (ORDER BY obi) AS obi_percentile,
       percent_rank() OVER (ORDER BY vpin) AS vpin_percentile
FROM micro_metrics_history
WHERE timestamp >= NOW() - INTERVAL '30 days';
```

### 4.2 Local B-S 希腊字母与 GEX 计算
1. **Black-Scholes 模型计算局部 $\Gamma$**：
   $$ d_1 = \frac{\ln(S/K) + (r - q + \sigma^2/2)T}{\sigma\sqrt{T}}, \quad \Gamma = \frac{e^{-q T} n(d_1)}{S \sigma \sqrt{T}} $$
   其中 $n(d_1) = \frac{1}{\sqrt{2\pi}} e^{-d_1^2/2}$。
2. **0DTE 期权 IV 漂移校准 (ATM IV Shift Factor)**：
   盘中每 15 分钟采样 5 个平值 (ATM) 合约计算当前隐波平均值。计算当前相比于盘前隐波基准的偏离度：
   $$ IV\_Shift\_Factor = \frac{\sum_{j=1}^{5} \sigma^{\text{real}}_{j}}{\sum_{j=1}^{5} \sigma^{\text{pre}}_{j}} $$
   我们将全链所有行权价期权的 $IV$ 统一乘以该 Shift 因子进行修正，然后重算所有合约的 $\Gamma$ 敞口，防止中午期权隐波剧烈挤压 (Crush) 时 GEX 翻转点产生严重漂移。
3. **单合约及总 GEX 计算 (Squeezemetrics 假设)**：
   - 认购期权 (Call): $GEX_{\text{Call}, i} = OI_i \times \Gamma_i \times S^2 \times 0.5 \times 100$
   - 认沽期权 (Put): $GEX_{\text{Put}, i} = - OI_i \times \Gamma_i \times S^2 \times 0.5 \times 100$
   - 总 GEX：将全链所有合约 GEX 累加，画出相对于行权价 $K$ 的分布曲线，找到 $GEX = 0$ 的零点（即 Zero Gamma Flip Line）。

### 4.3 盘后交易组合拼装算法 (Inventory Reconciliation)
1. **多空持仓及期权腿自动拼装**：
   - 从 DuckDB 读取今日产生的所有成交记录（`get_order_fill_list.py` 输出）。
   - 我们不仅仅依靠成交发生的时间戳（如 5 秒窗口），还会**交叉检索初始持仓期初表**，以推导是“新开多腿组合”、“平仓已有组合”、“行权”还是“单腿滚动 (Roll) 展期”。
   - 将同一正股在同一时期产生的、到期日相同但方向、行权价不同的期权腿，自动组合还原为：牛市价差 (Bull Spread)、熊市价差 (Bear Spread)、跨式 (Straddle)、宽跨式 (Strangle) 或铁鹰 (Iron Condor) 组合。
2. **重现交易发生瞬间的“案发现场”与 K 线复原**：
   - **高频微观时序检索**：为每一笔成交/组合的生成，在 DuckDB 中自动检索其发生时刻前后 5 秒内的 OFI 分位数、OBI 分位数、VPIN 分位数以及 GEX 偏离度。
   - **交易期间及前后的 K 线回放**：从富途获取该交易标的在交易发生时间段内（例如交易发生瞬间的前 5 分钟到后 5 分钟，共 $[T-5\text{m}, T+5\text{m}]$ 期间）的 1 分钟/5 分钟实时 K 线数据（包含开高低收价格和成交量），作为 AI 导师评审的“历史视觉与趋势现场”，辅助判定交易时是处于趋势突破、震荡洗盘还是追高探顶。

---

## 5. 结果交付方案 (How to Deliver Results)

交付包含两个渠道：一端是极度精美的 **Web 玻璃摩登暗黑风控制台**，另一端是满足安全频率限制的 **企业微信群推送机器人**。同时支持局域网无线广播。

### 5.1 企业微信分段分流推送 (WeChat Queue Throttler)
根据你的反馈：*“不需要 3.5s 强制硬延迟，只需控制好每分钟发送上限频次即可”*。
1. **控制机制**：
   - 企业微信 API 的官方硬约束是 **每个 Webhook 机器人每分钟最多发送 20 条消息**。
   - 我们设计一个带令牌桶 (Token Bucket) 的推送异步队列 `backend/wechat_throttler.py`。
   - 允许一分钟内突发发送最多 15 条消息（预留 5 条安全冗余），一旦这一分钟发送数达到 15 条，队列自动将后续消息挂起延迟，直到下一个滑窗分钟周期的到来再秒级喷发。
2. **长消息智能分段 (Smart Segment Splitter)**：
   - 企微 Webhook 存在 **4096 字节** 单包长度硬性限制。
   - 消息切分算法：系统会自动按 Markdown 层次结构树（优先在换行符、行内分割线、或代码块边界）将大模型长文本分析切分为多个子包。若代码块（如 ````）跨包被腰斩，算法会**在第一包尾部自动闭合 ````**，并在**第二包头部自动补充 ````**，确保排版完全合规且不崩。
3. **推送故障与本地暂存队列 (WeChat Failure Retry Queue)**：
   - 遇到网络阻断、企业微信 API 关单或返回限额错码时，消息**不会被废弃**。
   - 消息流自动追加 `failed` 标签归档写入 DuckDB，后台线程自动保持 30s 的扫描轮询，连接重开后由限流器执行**自动排队重发**，同时前端发出告警日志。

### 5.2 局域网无缝共享与免密直连 (LAN Broadcast & Password-free Access)
- **免登录直连访问**：局域网内的其它设备（如您的 iPad、手机或第二台工作电脑）无需进行登录验证或其他安全阻碍措施，直接通过浏览器输入局域网地址（如 `http://192.168.x.x:5173`）即可秒级连入控制台，同步查看实时行情、期权链及多空图表，极其利于多设备并列排盘和移动端监控。

### 5.3 极致精美与高可调控 Web 控制台 (Debug-centric Web Console)
为了给你留出**最大化、最高可调控的调试空间**，Web 控台被设计为一个“全方位参数微调与诊断实验室”，绝非普通的简单展示盘。所有模拟状态被约束在**客户端纯前端实现**，保证绝对的生产安全性。

#### 1. 动态可调参数面板 (Interactive Config Center)
界面左侧或顶部设有一个半透明玻璃磨砂质感 (Glassmorphism) 的调参抽屉，支持盘中动态调整，无须重启后端：
- **IV 漂移采样频率**：滑块调节 (5分钟 ~ 60分钟)。
- **VPIN 桶成交量参数 ($V$)**：输入框输入 (如 5000 / 10000 股)，用于改变 VPIN 敏感度。
- **归一化历史范围**：滑块调节历史分位数基准的天数 (7天 ~ 90天)。
- **企微最高频次**：滑块调节 (5条/分钟 ~ 20条/分钟)。
- **LLM 核心参数**：允许切换大模型（DeepSeek V4-Pro, Gemini 3.5 Flash, GPT-4o），并可直接在线编辑**“AI 导师微调提示词 (System Prompt Appendix)”**。

#### 2. 模拟数据状态注入与双曲线对比面板 (State Injector & Dual-Curve Overlay)
- **纯客户端模拟机制**：通过在前端 UI 上提供拖动条（调节股价、ATM IV、挂单量等）和期权输入框，直接在 React 本地状态中进行指标重算和重绘。所有模拟数据绝不触发后端数据库写入或企微通道。
- **双曲线对比模式 (Overlay / Split Line)**：在 GEX 曲线图或微观指标时序图上，同时保留两条线。**实线**代表富途当前的真实 Live 数据，**虚线**代表受您当前滑动条偏置影响的模拟数据，极其直观地对比出市场剧震时的物理偏离度。

#### 3. 手动调试强启与实时可视化步进器 (Manual Action & Interactive Stepper)
提供一组“一键强启”渐变高亮调试按钮（如新闻调研、盘后复盘、企微测试推送等），对于这些耗时 30~60 秒的异步长任务，UI 提供以下深度诊断反馈：
- **实时可视化步进器 (Interactive Dynamic Stepper)**：点击强启后，展示一个发光的状态步进条。例如对于盘前调研，显示 `[1/3: Playwright 浏览器启动中... 🟢] ➔ [2/3: QQQ GEX 热力图无头截图截取中... 🟡] ➔ [3/3: Gemini-3.5-Flash 视觉计算解析中... ⚪]`。
- **实时子日志流**：在步进器下方，直观输出该步任务当前的流式文本日志，让您对后台 Playwright 的执行和 API 延迟了如指掌。

#### 4. 滚动日志终端与交互式调用探针 (Scrolling Console & Interactive Trace Modal)
- **极简滚动控制台 (Filterable Scrolling Pane)**：在控制台底部内嵌一个像终端一样的实时滚动日志框。利用 WebSocket 将后端 Python 运行日志广播至前端，并提供醒目色彩标记（如红色 ERROR, 黄色 WARN, 绿色 INFO, 灰色 DEBUG），支持文本快速搜索和日志分类过滤标签。
- **交互式调用探针 (Interactive Trace Modal)**：该终端具备高交互性。凡是涉及大模型交互（WeChat 企微推送报文、发送给 DeepSeek 的完整 Prompt、大模型回包的 Token 耗时等）或富途 API 原始结果，其日志行均可点击。点击后弹出一个华丽的高亮 JSON 模态框展示完整的原始通信报文或 API 返回的 Dataframe 解析结构，极易进行调试。

---

## 6. 数据清洗与异常数据过滤细则 (Data Cleaning & Outlier Filtering Specification)

为保障高频市场微观指标（OFI/OBI/VPIN）与期权物理风险模型（GEX）的计算极度纯净且免受脏数据污染，系统数据网关（`backend/futu_manager.py` 与各 Handler）将强制执行以下五大层级的**数据清洗与异常过滤规则 (Data Cleaning Pipeline)**：

```mermaid
graph TD
    Raw[Futu 原始 DataFrame / 字典流] --> C1[1. 结构与主键清洗: 正则解析 K / 去重]
    C1 --> C2[2. 极值与熔断清洗: 过滤 iv<=0, Spot 偏离>5%]
    C2 --> C3[3. 逐笔 Ticker 清洗: 过滤 碎股/LATE 迟报交易]
    C3 --> C4[4. L2 摆盘清洗: 检查 Ask1 <= Bid1 交叉盘口]
    C4 --> C5[5. 幂等交易同步: upsert 订单/成交去重]
    C5 --> Fine[高质量、干净计算底料 -> OFI/OBI/VPIN/GEX 计算]
```

### 6.1 结构与期权信息提取清洗 (Structure & Striking Key Extraction)
- **问题定义**：`get_option_zero_dte_contract` 返回的期权合约信息极度缺失 `strike_price` 和 `strike_date` 基础物理列，且 `option` 格式可能带有不规则的前缀或空白符。
- **清洗算法**：
  1. **代码净化**：对 `option` 字段执行强去空格和转换为大写：`row['option'] = str(row['option']).strip().upper()`。
  2. **正则安全解析**：采用严格正则表达式提取行权价格。如果解析失败（正则不匹配），将该行移入本地 `error_logs` 并直接丢弃，不计入 GEX 分布曲线。
     ```python
     # QQQ 0DTE 正则解析器
     # 提取看涨/看跌 [C/P] 之后的数字并除以 1000.0
     match = re.search(r"US\.QQQ\d{6}([CP])(\d+)$", option_code)
     if not match:
         return None  # 解析异常直接过滤丢弃
     option_type = "CALL" if match.group(1) == "C" else "PUT"
     strike_price = float(match.group(2)) / 1000.0
     ```

### 6.2 希腊字母与隐波极值清洗 (Greeks & IV Outlier Clipping)
- **问题定义**：由于开盘竞价期（09:30-09:35）或宽基指数期权在出现闪崩、剧烈波动（如非农数据公布）时，做市商报价可能会发生暂时的“撤单真空”，导致富途返回的隐含波动率 $IV = 0.0$ 或 Greeks 出现极度扭曲（例如 $\Gamma > 10.0$，实际上 0DTE 权利金已被挤压到归零边缘）。
- **清洗算法**：
  1. **隐波失效丢弃**：凡是检测到 $IV \le 0.01\%$ 或 $IV \ge 500.0\%$ 的期权合约，判定为“做市商非理性真空档位”，**直接丢弃**其对应的行权价，不予计算 GEX 敞口，防止 GEX 极值暴涨造成零点（G-Spot）物理漂移。
  2. **未平仓量 $OI$ 校验**：凡是 $OI \le 0$ 且日内累计 $Volume \le 0$ 的冷门/深度虚值期权合约，视为“无量死合约”，直接在 Dataframe 阶段执行 `df.drop()`，不传递给本地 B-S 引擎计算。
  3. **Gamma 极小值剃刀**：对于 Delta 极其靠近边界的期权合约（如 Delta $< 0.01$ 或 Delta $> 0.99$），其 Gamma 往往极度微小（$\Gamma < 10^{-5}$），但由于历史上累积的 $OI$ 极为庞大，容易累积形成计算噪点。系统会自动将 Delta 处于 $[0.0, 0.02)$ 和 $[0.98, 1.0]$ 区间的合约的 Gamma 强制重置（Clipping）为 `0.0`，从源头上剔除两端毛刺。

### 6.3 逐笔成交 (Ticker) 机构级噪声过滤 (Microstructure Ticker Shaving)
- **问题定义**：交易所成交的逐笔数据包含大量的微观噪声。碎股交易 (Odd Lots) 代表散户非正规渠道撮合，价格经常严重偏离；迟报交易 (Late Trades) 代表早先成交但被延迟上报的块，若直接计入当前时间戳 $T$，会使 OFI 出现时序污染和 VPIN 桶容量溢出。
- **清洗算法**：
  - 在 `TickerHandlerBase` 的 `process_ticker` 逻辑中，强过滤其 `type` (成交细分类型) 属性：
    - **Odd Lot (碎股) 过滤**：如果 `row['type'] == 'ODD_LOT'`，直接从时序 DataFrame 中**彻底滤除**。
    - **Late Report (迟报) 过滤**：如果 `row['type']` 包含 `'LATE'`、`'LATE_SOLD'`、`'REOP'`（重开盘延迟报单），系统会**自动舍弃**这笔成交，不允许其对当前的 OFI / CVD 产生扭曲，但会记录该笔成交的大小到专门的“盘后块交易分析”队列中。
    - **Neutral (中性暗盘) 分流**：如果 `row['ticker_direction'] == 'NEUTRAL'`，表明其是在 Bid/Ask 中间成交或属于交叉大宗交易。系统清洗时**不会将其计入 OFI**，但是在 **VPIN 桶的计算中会将其平分**，即设置 $V^{\text{buy}} = Volume / 2$ 且 $V^{\text{sell}} = Volume / 2$，以此来吸收和保留其巨大的交易量体，防止 VPIN 容量桶缺失。

### 6.4 买卖盘深度 L2 交叉锁单清洗 (Order Book Crossed-Locks Handling)
- **问题定义**：在毫秒级推送下，可能会出现卖一价小于等于买一价（$Ask_1 \le Bid_1$）的“ Crossed Book / Locked Book ”极端瞬态（通常发生于超高频抢单锁价或极快行情下）。如果直接将该原始数据输入到 OBI 公式，会导致价差为负甚至分母为零，引发程序报错崩溃。
- **清洗算法**：
  1. **盘口合理性自检**：在 `OrderBookHandlerBase` 回调接收到字典时，首先执行判断 `if ask_list[0][0] <= bid_list[0][0]`。
  2. **降级或丢弃**：如果盘口交叉，系统判定本帧摆盘处于“不可靠的瞬态锁定中”，**直接丢弃这一帧**，不计算其 OFI 挂单流以及 OBI 挂单不平衡度，确保入库的 micro_metrics 数据绝无负价差或非理性偏离值。

### 6.5 账户交易幂等与一致性对齐 (Account Reconciliation & Idempotence)
- **问题定义**：高频行情订阅可能发生偶发性网络抖动，导致 Futu 重新连接并重新触发 `TradeDealHandlerBase` 成交推送，产生同一笔交易被重复写入 DuckDB `position_inventory` 的情况。
- **清洗算法**：
  1. **唯一联合主键约束**：DuckDB 持仓表以 `(acc_id, code)` 作为复合联合主键，成交表以 `deal_id` / `fill_id` 作为唯一主键。
  2. **强制 UPSERT 幂等写入**：底层不使用简单的 `INSERT`，而是采用 `INSERT OR REPLACE` 或 `UPSERT` 语法，确保对于已存在的成交单，只更新其时间戳或最终成交均价，**物理上杜绝双重计数**，保障持仓和 Greeks 敞口完美精确。

---

## 7. 系统验证与测试方案 (System Verification & Testing)

### 7.1 单元测试与物理一致性验证
- **测试期权模型与物理参数对齐**：
  编写 `tests/test_gex.py`，用一组已知的期权 IV 和行权价，与标准期权计算器的 Greeks 进行对齐，确保本地计算浮点偏差 $< 10^{-6}$。
- **测试微信频次限制与长消息分割**：
  编写 `tests/test_wechat.py`，传入一个长达 8000 字节的 Markdown 段落，并在一秒内连续调用发送 30 次。验证：
  - 消息被成功分段，且 ```` 标签正确闭合。
  - 发送频率严格遵守每分钟 15 条以内，没有被企业微信服务端拒绝（错误码 `40058` 或 `40014`）。

### 7.2 手动与控制台 Debug 验证
1. **控制台日志联调**：
   在 OpenD 断开或重连时，检查控制台日志视窗的 `[Futu Sockets]` 标签页是否能够高亮显示重连日志。
2. **模拟数据注入验证**：
   在控制台的“状态注入面板”里填入以下数据：
   ```json
   {
     "code": "US.QQQ260702C450000",
     "qty": 5,
     "cost_price": 4.25,
     "trd_side": "BUY"
   }
   ```
   点击注入后，确认：
   - DuckDB `position_inventory` 表内即时写入该条持仓。
   - 控制台主图表盘的 Portfolio Delta/Gamma 整体敞口柱状图即时联动。
   - 微信队列成功在 1 分钟内推送由于持仓变动引发的加速 1m 轮询报告。
3. **盘后操作导师打分验证**：
   在控制台手动动作区的 `[强启盘后复盘]`，传入本地 `test_preview.csv`，校验 DeepSeek 生成的 Markdown 点评是否具备高级期权专家的深度，且完美重现了每个成交点的 OFI 和 GEX 偏离环境。

---

## 8. 富途 API DataFrame 字段处理细则 (Exhaustive API DataFrame & Field Analysis)

为保证代码绝对严谨，本节针对系统中调用的所有富途 API 以及回调推送返回的 DataFrame 实施“逐字段、逐类型、逐分析、逐舍弃”的彻底透视，杜绝暗猜和盲目修改。

### 8.1 `get_option_zero_dte_screener` (末日期权标的筛选)
- **获取对象**：启动时对 `US.QQQ` 所在行进行筛选，提取核心 0DTE 链标识及当天隐含波动率基准。
- **返回结构**：`item_list` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `owner` | `str` | 标的资产代码 | 提取 `'US.QQQ'`。 | 校验过滤基准。 | **保留**（Key 校验） |
| `name` | `str` | 标的证券名称 | 提取用于 Web UI 首端标头渲染。 | 仅界面展示，无算法价值。 | **保留**（UI 展示） |
| `price` | `float` | 标的现货最新价格 | 读取为实数值，代表现价 $S$。 | 充当 BS 及 GEX 公式中的 spot 现价基准。| **保留**（核心参量） |
| `change_ratio` | `float` | 标的价格当日涨跌幅 | 直接读取（不含 `%`）。 | 仅展示 QQQ 日内偏离。 | **舍弃**（不入库/不计算） |
| `market_cap` | `float` | 标的总市值 | 原始数值。 | ETF 标的市值在期权对冲中无计算意义。 | **舍弃** |
| `hv` | `float` | 标的历史波动率 | 百分比数值。 | 算法中直接采用实时 IV，HV 在对冲中无直接价值。 | **舍弃** |
| `volume` | `int` | 全市场该标的期权日内总成交量 | 整型数值。 | 用于判定今天 0DTE 期权市场的交投火热度。 | **保留**（LLM 输入） |
| `open_interest` | `int` | 全市场该标的期权总持仓量 | 整型数值。 | 了解整体做市商潜在对冲压力的总水位。 | **保留**（LLM 输入） |
| `last_trading_time` | `int` | 上次交易时间戳 | Unix 时间戳。 | 仅用于验证推送链路是否发生数据断流延迟。 | **舍弃** |
| `earnings_timestamp`| `int` | 财报公布时间戳 | Unix 时间戳。 | QQQ 作为宽基 ETF 无个股财报事件，无价值。 | **舍弃** |
| `earnings_time` | `str` | 财报公布时间文本 | 字符串。 | QQQ 无个股财报事件。 | **舍弃** |
| `earnings_pub_type` | `str` | 财报公布类型 | 字符串。 | QQQ 无个股财报事件。 | **舍弃** |
| `chain_info` | `dict` | **末日期权链最核心结构体** | 提取该 dict 缓存于内存，充当 contract 查询参数。| 内含：`strike_date_timestamp` (行权日戳), `product_code` (产品标识)。| **保留**（Bootstrap 核心） |

---

### 8.2 `get_option_zero_dte_contract` (末日期权合约列表)
- **获取对象**：每 10 秒高频轮询的 QQQ 0DTE 全合约实时链数据。
- **返回结构**：`data` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `option` | `str` | 期权合约唯一代码 | 关键主键。通过 `[CP](\d+)$` 正则解析提取行权价 $K$。 | 合约在 DuckDB 中的主键；用于对齐 Call/Put $K$。| **保留**（核心解析键） |
| `name` | `str` | 期权合约名称描述 | 文本描述，如 `'QQQ 260626 C450'`。 | 格式冗余。 | **舍弃**（不入库，code 完全可替代） |
| `option_type` | `str` | 期权方向类型 | 取值：`'CALL'` / `'PUT'`。 | 确定 GEX 符号：Call 乘 `0.5`, Put 乘 `-0.5`。| **保留**（正负向矢量标） |
| `option_price` | `float` | 期权实时最新权利金价格 | 实数值（代表 Mid/Last）。 | 用于计算持仓的市场价值 (Mark-to-Market PnL)。 | **保留**（持仓盯市） |
| `change_ratio` | `float` | 该权利金今日变动率 | 百分比实数。 | 单腿权利金波幅在 GEX 矢量累加中无意义。 | **舍弃** |
| `volume` | `int` | 该期权合约单日成交张数 | 整型数值。 | 日内大成交 Strikes 分析，寻找异常资金抢筹点。| **保留**（成交不平衡度分析） |
| `open_interest` | `int` | 该期权合约未平仓持仓量 | 整型数值，即 $OI_i$。 | **做市商 GEX 权重的直接乘数**，不可或缺。 | **保留**（GEX 核心权重） |
| `iv` | `float` | 该期权当前隐含波动率 | 实数（单位：`%`）。 | 传入本地 B-S Greeks 引擎计算其精确 $\Gamma_i$。 | **保留**（IV 漂移与 B-S 输入） |
| `delta` | `float` | 期权 Delta 希腊字母 | 范围：$[-1.0, 1.0]$。 | 用于多腿组合拼装后的 Portfolio 净 Delta 风险测算。| **保留**（持仓风险对冲值）|
| `gamma` | `float` | 期权 Gamma 希腊字母 | 正实数，即 $\Gamma_i$。 | **GEX 测算最核心物理量**（可与本地 B-S 算值交叉校验）。| **保留**（GEX 测算底值）|
| `vega` / `theta` / `rho` | `float` | 其它希腊风险度量 | 实数。 | θ 用于衡量 0DTE 尾盘时间加速流逝风险。 | **保留**（Theta 尾盘风险监控） |
| `buy_break_even_point`| `float`| 买方盈亏平衡点价格 | 实数。 | 多用于散户单腿展示，GEX 物理模型不涉及。 | **舍弃** |
| `buy_to_bep` | `float` | 距盈亏平衡点的距离百分比 | 实数。 | GEX 对冲模型不涉及。 | **舍弃** |
| `buy_profit_probability`| `float`| 买方获利统计学概率 | 实数百分比。 | 由富途服务端计算，对量化 GEX 结构无对冲价值。| **舍弃** |
| `sell_profit_probability`| `float`| 卖方获利统计学概率 | 实数百分比。 | 同上。 | **舍弃** |

---

### 8.3 `SubType.QUOTE` (基础行情实时报价推送)
- **获取对象**：QQQ 正股实时现价、日内高低、成交。
- **返回结构**：`data_frame` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `code` | `str` | 证券唯一代码 | `'US.QQQ'`。 | 路由器分发标识。 | **保留**（路由器 Key） |
| `data_date` | `str` | 行情生成的日期 | `'yyyy-MM-dd'` 字符串。 | 拼接完整时间戳。 | **保留**（存入 DuckDB 标志） |
| `data_time` | `str` | 行情生成的精确时间 | `'HH:mm:ss.SSS'`。 | 拼接完整时间戳。 | **保留**（高频时序索引） |
| `last_price` | `float` | QQQ 实时现货交易最新价 | 浮点数，即现价 $S$。 | 实时重算 ATM 期权差值，画出全链 GEX 变动实线。| **保留**（实时 Spot S 参数） |
| `open_price` | `float` | 今日开盘价 | 浮点数。 | 用于计算日内现货价格的开盘回归度。 | **保留**（日内趋势研判） |
| `high_price` | `float` | 今日最高价 | 浮点数。 | 定位现货是否在 GEX 关键阻力能级（GEX peak）发生遇阻。| **保留**（能级突破分析） |
| `low_price` | `float` | 今日最低价 | 浮点数。 | 定位现货是否在 Zero Gamma Flip Line 处获得强支撑。| **保留**（能级支撑分析） |
| `prev_close_price` | `float` | 昨收价 | 浮点数。 | 计算跳空缺口。 | **保留**（盘前跳空分析） |
| `volume` | `int` | 今日累计成交量（股） | 累计整型数。 | 变动做差：$\text{Vol}_t - \text{Vol}_{t-1}$ 得到该推送区间真实成交。| **保留**（成交活跃度特征） |
| `turnover` | `float` | 今日累计成交额（元/美元）| 累计浮点数。 | 分段相减求增量，但可通过 price * vol 近似替代。 | **舍弃** |
| `turnover_rate` | `float` | 今日换手率 | 实数百分比。 | ETF 标的换手率对日内 Greeks 对冲无物理约束。| **舍弃** |
| `amplitude` | `float` | 今日波幅 | 实数百分比。 | 无直接物理算法价值。 | **舍弃** |
| `suspension` | `bool` | 是否停牌 | 布尔值。 | 日内闪崩/停牌极端异常保护触发器。 | **保留**（极端风控熔断） |
| `price_spread` | `float` | 最小报价价差 | 浮点数。 | 美股宽基价差极小且稳定，无计算价值。 | **舍弃** |
| `dark_status` | `str` | 暗盘状态 | 字符串。 | QQQ 日内美股主盘无港股暗盘状态。 | **舍弃** |

---

### 8.4 `SubType.ORDER_BOOK` (L2 摆盘/四十档深度推送)
- **获取对象**：买卖最多四十档高频排队挂单（根据用户的高级权限，支持返回最多 40 档深度报价）。
- **返回结构**：字典包含 `'Ask'` 升序列表、`'Bid'` 降序列表，其长度最高可达 40，列表项为元组 `(Price, Volume, Order_Count)`

| 元组内索引 | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `0: Price` | `float` | 各档位挂单申报价 | 直接读取浮点数。 | 计算买卖四十档的价格偏离度，以及合并展示水平盘口阻力。| **保留**（水平多空分布图轴） |
| `1: Volume` | `int` | 该价格对应的累计挂单量 | 直接读取整型股数，即 $V_{\text{bid}, i}$ / $V_{\text{ask}, i}$。| **计算 OBI 的唯一源数据**：通过第一档、前五档、前二十档及前四十档累计量，进行分层、深度不平衡比算。| **保留**（OBI 计算核心） |
| `2: Order_Count` | `int` | 该档位正在排队的独立订单数 | 整型单数。 | 平均单笔委托量 (Average Order Size) 识别，看是否机构大单在排队。| **保留**（机构大单痕迹识别） |

---

### 8.5 `SubType.TICKER` (实时逐笔成交推送)
- **获取对象**：全市场每一笔成交明细。
- **返回结构**：`data` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `code` | `str` | 证券唯一代码 | `'US.QQQ'`。 | 路由器 Key。 | **保留**（路由器 Key） |
| `sequence` | `int` | 今日逐笔唯一自增 ID | 整型递增序号。 | 用于 DuckDB 主键，对齐乱序推送并去重。 | **保留**（防重去重/严格排序） |
| `time` | `str` | 交易发生的精确时间 | `'yyyy-MM-dd HH:mm:ss.SSS'`。| 时序表关键时间轴。 | **保留**（DuckDB 核心时序键）|
| `price` | `float` | 这一笔成交的执行价格 | 浮点数。 | 用于计算 VPIN 桶价格变动符号，以及区间 VWAP。| **保留**（高频微观变幅） |
| `volume` | `int` | 这一笔成交的成交股数 | 整型。 | 充当 **VPIN 桶的累加权重**；OFI 瞬时能量乘数。 | **保留**（微观结构主变量） |
| `turnover` | `float` | 这一笔成交的金额 | 浮点数. | 等于 `price * volume`，纯粹派生列。 | **舍弃**（减少 30% 传输字节） |
| `ticker_direction`| `str` | 这一笔成交的主动方向 | 取值：`"BUY"` / `"SELL"` / `"NEUTRAL"`。| **OFI/CVD 的基石**。BUY 表示买方主动吃单；SELL 表示卖方主动砸单。| **保留**（资金多空倾角） |
| `type` | `str` | 成交细分类型标识 | 字符串。 | 过滤掉 ODD_LOT (碎股交易) 或 LATE (迟报交易)，防止其扭曲 VPIN。| **保留**（机构级过滤清洗） |
| `push_data_type` | `str` | 数据推送状态类型 | 字符串。 | 过滤掉历史对齐数据，保证实时 OFI 的纯净度。 | **保留**（补漏逻辑过滤键） |

---

### 8.6 `TradeDealHandlerBase` (成交推送回调)与持仓对齐 DataFrame
- **获取对象**：日内发生交易时的实时增量成交推送，以及初始化时的 `position_list_query` 静态表。
- **返回结构**：`data` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `acc_id` | `str` | 关联交易账户 ID | 字符串。 | DuckDB 持仓表主键分发，实现多账户隔离。 | **保留**（多账户主键） |
| `code` | `str` | 期权合约或正股代码 | `'US.QQQ260626C450000'`等。| 与持仓表、0DTE 缓存进行外键对齐。 | **保留**（账户资产主键） |
| `qty` / `dealt_qty`| `int` | 持仓股数 / 刚成交股数 | 带符号或无符号整型。 | 增量计算：`trd_side` 为 BUY 累加 `qty`，SELL 则扣减 `qty`。| **保留**（仓位 Greeks 重算权重）|
| `cost_price` / `dealt_price` | `float` | 持仓成本价 / 本次成交均价| 浮点数。 | 计入 DuckDB 的 `position_inventory` 表，计算浮动盈亏。| **保留**（PnL 计算） |
| `trd_side` | `str` | 交易方向 | `"BUY"`（买） / `"SELL"`（卖）。| 决定加仓还是减仓（平仓/开仓的方向对消）。 | **保留**（方向算子） |
| `order_id` / `deal_id` | `str` | 订单/成交唯一标识号 | 字符串。 | 用于数据库插入时的幂等去重 (UPSERT check)。 | **保留**（去重主键） |
| `dealt_time` | `str` | 成交时间戳 | 字符串。 | 锁定该持仓增量变更发生的精确时刻。 | **保留**（时序对齐键） |
| `can_sell_qty` | `int` | 当前账户可卖数量 | 整型。 | 属于交易权限状态，GEX 物理敞口与风险计算不涉及。 | **舍弃** |
| `realized_pnl` | `float` | 今日已实现盈亏 | 浮点数。 | 财务静态统计值，不影响日内 Gamma 变化。 | **舍弃** |

---

### 8.7 `get_history_kline` (历史/实时 K 线回放获取)
- **获取对象**：盘后 AI 复盘时，用于重现成交时间戳前后的 K 线（共 $[T-5\text{m}, T+5\text{m}]$ 的 1 分钟/5 分钟 K 线数据）。
- **返回结构**：`data` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `code` | `str` | 证券代码 | `'US.QQQ'`。 | 路由器分发键。 | **保留** |
| `time_key` | `str` | 该 K 线柱的开始时间戳 | `'yyyy-MM-dd HH:mm:ss'`。| 锁定与交易发生时间戳 $T$ 的差值（前向/后向偏移）。 | **保留**（时间差值对齐） |
| `open` | `float` | K 线开盘价 | 浮点数。 | 提供 AI 导师视觉场景判断（价格高开/低开低走）。 | **保留**（AI 趋势研判） |
| `close` | `float` | K 线收盘价 | 浮点数。 | 判断 K 线阴阳（K 线实体大小），衡量趋势延续度。 | **保留**（AI 趋势研判） |
| `high` | `float` | K 线最高价 | 浮点数。 | 研判上影线长度（上方抛压大还是突破虚晃）。 | **保留**（AI 趋势研判） |
| `low` | `float` | K 线最低价 | 浮点数。 | 研判下影线长度（下方做市商支撑买盘强弱）。 | **保留**（AI 趋势研判） |
| `volume` | `int` | 该 K 线周期内的总成交量 | 整型。 | 用于计算成交量不平衡和量价配合状况。 | **保留**（AI 量价配合分析） |
| `turnover` | `float` | 该 K 线周期内总成交额 | 浮点数。 | 属于冗余金融汇总项。 | **舍弃** |
| `pe_ratio` / `turnover_rate` | `float` | 估值与换手率指标 | 浮点数。 | K 线片段中换手和市盈率对 AI 点评交易时机无参考价值。 | **舍弃** |

---

### 8.8 `get_option_chain` (获取期权链)
- **获取对象**：每日盘前（如 09:20）一次性获取 QQQ 的全链期权基本合约信息，用于建立本地合约主档字典，并筛选出所有到期日列表。
- **返回结构**：`data` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `code` | `str` | 期权合约唯一代码 | 字符串，如 `'US.QQQ260626C450000'`。| 建立本地合约字典的唯一 Key 主键。 | **保留**（主键） |
| `name` | `str` | 期权合约名称描述 | 字符串。 | 格式冗余。 | **舍弃**（不入库，code 完全可替代） |
| `lot_size` | `int` | 单张期权合约对应的股数 | 通常为 100 股。 | 用于计算 Greeks 的名义美元敞口（不入库，默认用常数 100.0）。| **舍弃**（减少传输和冗余） |
| `strike_price` | `float` | 期权行权价格 | 浮点数，如 `450.00`。 | 作为 Gamma、Vanna 和 Delta 风险分布曲线的横轴价格坐标。| **保留**（横坐标轴） |
| `option_type` | `str` | 看涨/看跌方向 | `'CALL'` / `'PUT'`。 | 确定单合约是 Call 还是 Put。 | **保留**（合约分类标） |
| `strike_date` | `str` | 期权到期日期文本 | `'yyyy-MM-dd'` 字符串。 | 过滤出属于 0DTE (当天到期) 的目标期权合约。 | **保留**（0DTE 筛选过滤键） |
| `owner` | `str` | 标的正股代码 | `'US.QQQ'`。 | 验证过滤期权链，锁定仅分析 QQQ 相关资产。 | **保留**（标的匹配） |

---

### 8.9 `get_market_snapshot` (获取市场快照)
- **获取对象**：每日开盘前（09:20）及盘中大报告触发时，批量获取 QQQ 全链期权静态快照，重点是获取未平仓合约量 (Open Interest) 以计算 GEX 分布权重。
- **返回结构**：`data` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `code` | `str` | 期权合约代码 | `'US.QQQ260626C450000'`等。| 与期权链主表及本地 0DTE 缓存进行外键对齐。 | **保留**（外键关联键） |
| `update_time` | `str` | 静态数据更新时间 | `'yyyy-MM-dd HH:mm:ss'`。| 验证快照是否属于今日开盘前的最新更新。 | **保留**（时效性校验） |
| `last_price` | `float` | 期权最新权利金结算现价 | 浮点数。 | 用于计算名义价值、持仓市值。 | **保留**（开盘前估值基准） |
| `open_interest` | `int` | 期权未平仓合约持仓量 | 整数数值（即 $OI_i$）。 | **GEX 计算中的绝对核心权重参量**，直接决定做市商敞口大小。| **保留**（GEX 测算最核心列）|
| `volume` | `int` | 当日累计成交量 | 整型。 | 静态快照的 volume 无法体现日内高频变动。 | **舍弃** |
| `implied_volatility`| `float`| 快照期权隐含波动率 | 浮点数百分比（不含 `%`）。| 充当开盘前计算的 Greeks 的基准 $\sigma^{\text{pre}}_i$。| **保留**（Greeks 计算初值） |
| `delta` / `gamma` / `vega` / `theta` / `rho` | `float` | 各项希腊风险字母 | 浮点数。 | 由富途服务端计算的参考值，盘中将由本地引擎实时重算。| **保留**（盘前基准校准） |

---

### 8.10 `TradeOrderHandlerBase` (订单推送回调) 与 `get_order_list` (获取今日订单)
- **获取对象**：实时捕获用户申报委托的生命周期（已提交、已报、部分成交、全部成交、已撤单等），并对交易动作进行即时诊断。
- **返回结构**：`data` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `acc_id` | `str` | 关联交易账户 ID | 字符串。 | 确保多账户场景下的数据隔离。 | **保留**（多账户分区） |
| `order_id` | `str` | 订单唯一委托号 | 字符串。 | 订单唯一主键。用于与成交记录 (Deal) 进行外键关联。| **保留**（订单主键键） |
| `code` | `str` | 合约或证券代码 | `'US.QQQ260626C450000'`。 | 标识具体交易的资产或期权腿。 | **保留**（合约外键） |
| `order_status` | `str` | 订单最新状态 | 如 `'FILLED'`、`'CANCELLED'`。| 当状态变为 `'FILLED'` 时，立刻触发本地持仓和 GEX 重算。| **保留**（事件状态状态机） |
| `trd_side` | `str` | 买卖动作方向 | `"BUY"` (买入开/平) / `"SELL"`。| 判定多空，作为增量或减量持仓的操作算子。 | **保留**（方向算子） |
| `price` | `float` | 委托单限价价格 | 浮点数。 | 用户的委托期望价格，用于行为分析。 | **保留**（限价参考值） |
| `qty` | `int` | 委托单申报数量 | 整型。 | 用户的委托开仓规模（张数/股数）。 | **保留**（预期交易体量） |
| `dealt_qty` | `int` | 已成交数量 | 整型。 | 辅助订单监控进度，防范由于部分成交带来的敞口错位。| **保留**（成交进度条） |
| `dealt_avg_price`| `float`| 订单整体成交均价 | 浮点数。 | 确定该委托的综合实际成交价格。 | **保留**（持仓实际盈亏基准）|
| `create_time` | `str` | 订单创建精确时间 | `'yyyy-MM-dd HH:mm:ss'`。| 标记交易行为生成的开始，用作分析用户的心态和响应时间。| **保留**（交易心理分析） |
| `status_desc` | `str` | 订单状态描述文本 | 字符串。 | 仅仅在控制台终端、界面和微信推送里显示错误或详细状态。| **保留**（界面调试与辅助排错）|
| `can_cancel` | `bool` | 该委托单是否能执行撤单 | 布尔值。 | 属后台撤单控制逻辑，无物理和量化算法价值。 | **舍弃** |

---

### 8.11 `get_order_fill_list` (获取成交历史明细)
- **获取对象**：拉取日内发生的明细成交单。
- **返回结构**：`data` (Pandas DataFrame)

| 字段名称 (Column) | 字段类型 (Type) | 作用描述 (Purpose) | 提取与处理逻辑 (Handling) | 算法分析价值 (Analytics) | 是否舍弃 (Discard?) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `fill_id` / `deal_id` | `str` | 这一笔成交的唯一编号 | 字符串。 | 成交数据在 DuckDB 中的唯一去重主键，防止重复统计。 | **保留**（去重主键） |
| `order_id` | `str` | 关联母订单委托号 | 字符串。 | 用于将多笔分批成交（多笔 fill 凑足一笔 qty）融融合为单一订单。| **保留**（委托聚合关联键） |
| `code` | `str` | 成交标的合约代码 | `'US.QQQ260626C450000'`等。| 合约主码，提取并解析其行权价、到期日、看涨/看跌方向。| **保留**（多腿拼装基础） |
| `qty` | `int` | 这一笔成交成交数量 | 整型。 | 极其重要。用于多期权腿之间名义规模配比（如 $1:1$ 拼装 Spread）。| **保留**（组合比例校验） |
| `price` | `float` | 这一笔成交的成交执行价 | 浮点数。 | 计算该腿成交的净金流支出/流入，测算整个期权组合的权利金损益。| **保留**（财务计算） |
| `trd_side` | `str` | 交易动作方向 | `"BUY"`（买入） / `"SELL"`（卖出）。| 确定本成交腿是开多（买开）、开空（卖开）还是平仓。| **保留**（多空组合配对） |
| `create_time` | `str` | 该笔成交在清算所生成的时间 | `'yyyy-MM-dd HH:mm:ss'`。| **案发现场复原的时间锚点**：系统以该时间 $T$ 为中心，检索前后 5s 的不平衡度及前后 5m 的 K 线。| **保留**（时间检索锚点） |
| `counterpart_name`| `str` | 交易对手清算名称 | 字符串。 | 底层后台清算名称，对 GEX 和 AI 量化分析无用。 | **舍弃** |

---

### 8.12 字段舍弃优化策略 (Resource Efficiency Policy)
1. **网络传输优化**：富途 OpenD 默认回调会携带极为庞大的派生列（如已实现盈亏、换手率、市盈率、财报事件文本）。后端通过过滤并仅对表格特定子集进行序列化成 JSON，**能直接节省 40% 的网络带宽占用**，避免控制台 WebSocket 在高频行情下发生严重的渲染卡顿和积压。
2. **DuckDB 时序表轻量化**：对于高频写入的 `micro_metrics_history` 表，后端在入库前执行严格的 Data Shaving（剃刀），仅保留主时序键、标的代码、以及 OFI/OBI/VPIN/IV_Shift 计算完的实数值。类似 `turnover` 等乘积列一律不予存盘，**在 30 天超长时序窗口下，能直接减缓 storage.db 的文件膨胀达 50% 以上**。
