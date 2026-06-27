# QQQ 期权 Gamma 敞口与市场微观结构实时追踪系统实施计划 (Revised)

本项目致力于构建一个高颜值的多维量化控制台，专门追踪 **QQQ 0DTE 及当周期权**。系统通过 **富途 OpenAPI (FutuAPI)** 获取实时高频盘口与期权链，本地运行精确的微观结构和 Gamma 敞口算法，并配合双通道 **LLM 决策中枢 (DeepSeek + Gemini)** 以及 **企业微信群机器人** 实现盘前深度研判、盘中动态频率报告、实盘持仓风险诊断、以及盘后组合策略自动重构与 AI 导师复盘打分。

---

# 运行时与连接故障诊断与修复计划 (重要更新)

在对当前系统的代码进行全面静态分析和仿真运行排查后，我们发现了两处致命的“物理断路”和“协议冲突”问题。这导致系统在之前的运行中，即使富途 OpenD 能够连接，前端也无法展示任何动态行情数据，并可能引起崩溃。

## 发现的致命问题 (Critical Flaws)

### 1. 物理断路：5 大事件处理器（Handlers）自始至终未被实例化与注册
在 [futu_manager.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/futu_manager.py) 中，定义了 5 大核心富途行情与交易回调句柄属性（`quote_handler`, `book_handler`, `ticker_handler`, `trade_order_handler`, `trade_deal_handler`），默认均为 `None`。它们在底层 TCP 套接字建立成功后（`_connect_loop`）会被注册到富途 SDK 的物理 Context 中：
- `self.quote_ctx.set_handler(self.quote_handler)` 等

然而，**整个后端项目中没有任何地方实例化过这些 Handlers 并不曾将它们绑定给 `futu_manager`！**
这导致富途 OpenD 虽然 TCP 连通（发光灯显示“在线”），但没有接收、清洗和处理任何高频推送数据（Quote, OrderBook, Ticker），也未向 DuckDB 写入，更未向前端广播。

### 2. 物理冲突：WebSocket 接口规范不合与异步-多线程不兼容
- **路由错配崩溃**：前端 [App.tsx](file:///d:/kc/Desktop/OrderFlowTrade/frontend/src/App.tsx) 写死连接 `ws://localhost:8000/ws`，但后端 [main.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/main.py) 却只声明了 `@app.websocket("/ws/metrics")`。这导致前端长连接落入挂载于 `/` 的 `StaticFiles`。Starlette 的 StaticFiles 试图处理此连接，但内部抛出 `assert scope["type"] == "http"` 断言错误直接导致 ASGI 服务器发生异常崩溃并中断连入。
- **异步-线程冲突**：全套 handlers（如 [quote_handler.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/handlers/quote_handler.py), [book_handler.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/handlers/book_handler.py) 等）在接收到富途 OpenD 物理推送时，都是在其后台物理线程（同步上下文）中同步调用 `self.ws.broadcast(payload)` 进行分发。然而，后端 [main.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/main.py) 的 WebSocket `ConnectionManager` (即 `ws_manager`) 却只提供了一个**异步**方法 `async def broadcast_json(self, data: dict)`。
  - 名字不匹配： handlers 寻找 `.broadcast(...)` 而 `ws_manager` 只有 `.broadcast_json(...)`。这会导致物理触发 `AttributeError` 崩溃。
  - 同步/异步冲突：在非异步的富途物理回调线程中无法直接 await 异步函数，强行在 asyncio 运行环外触发异步广播会由于无法获取事件循环而彻底报错。

---

## 解决方案与 Proposed Changes

为了以最高工程规范和最健壮的方式解决上述两个断路问题，我们提议执行以下精准重构：

### 1. 升级后端 `ConnectionManager` 增加线程安全的同步中继器
在 [main.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/main.py) 的 `ConnectionManager` 类中，新增一个同步、线程安全的 `broadcast(self, data: dict)` 包装方法：
```python
    def broadcast(self, data: dict):
        """
        提供给同步/多线程物理回调线程（如富途 API 后台线程）的安全同步广播入口。
        通过主事件循环的 run_coroutine_threadsafe 线程安全地转发回主 asyncio 线程，杜绝多线程冲突。
        """
        if not self.active_connections:
            return
        if self.loop and self.loop.is_running():
            import asyncio
            asyncio.run_coroutine_threadsafe(self.broadcast_json(data), self.loop)
        else:
            logger.warning("[WS] [WARN] 主 asyncio 事件循环未就绪，消息已静默丢弃。")
```
在 `startup_event()` 中，保存主事件循环到 `ws_manager.loop`：
```python
    ws_manager.loop = asyncio.get_running_loop()
```

### 2. 在 `startup_event()` 钩子中一键组装和实例化 Handlers 并绑定
在 [main.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/main.py) 启动钩子中：
- 导入：`from backend.handlers import QuoteHandler, BookHandler, TickerHandler, TradeDealHandler, TradeOrderHandler`
- 实例化并将 `ws_manager` 作为 `ws_broadcaster` 传入，将生成好的实例绑定给 `futu_manager` 的对应属性：
```python
    # 实例化清洗回调处理器并对齐广播句柄
    futu_manager.quote_handler = QuoteHandler(ws_broadcaster=ws_manager)
    futu_manager.book_handler = BookHandler(ws_broadcaster=ws_manager)
    futu_manager.ticker_handler = TickerHandler(ws_broadcaster=ws_manager)
    futu_manager.trade_deal_handler = TradeDealHandler(ws_broadcaster=ws_manager)
    futu_manager.trade_order_handler = TradeOrderHandler(ws_broadcaster=ws_manager)
    logger.info("[STARTUP] [INFO] 5 大高频物理清洗回调处理器实例化并拼装就绪。")
```

### 3. 支持双 WebSocket 路径路由适配，杜绝 ASGI 协议拦截崩溃
在 [main.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/main.py) 的 `websocket_endpoint_handler` 装饰器上，同时支持 `/ws` 和 `/ws/metrics` 双路由：
```python
# 3. WebSocket 接入 Endpoint
@app.websocket("/ws")
@app.websocket("/ws/metrics")
async def websocket_endpoint_handler(websocket: WebSocket):
    await ws_manager.connect(websocket)
    ...
```
这保证了无论是按照接口规范连 `/ws/metrics` 还是前端硬编码连 `/ws` 的请求，都能通过最高优先级路由接管，避免因为回落到 StaticFiles 而引起 ASGI 服务端的协议断言异常。

---

## 1. 核心设计体系与已达成共识需求

### 1.1 标的追踪范围 (Scope Limit)
- **绝对默认**：系统**仅监控 `US.QQQ`**。
- **自定义扩展**：移除任何盘前自动获取纳指前 15 大成分股的默认行为。若用户需要监控其他个股 (如 TSLA, NVDA, AAPL, MSFT)，可在前端控制台的个股面板中**手动输入添加**或删除。

### 1.2 三大核心运行阶段

```mermaid
flowchart TD
    subgraph 盘前阶段 (09:10 - 09:30 EST)
        A[LLM 检索宏观消息/基本面] --> B[Futu 提取 QQQ 隔夜走势]
        C[Playwright 登录 WinnerStock] --> D[截图 QQQ GEX Heatmap]
        B & D --> E[Gemini 3.5 Flash Vision 视觉解析与语义融合]
        E --> F[推送 盘前综合研判报告 至企微]
    end

    subgraph 盘中阶段 (09:30 - 16:00 EST)
        G[Futu 实时底层 QQQ 报价订阅] --> H[本地 BS 快速重算期权 Gamma]
        I[Futu 轮询期权快照/10档盘口] --> J[计算 OFI / OBI / VPIN]
        K[动态调度器: 检查 Futu 持仓] --> L{账户是否存在期权持仓?}
        L -- Yes --> M[加速为 1分钟/次 动态报告 + 仓位 Greeks 风险诊断]
        L -- No --> N[保持 5分钟/次 即时报告 + 策略推荐]
        M & N --> O[企微推送 & 前端 React Glassmorphic 仪表盘同步刷新]
    end

    subgraph 盘后阶段 (16:05 EST)
        P[获取今日 Futu 全部成交记录] --> Q[combo_parser.py 算法重构期权组合]
        R[回溯成交时间戳盘口数据] --> S[重构交易发生时的 OFI/OBI/现货环境]
        Q & S --> T[DeepSeek V4-Pro 选项导师大脑]
        T --> U[导师打分 A/B/C/D + 心理偏差诊断 + 企微图文复盘推送]
    end
```

---

## 2. 核心数学算法与物理公式实现

为了保证算法绝对严谨，杜绝“暗猜”与“模糊执行”，系统在后台本地运算中将严格执行以下标准公式：

### 2.1 每日做市商 Gamma 敞口 (GEX) 测算模型

系统采用经典做市商空头假设模型，结合标的资产价格变动来测算做市商在现货市场为了维持 Delta 中性必须对冲的美元金额或股数。

#### 1) 单合约 GEX 计算：
对于单一期权合约 $i$，其 Gamma 敞口定义为：
- **看涨期权 (Call Option)**：
  $$ GEX_{\text{Call}, i} = \Gamma_i \times OI_i \times 100 \times S^2 \times 0.01 = \Gamma_i \times OI_i \times S^2 $$
- **看跌期权 (Put Option)**：
  $$ GEX_{\text{Put}, i} = -\Gamma_j \times OI_j \times 100 \times S^2 \times 0.01 = -\Gamma_j \times OI_j \times S^2 $$

其中：
- $\Gamma_i$ 为期权的 Gamma 变动率。
- $OI_i$ 为该期权合约的最新的未平仓持仓量 (Open Interest)。
- $100$ 为美股期权标准合约乘数。
- $S$ 为 QQQ 的当前最新现货价 (Spot Price)。
- $S^2 \times 0.01$ 代表标的价格每波动 $1\%$ 时，对应的 Gamma 美元敞口规模。

#### 2) 全期权链总 GEX ($Total\_GEX$)：
对全链所有到期日和行权价的 GEX 进行矢量求和：
$$ Total\_GEX(S) = \sum_{i \in \text{Calls}} (\Gamma_i \times OI_i \times S^2) - \sum_{j \in \text{Puts}} (\Gamma_j \times OI_j \times S^2) $$

#### 3) 本地 Black-Scholes 快速重算引擎：
由于期权链合约极其庞大（数千只），高频轮询会触及富途 OpenD 接口限流。系统将在盘前获取各行权价的持仓量 $OI_i$ 以及隐含波动率 $IV_i$，日内盘中仅需订阅 QQQ 正股现价 $S$，即可在本地利用 **Black-Scholes 偏微分方程解析解** 秒级重算所有合约的实时 Gamma：
$$ \Gamma_i = \frac{e^{-q T} N'(d_1)}{S \sigma \sqrt{T}} $$

其中：
- $d_1 = \frac{\ln(S/K) + (r - q + \frac{\sigma^2}{2})T}{\sigma \sqrt{T}}$
- $N'(x) = \frac{1}{\sqrt{2\pi}} e^{-\frac{x^2}{2}}$ 是标准正态分布的概率密度函数。
- $K$ 为期权行权价；$T$ 为年化剩余到期时间；$\sigma$ 为隐含波动率 $IV_i$；$r$ 为无风险利率；$q$ 为 QQQ 的年化红利发放率。

#### 4) Gamma Profile 压力演压与零 Gamma 翻转点 (Gamma Flip Point)：
系统通过模拟现价 $S$ 在 $[-20\%, +20\%]$ 区间移动，步长 $0.5\%$，代入上述 BS 公式重算总 GEX，得出一条 **GEX-Spot 变动曲线**。曲线与 $X$ 轴相交、导致做市商对冲属性从 Long 切换为 Short（正负值交替）的点即为 **Gamma 翻转点**（市场波动性放大/收敛的分水岭）。

---

### 2.2 市场微观结构特征算法

#### 1) 订单流不平衡量 (OFI, Order Flow Imbalance)
利用十档盘口第一档 (Bid1 / Ask1) 的报价及挂单量变动，度量瞬时买卖意愿的绝对失衡：
$$ OFI_t = \Delta W_{\text{bid}, t} - \Delta W_{\text{ask}, t} $$

其中，买方与卖方的瞬时挂单流变化量 $\Delta W$ 在 $t-1$ 到 $t$ 帧之间的计算规则为：
- **买方挂单流变化 ($\Delta W_{\text{bid}, t}$)**：
  $$ \Delta W_{\text{bid}, t} = \begin{cases} 
  V_{\text{bid}, t} & \text{若 } P_{\text{bid}, t} > P_{\text{bid}, t-1} \\
  V_{\text{bid}, t} - V_{\text{bid}, t-1} & \text{若 } P_{\text{bid}, t} = P_{\text{bid}, t-1} \\
  -V_{\text{bid}, t-1} & \text{若 } P_{\text{bid}, t} < P_{\text{bid}, t-1} 
  \end{cases} $$
- **卖方挂单流变化 ($\Delta W_{\text{ask}, t}$)**：
  $$ \Delta W_{\text{ask}, t} = \begin{cases} 
  -V_{\text{ask}, t} & \text{若 } P_{\text{ask}, t} > P_{\text{ask}, t-1} \\
  V_{\text{ask}, t-1} - V_{\text{ask}, t} & \text{若 } P_{\text{ask}, t} = P_{\text{ask}, t-1} \\
  V_{\text{ask}, t-1} & \text{若 } P_{\text{ask}, t} < P_{\text{ask}, t-1} 
  \end{cases} $$

- $P_{\text{bid}, t}, V_{\text{bid}, t}$ 分别为 $t$ 时刻买一档的价格与挂单量。
- $P_{\text{ask}, t}, V_{\text{ask}, t}$ 分别为 $t$ 时刻卖一档的价格与挂单量。

#### 2) 买卖盘不平衡度 (OBI, Order Book Imbalance)
度量盘口瞬时排队订单的力量对比，介于 $[-1, 1]$ 之间：
$$ OBI_t = \frac{V_{\text{bid}1, t} - V_{\text{ask}1, t}}{V_{\text{bid}1, t} + V_{\text{ask}1, t}} $$

#### 3) 微观价格 (Micro-Price)
考虑买卖盘口量能权重的实际均衡价格（对未来超短线价格跳跃具有极强前瞻性）：
$$ P_{\text{micro}, t} = \frac{P_{\text{bid}1, t} \cdot V_{\text{ask}1, t} + P_{\text{ask}1, t} \cdot V_{\text{bid}1, t}}{V_{\text{bid}1, t} + V_{\text{ask}1, t}} $$

#### 4) 交易量同步有毒订单流概率 (VPIN)
衡量知情交易者通过单向侵蚀盘口流动性，从而对非知情交易者进行剥削的程度。
- **分桶规则**：设定固定交易量桶大小 $V = 50,000$ 股。累加 Tick 交易量，达到 $V$ 时结束当前量桶 $k$。
- **买卖量切分**：对每个 Tick 的交易量 $v_\tau$，结合 Futu 官方提供的逐笔成交方向 `direction`：
  - `BUY` (主动买) $\rightarrow v_\tau^B = v_\tau, v_\tau^S = 0$
  - `SELL` (主动卖) $\rightarrow v_\tau^B = 0, v_\tau^S = v_\tau$
  - `NEUTRAL` (中性盘) $\rightarrow$ 采用 Tick 规则：若当前成交价 $P_\tau > P_{\tau-1}$，则 $v_\tau^B = v_\tau, v_\tau^S = 0$；若 $P_\tau < P_{\tau-1}$，则 $v_\tau^B = 0, v_\tau^S = v_\tau$；若 $P_\tau = P_{\tau-1}$，则继承上一笔的买卖划分比例。
- **计算公式**：在包含 $N = 50$ 个量桶的滚动滑窗中：
  $$ VPIN = \frac{\sum_{k=1}^{N} |V_k^B - V_k^S|}{N \times V} $$

---

## 3. 具体模块技术方案

### 3.1 盘前阶段 (09:10 - 09:30 EST)
1. **多维度宏观消息搜集**：
   - 触发 LLM 联网搜索。重点检索当日可能影响大盘波动率的宏观事件（如：财报披露、川普最新发言、美联储加减息决议、CPI 核心通胀数据）。
2. **隔夜价格走势分析**：
   - 通过 FutuAPI 读取 QQQ 昨晚收盘（美东 16:00）到今日盘前（美东 09:10）的 Pre-market 价格走势和交易量，分析跳空低开/高开特征。
3. **WinnerStock 机器人截图与 Gemini 视觉解析**：
   - **自动化操作**：通过 `winnerstock_scraper.py` (基于 Playwright)，在后台无头运行，登录 `WinnerStock`。
   - **截图目标**：定位并对 QQQ GEX Heatmap 核心 Canvas 图表进行高精度局部截图。
   - **AI Vision 提取**：将截图传送给 **Gemini 3.5 Flash**，通过提示词进行视觉数字化提取，抓取关键 Gamma 支撑带、重阻力墙和局部大单 Gamma 沉淀，作为盘前支撑/阻力点分析。
4. **盘前简报生成与企微推送**：
   - 整合“宏观基本面 + 隔夜走势 + GEX 视觉特征”，生成极具专业度的盘前研判简报，于美东 09:20 推送至企业微信。

### 3.2 盘中阶段 (09:30 - 16:00 EST)
1. **高频指标计算与内存时序缓冲**：
   - 毫秒级计算 OFI, OBI, Micro-Price 与 VPIN，存入内存 `RealtimeDataBuffer`。
2. **动态频率与仓位感知调度器**：
   - 系统常驻一个守护线程，以 10 秒/次的频率查询账户当前持仓 (`ctx.position_list_query`)。
   - **无持仓状态**：
     - 保持 **5分钟/次** 频率，运行 `DeepSeek V4-Flash` 进行常规微观失衡诊断。生成 0DTE 建议策略（如单腿 Call 突破或 Put 避险），推送至企微并刷新前端。
   - **检测到 QQQ 期权持仓状态**：
     - **即时加速**：报告推送频率自动提升至 **1分钟/次**。
     - **仓位 Greeks 诊断**：自动解析该期权代码，计算当前头寸的整体 Greeks（持仓 Delta, Gamma, Vega, Theta 敞口）。
     - **实时风险预警**：结合当前 Spot QQQ 价格所处的 GEX 关键防线位置、以及极短线 OFI 盘口抛压，由大模型给出精密的防守或止盈止损策略，实现“伴随式风险管理”。

### 3.3 盘后阶段 (16:05 EST)
1. **获取全部成交单**：
   - 调用 FutuAPI (`ctx.deal_list_query`) 拉取当日所有成交记录（如 `test_preview.csv` 所示格式）。
2. **多腿组合期权自动重构算法 (combo_parser.py)**：
   - **底层解析器**：通过提取交易时间差（同一秒内或 5 秒内）、同一标的、同一到期日的成交单。
   - **模式匹配**：智能聚合出多腿复杂策略：
     - * Strangle (宽跨式)*：相同 Expiry, 不同的 OTM Strike (1 Call + 1 Put)。
     - * Straddle (跨式)*：相同 Expiry, 相同的 ATM Strike (1 Call + 1 Put)。
     - * Spread (价差)*：一买一卖，同类型不同 Strike。
     - * Iron Condor (铁鹰)*：4 腿，两两配对成 Bull Put 与 Bear Call Spread。
     - *单腿期权*：独立分析。
3. **盘口回溯与交易时空复现**：
   - 针对重构出的每笔交易（单腿或组合），提取其精确成交时间戳。
   - 回溯并复构该成交瞬间的 QQQ 正股价格、本地 GEX Profile 位置、当时盤口的 OBI, OFI 指标、以及成交瞬间前后 30 秒的 VPIN 流动性毒性。
4. **AI 导师深度点评与打分 (Coach Scoring & Psychology Review)**：
   - 将“交易组合细节 + 成交瞬间的微观盘口环境”完整组装为 JSON，输入至 **DeepSeek V4-Pro**（扮演硅谷传奇期权导师）。
   - **导师打分**：对开仓、平仓的时机进行评分 (A/B/C/D)。
   - **心理偏差诊断**：通过对比当时盘口强推力与成交行为，诊断交易员是否存在 FOMO 追高、由于恐惧过早平仓、或死扛 0DTE 亏损期权导致归零等情绪化偏差。
   - **复盘简报**：生成包含图表、深度技术诊断和导师寄语的 Markdown 格式报告，推送至企业微信，并在 Web 控制台永久归档。

---

## 4. 拟新建与修改的文件

### 4.1 后端量化与控制服务 (FastAPI / Python)

#### [NEW] [winnerstock_scraper.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/winnerstock_scraper.py)
- 利用 `playwright` 库无头登录 `WinnerStock`。
- 账号与密码直接读取 `.env` 中的 `WINNERSTOCK_EMAIL` 与 `WINNERSTOCK_PASSWORD`。
- 导航至 QQQ GEX Heatmap 图表页面，对核心 Chart 区域进行局部高精度截图，存储于 `backend/static/gex_heatmap.png`。

#### [NEW] [combo_parser.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/combo_parser.py)
- 专门用于重构和合并 Raw Trade 记录。
- 输入：从富途获取的 Deal 列表或类似 `test_preview.csv`。
- 核心算法：基于交易标的、成交时间戳临近度 ($\le 5s$)、同一到期日、以及成交方向比例，将单腿成交归类并拼装成 `STRANGLE`, `STRADDLE`, `VERTICAL_SPREAD`, `IRON_CONDOR` 等组合对象，并返回包含 `ComboLeg` 的标准 JSON。

#### [NEW] [gex_calculator.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/gex_calculator.py)
- **本地 BS 模块**：实现 `scipy.stats.norm` 或纯 numpy 级高精度正态累积分布，快速重算 Greeks。
- **GEX 聚合器**：执行 QQQ 矢量 GEX 测算。
- **模拟重算**：支持一键 Profile 仿真并返回 Flip Point。

#### [NEW] [micro_analyzer.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/micro_analyzer.py)
- 实现实时内存盘口状态机（暂存 Bid1/Ask1 以计算 OFI），并计算 OBI、Micro-Price 与 VPIN 分桶。

#### [NEW] [llm_router.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/llm_router.py)
- 包装 DeepSeek (Flash / Pro) 及 Gemini API。
- 对 Gemini 3.5 Flash 封装多模态 Image 解析，对 DeepSeek Pro 预设“选项导师 (Options Coach)”与“实时伴随风险分析师 (Intraday Risk Companion)”Persona。

#### [MODIFY] [main.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/main.py)
- 启动 FastAPI，维护 WebSocket 广播服务。
- 设立后台常驻线程/协程，运行 **动态感知调度器**，盘中每 10 秒拉取 QQQ 账户持仓，自适应切换盘中报告频率（1分钟 vs 5分钟）。

#### [MODIFY] [wechat_bot.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/wechat_bot.py)
- 升级 markdown 拼装引擎，完美支持盘前、伴随式、复盘三种不同格式模版的图文排版推送。

---

### 4.2 前端可视化可视化控制台 (Vite + React + Vanilla CSS)

#### [NEW] [index.css](file:///d:/kc/Desktop/OrderFlowTrade/frontend/src/index.css)
- 采用高端暗黑科技风设计系统。
- **色调控制**：背景 `#060913`；玻璃态卡片背景 `rgba(15, 23, 42, 0.45)` 配以 `backdrop-filter: blur(12px)`。
- **强调色**：Gamma 翻转紫 `#8B5CF6`、买方动力青色 `#06B6D4`、卖方警报红色 `#EF4444`。

#### [NEW] [App.jsx](file:///d:/kc/Desktop/OrderFlowTrade/frontend/src/App.jsx)
- **极简双面板布局**：
  - **左侧：QQQ 实时微观雷达**（Gamma Profile 拟合曲线、OBI 瞬时失衡偏好表、VPIN 毒性指针）。
  - **右侧：伴随风险卡片 & 手动区**（展示当前持仓的 0DTE Greeks 诊断；支持手动添加/删除自定义个股）。

---

## 5. 验证与测试方案

### 5.1 自动化单元测试
- 编写 [combo_test.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/scratch/combo_test.py)：读取 `test_preview.csv`，校验是否能精准识别出第 12 行的 Strangle、第 17/18 行的 Iron Condor 策略，并验证重构结构体正确率 100%。
- 编写 [gex_accuracy_test.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/scratch/gex_accuracy_test.py)：输入一组标准期权，比较富途提供的 Gamma 值与本地 BS 重算 Gamma 的偏差率，保证误差 $\le 0.1\%$。

### 5.2 完整手动联调测试
1. 启动 OpenD 确保连接正常。
2. 启动 Playwright 测试运行，确保证书和 Cookie 能顺利登录 WinnerStock 并保存截图。
3. 盘中手动拉取一笔 QQQ 模拟/实盘期权单，观察 WebSocket 是否秒级通知 FastAPI 后端将定时报告频率从 5 分钟加速为 1 分钟，并成功在手机微信端接收到带持仓诊断的即时报告。
4. 美东 16:05 触发收盘复盘，检查企业微信群内机器人是否收到排版完美的 A/B/C/D 打分与心理偏差报告。
