# QQQ 期权 GEX & 市场微观结构系统全局架构与项目规范 (0_overview.md)

本文件作为 **QQQ 期权 GEX & 市场微观结构交易系统** 的全局概述、软件架构设计与项目开发标准规范。旨在指导开发者理解系统全局数据流、各个文件单一职责、系统级硬性约束，以及确保团队或 AI 协作在编写代码时完全遵循一致的高标准开发规范。

---

## 一、 系统数据与通信拓扑架构 (System Architecture & Topology)

本系统是一个面向**高频个人操盘/小型工作室**的、集“高吞吐微观指标监控”、“期权物理风险对冲（GEX）实盘测算”与“大模型自适应降频交易点评及推送”于一体的全栈多维量化辅助系统。

系统采用 **React (Vite) 前端 + FastAPI 后端 + DuckDB 数据引擎 + Futu OpenD API 长连接订阅** 的混合分布式拓扑架构。其核心在于“低延迟广播实时现货行情，低频次安全轮询末日期权”。

### 1.1 系统全局数据与通信拓扑图

以下展示系统各节点在数据流通、通信协议及物理存储层面的交互拓扑：

```mermaid
graph TD
    %% 外部数据源与物理进程
    subgraph 外部进程与数据源 (Data Sources)
        OpenD["Futu OpenD 客户端 (本地后台进程)"] -->|美股 Level 3 40档深度/逐笔| TCP["TCP socket (Port: 11111)"]
        Winner["WinnerStock 网页 / 市场新闻源"] -->|Playwright 视觉抓取| Playwright["Playwright 无头浏览器"]
    end

    %% 后端核心
    subgraph 后端核心服务 (FastAPI Core)
        Conn["futu_manager.py<br>(Futu 连接管理器 & 补连状态机)"] <-->|TCP JSON/ProtoBuf| TCP
        
        %% 行情处理器群 (单一职责)
        Conn -->|实时报价| QH["quote_handler.py<br>(报价解析)"]
        Conn -->|L2/L3 十/四十档摆盘| BH["book_handler.py<br>(OBI 盘口计算)"]
        Conn -->|高频逐笔交易| TH["ticker_handler.py<br>(OFI/VPIN/CVD 过滤)"]
        Conn -->|实盘订单/成交推送| TrH["trade_handler.py<br>(持仓幂等更新)"]
        
        %% 核心数学计算引擎
        BS["bs_greeks.py<br>(本地 B-S 模型)"]
        GexModel["gex_model.py<br>(IV 漂移校准 & GEX 累加)"]
        
        %% 数据落盘与分位数滚动
        DBConn["connection.py<br>(DuckDB 单例连接)"] <--> DB[("storage.db<br>(DuckDB 本地列式库)")]
        
        %% 指标时序处理
        QH & BH & TH -->|Data Shaving 剃刀清洗后| DBConn
        
        %% 时序分位数反馈
        DBConn -->|30天滚动历史分位数| GexModel
        
        %% 异步调度与分流
        Scheduler["FastAPI 异步调度器"] -->|例行/大异动触发报告| LLM["llm_router.py<br>(智能路由分流中心)"]
        Playwright -->|GEX 视觉热力图/新闻截图| LLM
        
        LLM -->|多模态视觉解析| Gemini["Gemini 3.5 Flash<br>(极速视觉/低成本)"]
        LLM -->|数理逻辑/专家复盘| DS["DeepSeek V4-Pro / Flash<br>(自适应温控/性能档位)"]
        
        %% 企微限流队列
        Gemini & DS -->|Markdown 格式报告| WeChatQ["wechat_throttler.py<br>(令牌桶限流队列 / 闭合切分)"]
    end

    %% 调试与控制前台
    subgraph 前端控制台 (Glassmorphic Web Console)
        WS["WebSocket Broadcaster (main.py)"] <-->|双向 100ms 实时广播 / 日志广播 / 调参控制| UseWS["useWebSocket.ts<br>(前端通信 Hook)"]
        
        subgraph UI 组件
            UseWS -->|在线状态 🟢/🟡/🔴| Status["FutuStatus.tsx<br>(连接状态指示灯)"]
            UseWS -->|实时 GEX 数据| GChart["GexChart.tsx<br>(实虚双曲线对比重绘)"]
            UseWS -->|实时 OFI/OBI/VPIN| MPanel["MicroMetrics.tsx<br>(微观指标监测仪)"]
            UseWS -->|强启任务广播| Step["StepperPanel.tsx<br>(任务可视化步进器)"]
            UseWS -->|日志/API 报文推送| Console["ConsoleLog.tsx<br>(终端控制台 & 探针)"]
        end
        
        %% 前端沙盒模拟
        Slider["调参抽屉 & 状态模拟器<br>(股价/IV滑动偏置)"] -->|纯前端内存重算 / 零写库风险| GChart
    end

    %% 最终交付端
    WeChatQ -->|企业微信 API Webhook| WeChatServer["企业微信官方服务器"] -->|推送| Staff["交易员/工作室成员"]
```

### 1.2 系统级关键数据流解析

1. **二阶段期权数据获取流 (Option Data Pipeline)**：
   * **Phase A (每日启动 Bootstrap)**：每日盘前或系统启动时，系统调用 `get_option_zero_dte_screener`。获取 QQQ 当天的 0DTE 期权链元数据及核心的 `chain_info`（到期日时间戳、乘数、标的代码等），缓存在后端内存中，作为盘中轮询和希腊字母计算的基准。
   * **Phase B (盘中 10 秒极速轮询)**：盘中每 10 秒，系统依靠 Phase A 缓存的参数，调用 `get_option_zero_dte_contract` 获取全链所有 0DTE 期权合约的最新权利金、未平仓量（OI）、成交量及富途返回的官方 Greeks。不采用实时高频订阅，以极致节省富途长连接配额。
2. **正股微观不平衡指标订阅流 (Underlying Stock Micro Pipeline)**：
   * 为了计算 OFI（订单流不平衡）、OBI（盘口深度不平衡）与 VPIN（成交量毒性概率），系统**仅对 `US.QQQ` 现货正股**订阅 `QUOTE`（实时报价）、`ORDER_BOOK`（四十档摆盘）与 `TICKER`（高频逐笔成交）长连接推送。
   * 数据回调后直接交由对应的 Handler，洗掉冗余信息（Data Shaving）后存入 DuckDB，并同步通过 WebSocket 广播给前端。
3. **零轮询实盘仓位对齐流 (Zero-Polling Position Pipeline)**：
   * 启动时系统执行一次 `get_acc_list()` 与 `position_list_query` 强行将本地持仓和富途服务器对齐。
   * 盘中利用 `TradeDealHandlerBase` 接收实盘订单成交回调，零时差地增量更新 DuckDB 中的 `position_inventory` 表，前端自动重算 Portfolio 整体敞口。无须进行任何定时器循环轮询，降低网络开销。
4. **企业微信智能限流推送流 (WeChat Queue & Throttler Pipeline)**：
   * 无论因日内暴跌突破 Gamma Flip 零点触发警报，还是用户点击 `强启盘后复盘` 按钮，报告皆以异步方式投递至 `wechat_throttler.py`。
   * 令牌桶（Token Bucket）每分钟严格放行不超过 15 条消息（避免触发腾讯 20条/分 的风控上限）。对于超过 4096 字节的长文本，消息处理器以层次树方式进行切分，在第一包尾部自动闭合 Markdown 代码块，并在第二包头部自动重开，确保多设备呈现排版优美，绝不发生错乱。

---

## 二、 单一职责（SRP）项目目录结构与文件细则

为确保项目结构清晰、易于长期维护及具备极佳的工程化品质，整个项目拒绝任何“杂乱大包（God Object）”，严格遵循**单一职责原则 (Single Responsibility Principle, SRP)**。每个文件、每个类只负责一件独立的事情。

```
OrderFlowTrade/ (项目根目录)
├── .agents/                        # 智能体工作流与指令
│   └── AGENTS.md                   # 项目级开发规范与代码准则 (软约束/只读规范)
├── run.py                          # 【一键启动器】
├── backend/                        # FastAPI 后端核心目录
│   ├── config.py                   # 【全局静态配置中心】
│   ├── main.py                     # 【FastAPI Web 引擎与 WebSocket 广播器】
│   ├── futu_manager.py             # 【富途 TCP 连接管理与断线状态机】
│   ├── db/                         # 数据库存取目录
│   │   ├── connection.py           # 【DuckDB 单例连接柄管理】
│   │   └── storage.db              # 【本地 DuckDB 数据库文件】
│   ├── handlers/                   # 富途 API 推送回调处理器 (仅负责解析、清洗与分流)
│   │   ├── quote_handler.py        # 【正股最新价与累计成交解析器】
│   │   ├── book_handler.py         # 【四十档买卖挂单与 OBI 深度计算器】
│   │   ├── ticker_handler.py       # 【高频逐笔明细清洗与 OFI/VPIN 分桶器】
│   │   └── trade_handler.py        # 【实盘成交推送与持仓去重同步器】
│   ├── math_engines/               # 纯数学与物理计算引擎 (100% 内存无状态计算，无 IO 污染，极易单测)
│   │   ├── bs_greeks.py            # 【Black-Scholes 期权定价与希腊计算模型】
│   │   ├── micro_calculators.py    # 【实时微观 OFI / OBI / VPIN 数学运算器】
│   │   └── gex_model.py            # 【GEX Gamma 风险敞口累加与零点定位器】
│   └── push/                       # 异步输出与智能交互层
│       ├── wechat_throttler.py     # 【微信令牌桶限流与长消息切分队列】
│       └── llm_router.py           # 【模型职责分流与自适应路由控制器】
├── frontend/                       # React + Vite 前端工程
│   ├── index.html                  # 网页承载 HTML
│   ├── vite.config.ts              # Vite 编译与代理配置
│   └── src/
│       ├── main.tsx                # 前端主入口
│       ├── App.tsx                 # 【磨砂玻璃风格全局监控主页面】
│       ├── components/             # 高复用页面可视组件
│       │   ├── FutuStatus.tsx      # 【富途长连接三色发光状态灯】
│       │   ├── GexChart.tsx        # 【实时 GEX 双曲线对比图表 (实/虚线叠加)】
│       │   ├── MicroMetrics.tsx    # 【实时 OFI / OBI / VPIN 指标波动盘】
│       │   ├── StepperPanel.tsx    # 【长耗时异步任务状态可视化步进灯】
│       │   └── ConsoleLog.tsx      # 【滚动式子日志视窗 & 交互式 JSON 探针】
│       └── hooks/
│           └── useWebSocket.ts     # 【WebSocket 统一状态管理与心跳维护】
├── tests/                          # 单元测试与物理一致性验证目录 (开发验收保障)
│   ├── test_gex.py                 # 【Greeks 物理公式计算精度对齐单元测试】
│   └── test_wechat.py              # 【企微频控限流与长文本分割单元测试】
├── plan.md                         # 全栈核心开发主计划 (只读)
├── method.md                       # 技术方法论沉淀文件 (只读)
└── SKILL.md                        # 架构开发经验沉淀文件 (只读)
```

### 2.1 后端文件职责矩阵表 (SRP 严约束)

| 文件路径 | 必须要做的职责 (MUST DO) | 绝对不能做的事情 (MUST NOT) |
| :--- | :--- | :--- |
| `run.py` | 1. 使用 `multiprocessing` 并行拉起后端 `FastAPI` (Uvicorn) 和前端 `Vite` 进程。<br>2. 统一捕获 Ctrl+C 信号优雅终止双进程。 | **不包含**任何实质交易逻辑、数据计算、数据库查询和配置信息。 |
| `backend/config.py` | 1. 读取 `.env` 加载 API 密钥、连接地址。<br>2. 维护静态 System Prompt、限流频率、VPIN 桶大小等全局参数。<br>3. 提供 `pydantic` 配置校验。 | **不进行**任何逻辑运算，**不调用**富途 API，**不读写** DuckDB，不包含任何带有副作用的初始化代码。 |
| `backend/main.py` | 1. 创建 FastAPI 实例并绑定跨域 (CORS) 策略。<br>2. 维护 WebSocket 活跃客户端连接，广播行情与指标。<br>3. 声明 HTTP 路由 (如参数微调、手动强启接口)。 | **不参与**任何 Greeks / OBI / OFI 算法的具体实现。不直接进行耗时数据库写盘，仅负责数据的分流广播。 |
| `backend/futu_manager.py` | 1. 封装 Futu `OpenQuoteContext` 与 `OpenSecTradeContext` 的生命周期。<br>2. 实现连接断开状态回调、指数退避补连状态机（🟢/🟡/🔴）。<br>3. 在重连后 10 秒内分批补发订阅，恢复订阅状态。 | **不解析**成交明细、不进行指标运算。**不包含**业务数学模型，也不拼装 SQL 语句。它仅仅是网络连接管理器。 |
| `backend/db/connection.py` | 1. 提供单例模式（Singleton）的 DuckDB 连接句柄。<br>2. 在多线程环境下使用进程内重入写锁保护，提供防死锁与连接池。<br>3. 在启动时检查 `storage.db` 文件的物理结构完整性，自动执行建表。 | **不写死**任何具体的业务 SQL。它不知道表内数据的业务逻辑，只负责建立、维护并关闭物理文件句柄。 |
| `backend/handlers/quote_handler.py` | 1. 继承富途 `StockQuoteHandlerBase` 推送回调。<br>2. 提取正股 `last_price`、通过减去上一帧累计 `volume` 计算区间增量成交量。<br>3. 进行 Data Shaving，洗去换手率等冗余列，写入 DuckDB。 | **不计算** Greeks。不直接发送 WebSocket，所有计算后且干净的数据通过队列传递给 `main.py` 广播。 |
| `backend/handlers/book_handler.py` | 1. 继承 `OrderBookHandlerBase` 回调。<br>2. 验证买一卖一交叉（`Ask1 <= Bid1`）等盘口异常，若异常则主动丢弃本帧。<br>3. 计算五档、二十档、四十档的 OBI 指标，洗净特征后推至落盘队列。 | **不保存**历史状态。不做除 0 的违法计算，不做数据库耗时写入，必须保证回调线程在 1ms 内释放。 |
| `backend/handlers/ticker_handler.py` | 1. 继承 `TickerHandlerBase` 回调。<br>2. 过滤碎股交易（`ODD_LOT`）及迟报交易（`LATE_REPORT`）噪声。<br>3. 依方向更新 CVD（累计成交量偏差）。依据固定成交量 $V$ 进行分桶计算并记录 VPIN。 | **不包含**持仓逻辑，不负责期权希腊字母计算，不调用 LLM 接口，专注逐笔数据的高戏清洗分流。 |
| `backend/handlers/trade_handler.py` | 1. 继承 `TradeDealHandlerBase` 回调。<br>2. 采用复合联合主键 `(acc_id, code)` 和成交唯一 ID 写入，执行 `UPSERT` 幂等写入，防多次写盘。<br>3. 增量更新实盘仓位，同步账户存量。 | **不包含**复杂的套利策略判断，不决定是否下单，仅充当交易执行的“记账簿”与数据“同步镜”。|
| `backend/math_engines/bs_greeks.py` | 1. 纯 Python 实现的无状态 Black-Scholes 模型公式。<br>2. 根据 $S$、$K$、$T$、$\sigma$、$r$、$q$ 高效计算 $\Gamma$、$\Delta$、$\theta$ 与 $IV$。 | **100% 内存计算**。**绝对不含**任何 API 交互、不访问数据库、无全局变量、无网络和磁盘 IO 逻辑，必须完全可单元测试。 |
| `backend/math_engines/micro_calculators.py` | 1. 封装 OFI 订单流不平衡的具体数学公式。<br>2. 封装 OBI 与 VPIN 算法逻辑。<br>3. 保持纯粹的内存时序窗口运算。 | **不持久化**数据到硬盘。不直接读取网络或操作富途实例，所有数据以入参参数传入。 |
| `backend/math_engines/gex_model.py` | 1. 负责正则解析期权合约代码（`[CP](\d+)$`）提取行权价 $K$ 与期权方向。<br>2. 计算 ATM IV Shift 因子校准盘中全链隐波。<br>3. 累加全链 Gamma 敞口，通过线性插值精确定位 $GEX = 0$ 的零点线（Gamma Flip）。 | **不访问**实时富途 API 连接。它所需的行情与持仓，只能由 Handler 或路由服务查询完后以 Pandas 格式注入。 |
| `backend/push/wechat_throttler.py` | 1. 实现 Token Bucket 令牌桶算法，平滑企业微信推送频次（15条/分限制）。<br>2. 截断超过 4096 字节的消息包，并利用层次树安全闭合 Markdown 代码块并补全首尾。<br>3. 网络受阻时，将消息归档为 `failed` 写入数据库，提供 30s 自动轮询排队补发机制。 | **不生成**分析文本。它是一个纯粹的排版和流控信道。 |
| `backend/push/llm_router.py` | 1. 建立分流机制：多模态图像/热力图分发至 Gemini 3.5 Flash，纯时序及逻辑分发至 DeepSeek。<br>2. 实现 DeepSeek 的温度/模型规模自适应切换（大异动唤醒 Pro 专家报告，日常盘整采用 Flash 低成本逻辑）。 | **不涉及**微信接口调用。它仅接受分析任务，执行大模型生成，并将生成的 Markdown 文本返回或提交给 Throttler。 |

---

## 三、 系统级全局需求与物理约束 (System Constraints)

本系统并不是部署在无界云端的抽象代码，它与本地硬件、局域网段、富途 OpenD 物理网关进程、以及第三方 API 的配额硬约束深度纠缠。因此，必须在全局层面制定以下严苛约束指标：

### 3.1 富途 OpenD 局域网接入与长连接管理

> [!IMPORTANT]
> 富途 OpenD 是整个系统的数据生命线。它作为后台守护进程，与本后端 FastAPI 通过 TCP 协议交互。必须保证其在本地网络中的健壮连通。

1. **连接寻址与端口绑定**：
   * 默认通过本地 `127.0.0.1` 或者是局域网专用静态 IP 绑定 OpenD TCP 监听端口（默认 `11111`）。
   * `backend/futu_manager.py` 必须采用单例连接模式，确保后端任何时候对 OpenD 行情接口只有**唯一持久 TCP socket 长连接**，严禁每个请求创建新连接。
2. **连接状态退避与自动重建状态机**：
   * 连接分为三种发光视觉状态：
     * `🟢 Connected (在线)`：长连接建立，行情订阅已注册，回调运行正常。
     * `🟡 Reconnecting (重连中)`：TCP 断开，自动触发退避重试（退避时间：$1s, 2s, 4s, 8s, 16s$，最大 $30s$ 恒定周期）。
     * `🔴 Disconnected (已断开)`：系统发生严重网络故障或 OpenD 进程崩溃。
   * **补发订阅保护**：在状态过渡到重连中并重建 TCP 后，连接管理器必须从内存的 `active_subscriptions` 中提取今日活跃的订阅键，在 **10秒内分批补发订阅请求**。禁止单次并发爆发 100+ 订阅包，防止 OpenD 网关因拥堵拒载。

### 3.2 美股 Level 2 / Level 3 自适应降级与 3 Quota 配额极致优化

1. **摆盘深度自适应**：
   * 美股 Level 3 深度账户拥有四十档排队挂单。若用户的富途账户等级未达到 Level 3 权限，系统通过 `futu_manager` 的接口自检信息，优雅降级至 Level 2 的十档报价。
   * OBI 计算模块 `book_handler.py` 必须兼容十档和四十档两种不同长度的 `Ask`/`Bid` 列表输入，使用各自的深度边界（$M=5$ 或者是 $M=40$）来自适应计算，严禁发生数组越界（`IndexError`）或除 0 错误。
2. **3 Quota 极致配额设计规范**：
   * 富途对实盘行情长连接订阅有极其严苛的 Quota 上限（Level 3 上限 100，Level 2 上限 300）。
   * **系统设计红线：绝对不订阅任何期权合约的摆盘（Order Book）与逐笔成交（Ticker）！**
   * 本系统高频实时订阅的证券代码**仅限现货标的 `US.QQQ` 一只证券**：
     * `US.QQQ` -> `SubType.QUOTE` (占用 1 个配额)
     * `US.QQQ` -> `SubType.ORDER_BOOK` (占用 1 个配额)
     * `US.QQQ` -> `SubType.TICKER` (占用 1 个配额)
   * **总计消耗配额数：3 个**。这极度安全的配额方案彻底释放了底层富途账户订阅压力，对合约的变动全部由 Phase B 阶段 10 秒轮询完成，物理上绝对安全，永远不可能踩订阅配额红线。

### 3.3 本地 DuckDB 高频单写锁与“Data Shaving”剃刀算法

1. **本地单写锁约束**：
   * DuckDB 作为进程内本地嵌入式时序数据库，虽然具备无与伦比的列式查询性能，但其本地 `.db` 文件带有**硬性单写锁 (Single Writer Lock)**。多线程同时发起 `INSERT` / `UPDATE` 会直接导致 `Database locked` 崩溃。
   * 后端必须在 `backend/db/connection.py` 封装单例写队列。所有的写库行为（OFI/OBI 时序记录入库、持仓更新、GEX 曲线快照等）必须通过一个带线程锁 `threading.Lock()` 的独占单线程写管道写入，杜绝任何并发写入冲突。
2. **"Data Shaving" 数据剃刀清洗**：
   * 由于逐笔成交推送（Ticker）可能达到每秒数百条的高频，如果原封不动将包含 40+ 列的富途原始 Dataframe 写入 DuckDB，会导致硬盘文件 `storage.db` 发生病态膨胀，且包含大量对量化无价值的垃圾列。
   * 数据入库前强制执行“剃刀算法”裁切：
     ```python
     # Data Shaving Code Snippet 示例
     def shave_ticker_dataframe(df: pd.DataFrame) -> pd.DataFrame:
         # 强制只保留 5 个高价值特征列
         keep_cols = ['time', 'price', 'volume', 'direction', 'type']
         shaved_df = df[keep_cols].copy()
         # 转换时间戳为标准 TIMESTAMP 格式
         shaved_df['time'] = pd.to_datetime(shaved_df['time'])
         return shaved_df
     ```
   * 剃刀算法能够过滤 80% 以上的冗余数据量，将日内写库吞吐压缩在极低水平。

### 3.4 大模型 API 智能路由与自适应降频机制

为了在提供高频多维行情监控的同时，将大模型 API（DeepSeek / Gemini）的 Token 费用和时延迟阻降到最低，系统内置自适应路由机制：

1. **视觉多模态分析路由（Gemini 3.5 Flash）**：
   * 凡是涉及 Playwright 对 WinnerStock 网页进行的无头截图、本地实时绘制的 GEX K线热力图、盘口订单薄三维热力图等多模态图片识别，统一路由至 **Gemini 3.5 Flash**。其具备业界领先的多模态视觉理解力，且响应极快，成本极低。
2. **数理与对冲逻辑推理路由（DeepSeek）**：
   * 凡是仅涉及时序数值分析、Greeks 物理偏差推理、盘后成交持仓点对齐微观不平衡指标分析，统一路由至 **DeepSeek**。
3. **DeepSeek 性能档位自适应温度调节机制**：
   * **异动/高紧急模式 (Pro-Level)**：当检测到价格大波动、跌破 Gamma Flip 零点线，或者 OBI/OFI 分位数触发月度极限（$\ge 99\%$ 或者是 $\le 1\%$），系统瞬时唤醒高频推送模式（如每分钟报告一次），并将模型调用切换到 **DeepSeek V4-Pro**（配置高级 System Prompt 专家思维链），输出专业级风险对冲指引及交易心理偏差自查报告。
   * **盘整/例行模式 (Flash-Level)**：当行情温和盘整、微观指标处于 $30\% - 70\%$ 的平稳区间，推送周期自动拉长到 30 分钟 / 1 小时一次，大模型路由自动降级为高速低成本的 **DeepSeek V4-Flash**（配置极简 Prompt），仅进行基础数值逻辑推理，大幅压缩开销。

### 3.5 局域网无缝免密广播控制

* 考虑到交易员在盘中可能需要通过 iPad、手机或第二台显示器并列监控，系统前端 Vite 提供**无线局域网广播访问**。
* 后端绑定物理网卡地址 `0.0.0.0`。在局域网内（如 `http://192.168.x.x:5173`）提供**免登录直连访问**。不设置任何阻碍交易员排盘的复杂鉴权机制，追求在物理安全局域网下的极致便捷体验。

---

## 四、 代码质量与软件开发规范 (Code Quality & Standards)

为了保证本系统代码的长期可维护性，避免由于快速迭代导致的技术债务积累（“Vibe Coding 一时爽，线上维护火葬场”），所有代码在编写时必须严格执行以下开发规范（基于 `AGENTS.md` 安全上线规范）：

### 4.1 Git 分支管理策略

代码合并和提交流程必须严格实行“最简三层结构”，防止在 `main` 生产分支进行带隐患的代码调试：

```
[main 分支]         ← 永远是能稳定一键部署的版本。只有验证通过的 release 版本才可合入。
    ↑
[dev 分支]          ← 日常开发基准分支。AI 写的代码、联调通过的功能分支优先合并至此。
    ↑
[feat/xxx 功能分支]  ← 每一个独立功能/文件开辟的临时特段分支（如 feat/gex_model）。做完删。
```

> [!TIP]
> **AI 写作互动小贴士**：
> 每次要求 AI 编写新功能代码时，AI 必须在回复尾部主动提示：
> 1. 该功能对应的功能分支推荐名称：`feat/your-feature-name`。
> 2. 对应的规范 Git Commit Message：`feat(module): explicit description under SRP`。

### 4.2 企业级统一日志标准

所有底层回调、写库操作、API 交互、WebSocket 广播必须记录日志。系统严禁使用裸 `print()` 进行调试输出。

1. **统一格式模板**：
   ```
   [YYYY-MM-DD HH:mm:ss.SSS] [LEVEL] [MODULE] Log Message
   ```
   * `LEVEL` 严格分为：
     * `INFO`：系统的正常执行路径（如连接成功、收到回调数据帧、写库完成、企微发送成功）。
     * `WARN`：系统发生了预期内的异常但可自动恢复（如富途 Socket 发生断线但开始补连、API 超时触发重试、微信流限流令牌不足发生排队）。
     * `ERROR`：系统遭遇严重阻断事件，无法自愈，必须立刻提示操盘手干预（如富途 API Key 欠费报错、DuckDB 发生物理文件损坏、企业微信 Webhook 被拉黑）。
2. **核心模块命名空间**：
   `[Futu Sockets]`、`[DuckDB Engine]`、`[Math B-S]`、`[GEX Model]`、`[WeChat Throttler]`、`[LLM Router]`、`[WebSocket Host]`。
3. **敏感信息物理脱敏脱灰红线**：
   * 严禁在日志中输出明文的富途实盘账号、API 密码、企业微信 Webhook 的 Token、LLM 的 Secret Key 等敏感信息。
   * 必须进行物理脱敏：只显示前 4 位和后 4 位，中间使用 `***` 进行安全替换。

### 4.3 显式错误处理“三要素”规范

> [!CAUTION]
> **开发禁忌**：绝对不要在代码中编写空 `except:` 或悄悄“吞掉”异常而没有任何操作！这会导致高频系统在静默中慢性死亡。

所有的 `try-except` 捕获块，在记录 `ERROR` 或 `WARN` 日志时，必须满足**错误处理三要素**：

1. **哪里出错（Where）**：输出出错的完整命名空间、类名及方法名（如 `math_engines/gex_model.py -> calc_gamma_profiles()`）。
2. **为什么出错（Why）**：打印底层的真实 Traceback 异常详情与当前的局部变量状态（如 `ZeroDivisionError: float division by zero, current S=0.0`）。
3. **建议怎么解决（Actionable Advice）**：提供直观易懂的排查步骤（如 `"S price is zero. Please check if Futu QUOTE channel has established subscription and returned positive last_price before calling B-S"`）。

### 4.4 语言风格与代码注释共识

* **变量/函数英文命名**：变量名、类名、方法名、字段名必须使用英文，见名知意，符合 Python 蛇形命名（`snake_case`）与 TypeScript 驼峰命名（`camelCase`）的标准，禁止拼音或中英混杂。
* **中文深度业务注释**：
  * 每个核心逻辑函数头部，**必须**使用中文编写 Docstring 注释。
  * 详细阐述：该函数做什么（业务目标）、输入参数及其物理单位（如现价 $S$ 的单位为美元、时间 $T$ 的单位为年）、输出数据结构及物理单位、以及引用的数学公式论文出处。
  * 帮助未来的开发者通过看代码注释，秒级理解量化逻辑。

---

## 五、 全局系统验证与前后端联调测试方案 (Testing & Verification)

量化交易系统对计算精度的要求极高。为保证系统“交付即完美、上线无暗坑”，本系统制定了一套从“底层数学模型物理一致性”到“前端双曲线模拟沙盒”的全局闭环联调验证策略。

```mermaid
sequenceDiagram
    autonumber
    actor T as 交易员 / 开发者
    participant UI as React 前端 UI
    participant WS as WebSocket 广播 (FastAPI)
    participant Engine as 后端计算引擎 (GEX/OFI)
    participant DB as 本地 DuckDB (storage.db)
    
    rect rgb(20, 20, 30)
        Note over T, Engine: Phase 1: 物理一致性单元单体自测
        T->>Engine: 启动 tests/test_gex.py / 物理参数校准
        Engine-->>T: 验证 Black-Scholes Greeks 计算精度与标准模型偏差 < 1e-6 (Pass)
    end
    
    rect rgb(30, 20, 20)
        Note over T, UI: Phase 2: 纯前端零风险双曲线模拟测试
        T->>UI: 在控制台拖动 IV/Spot 偏置滑动条 (输入: IV-10%, S+2%)
        UI->>UI: 触发前端本地内存 Greeks 算子计算
        UI-->>T: 图表完美重绘实虚双曲线对比，不发 WebSocket，零写库风险 (Pass)
    end

    rect rgb(20, 30, 20)
        Note over T, DB: Phase 3: 状态注入与一致性对齐测试
        T->>UI: 控制台输入模拟持仓交易 (US.QQQ260702C450000, BUY 5张, 价格4.25)
        UI->>WS: 发送模拟持仓注入指令 (WebSocket String)
        WS->>DB: 触发 UPSERT 写入 position_inventory 表
        WS->>Engine: 触发 Portfolio Greeks 敞口重算
        Engine-->>WS: 返回重算后的 Portfolio 整体敞口
        WS-->>UI: WebSocket 高速广播最新敞口
        UI-->>T: 页面持仓列表与敞口指示柱秒级无刷同步更新 (Pass)
    end

    rect rgb(20, 25, 30)
        Note over T, WS: Phase 4: 异步重任务步进与调用探针测试
        T->>UI: 点击 "强启一键盘后导师复盘" 按钮
        UI->>WS: 发送强启请求
        WS-->>UI: 推送 STEP_1: Playwright 截图中... 🟡 (发光指示灯)
        WS-->>UI: 推送 STEP_2: DeepSeek V4-Pro 深度思维链解析中... 🟡
        WS-->>UI: 推送 STEP_3: 企微推送完成 🟢 (步进条点亮)
        WS-->>UI: 将 LLM Prompt 与富途 DataFrame JSON 广播至日志视窗
        T->>UI: 点击终端内 [LLM Router] 日志行
        UI-->>T: 弹出玻璃磨砂 Modal，清晰透视完整 Prompt 与 API 物理报文 (Pass)
    end
```

### 5.1 黄金主路径手动验收清单 (Checklist)

开发者及项目负责人在对系统进行功能上线验收时，必须依据以下场景，逐一亲手核对测试结果：

- [ ] **场景一：控制台长连接状态灯验证**
  * **操作**：局域网设备连入控制台，手动关闭本地 Futu OpenD 客户端。
  * **期望**：Web 顶部连接指示灯在 2s 内切换为发光的红色（`🔴 Futu Conn: 断开`），终端窗口输出 `[Futu Sockets] [WARN] TCP Connection lost. Initiating exponential backoff retry...`。开启 OpenD 后，指示灯能在秒级自愈，转为黄色闪烁，最终常亮绿色（`🟢 Futu Conn: 在线`）。
- [ ] **场景二：零生产风险双曲线沙盒验证**
  * **操作**：在控制台调参面板拖动“模拟标的股价”偏置滑块到 $+3\%$。
  * **期望**：GexChart 曲线图上瞬间绘制出一条由虚线构成的预测 GEX 曲线（在股价上涨 $3\%$ 后的 Gamma 分布状态），而实线（代表真实行情）位置保持不变。检查本地日志，证实无任何写库 `INSERT` 被触发，彻底不干扰实盘账户与历史数据。
- [ ] **场景三：高频零轮询持仓对齐验证**
  * **操作**：使用测试账号在富途牛牛操盘端买入一单 QQQ 近期期权。
  * **期望**：前端控制台的“持仓清单”表格及“Portfolio Net Greeks”统计面板在 1 秒内无刷自动出现这笔新合约，无需按下 F5 刷新页面。打开 DuckDB 客户端查询 `position_inventory` 表，确认已增量存入一条新的持仓，数据源头无重复计数。
- [ ] **场景四：企业微信降频排队与腰斩分段验证**
  * **操作**：连续在控制台点击 20 次“一键强启企微测试”按钮，向微信队列抛入 20 条大文本报告。
  * **期望**：企业微信群接收到的报告完全排版整齐，每一包都以标准 ```` 括起，无字符外泄。消息发送间隔平滑，前一分钟内严格只发送 15 条消息，其余 5 条在下一分钟自动排队喷发，无一漏单且微信 API 未触发风控阻断。
- [ ] **场景五：日志终端探针穿透验证**
  * **操作**：在 Web 控台日志终端里，找到最近一次调用大模型复盘的日志行并点击。
  * **期望**：系统弹出一个半透明磨砂物理弹窗，完美展示高亮格式化后的 JSON 报文（包含了送给 DeepSeek 的 QQQ 股价趋势、OFI 挂单量等完整时序特征 Prompt），使系统底层通信在交易员面前 100% 透明。

---

## 六、 总结：架构的核心量化哲学

> [!NOTE]
> **一个健康的系统，越简单越可控**。

我们通过放弃对海量期权合约的摆盘和逐笔长连接订阅，将系统行情订阅开销直接压减 **$96.4\%$**，仅保留 3 个配额，完美绕过了富途官方的物理限制。我们将高风险的计算和对冲预测沙盒限制在纯前端 React 内存中，消除了物理写库污染。

这套架构以克制、优雅的设计，提供了一个具备生产级别稳定性、极低硬件开销、同时又极度 Premiums 的个人量化监控系统。所有代码的编写必须在这个设计框架下严格演进。
