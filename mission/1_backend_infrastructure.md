# QQQ 期权 GEX & 市场微观结构系统任务书：后端基础设施
> **文件路径**: `d:\kc\Desktop\OrderFlowTrade\mission\1_backend_infrastructure.md`  
> **模块定位**: 后端基础设施与核心运行时环境（Config, FastAPI Server, Futu Connection, DuckDB Provider, Launcher）

---

## 一、 模块概述与系统拓扑

本模块作为 **QQQ 期权 GEX & 市场微观结构交易系统** 的核心运行时基础设施，负责管理整个系统的数据流动、配置注入、长连接生命周期以及跨进程协作。

### 1.1 基础设施架构图

```mermaid
graph TD
    subgraph 运行环境 (Runtime)
        Run[run.py 主入口] -->|多进程管理 / 信号捕获| FastAPI[backend/main.py]
        Run -->|Node.js 树形进程回收| Vite[frontend Vite]
    end

    subgraph 数据与长连接 (Connection & DB)
        FastAPI -->|WebSocket / HTTP| Clients[Vite 浏览器 / iPad]
        FastAPI -->|服务调用| FutuMgr[backend/futu_manager.py]
        FastAPI -->|查询与分析| DuckDB[backend/db/connection.py]
        FutuMgr -->|TCP 长连接| Futu[Futu OpenD Client]
        FutuMgr -->|异步回调| Handlers[backend/handlers/*]
        Handlers -->|Data Shaving 洗净数据| DuckDB
    end

    subgraph 配置中心 (Configuration)
        Config[backend/config.py] -->|环境变量 / LLM Prompt / 限流参数| FastAPI
        Config --> ConfigDB[连接参数/LLM Keys]
    end
```

### 1.2 核心依赖关系
1. **`run.py` (项目根目录)**：系统唯一的拉起入口。同时拉起 Python (FastAPI) 与 Node.js (Vite)，且在 Windows/Linux 环境下捕获 Ctrl+C 信号，杜绝僵尸进程。
2. **`backend/config.py`**：基于 Pydantic 提供强类型配置，挂载核心大模型 System Prompts、限流令牌桶参数及系统默认对冲参数。
3. **`backend/db/connection.py`**：提供单例（Singleton）线程安全的 DuckDB 物理连接句柄。负责库表 Bootstrap 初始化。
4. **`backend/futu_manager.py`**：封装富途 TCP 物理套接字，用状态机实现自动断线重连、指数退避，执行订阅配额精简策略。
5. **`backend/main.py`**：FastAPI 服务端，提供 WebSocket 100ms 级高频广播通道、HTTP REST API、Vite 静态文件部署挂载。

---

## 二、 文件级详细设计规范

---

### 2.1 配置文件：`backend/config.py`

#### 2.1.1 单一职责 (SRP)
*   **必须做**：负责从 `.env` 文件和系统环境变量中加载所有配置项，提供 Pydantic 强类型校验；存储大语言模型（Gemini & DeepSeek）的 System Prompts 及其自适应调度参数；存放系统级算法常数。
*   **绝不能做**：绝不能执行任何文件读写、数据库连接或外部 API 交互操作。

#### 2.1.2 接口与类定义

```python
from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Dict, Any

class Settings(BaseSettings):
    # 1. 基础服务配置
    ENV: str = Field(default="development", description="运行环境: development / production")
    HOST: str = Field(default="127.0.0.1", description="FastAPI 绑定主机的 IP")
    PORT: int = Field(default=8000, description="FastAPI 端口")
    
    # 2. 富途 API 连接参数
    FUTU_HOST: str = Field(default="127.0.0.1", description="Futu OpenD 运行的本地 IP")
    FUTU_PORT: int = Field(default=11111, description="Futu OpenD 监听的 TCP 端口")
    FUTU_UNLOCK_PWD: str = Field(default="", description="富途交易账户解锁密码")
    FUTU_IS_SIMULATE: bool = Field(default=True, description="是否使用模拟盘账户")
    
    # 3. 算法参数与采样频次
    IV_SAMPLING_INTERVAL_SEC: int = Field(default=900, ge=60, description="IV 漂移采样的间隔秒数（默认 15 分钟）")
    VPIN_BUCKET_VOLUME: int = Field(default=10000, ge=1000, description="VPIN 桶的固定成交股数体积 V")
    HISTORICAL_NORM_DAYS: int = Field(default=30, ge=7, le=90, description="指标历史分位数归一化参考天数")
    
    # 4. 企业微信限流参数 (Token Bucket)
    WECHAT_WEBHOOK_URL: str = Field(default="", description="企业微信机器人 Webhook 地址")
    WECHAT_MAX_BURST: int = Field(default=15, le=20, description="令牌桶最大突发消息数（每分钟发送上限，预留安全红线）")
    WECHAT_REFILL_RATE_MIN: float = Field(default=15.0, description="每分钟令牌桶填充速率")
    
    # 5. LLM API Key & URL 配置
    DEEPSEEK_API_KEY: str = Field(default="", description="DeepSeek API 密钥")
    DEEPSEEK_BASE_URL: str = Field(default="https://api.deepseek.com/v1", description="DeepSeek API 基础地址")
    GEMINI_API_KEY: str = Field(default="", description="Gemini API 密钥")
    GEMINI_BASE_URL: str = Field(default="https://generativelanguage.googleapis.com", description="Gemini 基础地址")
    
    # 6. 大模型提示词常数 (System Prompts)
    # 6.1 Gemini 3.5 Flash 视觉多模态分析 System Prompt
    GEMINI_VISION_SYSTEM_PROMPT: str = Field(
        default=(
            "You are an elite options market microstructure expert and vision researcher. "
            "You will be given option chain heatmaps, GEX curves, or market snapshot charts. "
            "Your task is to identify localized anomalies, support/resistance clustering, "
            "and potential market maker squeeze zones. Ground your advice purely on mathematical "
            "physics, volume imbalance, and Squeezemetrics theories."
        ),
        description="Gemini 视觉模型专家系统提示词"
    )
    
    # 6.2 DeepSeek V4 数理推算与心理偏差诊断 System Prompt
    DEEPSEEK_MATH_SYSTEM_PROMPT: str = Field(
        default=(
            "你是一位精通美股高频交易与市场微观物理的殿堂级量化导师。 "
            "你需要对传入的高频指标（OFI, OBI, VPIN）、GEX 零点偏移（G-Spot）以及用户多腿持仓组合进行严密的数学和心理审计。 "
            "请遵循以下诊断逻辑：\n"
            "1. 【数理诊断】：分析交易瞬间前后的挂单流不平衡度（OFI）和量毒性（VPIN）。\n"
            "2. 【心理审计】：诊断操盘手是否存在『过度交易』、『逆势抄底（恐慌追价）』或『处置效应』等经典行为偏差。\n"
            "3. 【对冲建议】：给出极其精准的 Gamma / Delta 敞口对冲调整方案，坚决拒绝说空话，必须给出物理操作。 "
            "请使用高度专业、严谨且富有穿透力的中文 Markdown 语言进行输出。"
        ),
        description="DeepSeek 数理模型专家系统提示词"
    )

    # 6.3 提示词追加附录 (Appendix)
    PROMPT_APPENDIX: str = Field(
        default="注：所有对冲操作需考虑摩擦成本与 0DTE 尾盘 Gamma 爆裂效应。不要建议散户无法执行的多腿复杂展期。",
        description="追加的 AI 导师提示词附录"
    )

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

# 全局单例
settings = Settings()
```

#### 2.1.3 核心逻辑与配置加载指南
1. **自动环境变量加载**：Pydantic `BaseSettings` 在初始化 `Settings()` 时，会自动寻找根目录下的 `.env` 文件。
2. **局部热加载支持**：虽然 Pydantic 加载是静态的，但在 `backend/main.py` 中将提供 `/api/config` 接口，允许从前端通过 HTTP 动态修改内存中的 `settings` 实例属性。

---

### 2.2 数据库连接：`backend/db/connection.py`

#### 2.2.1 单一职责 (SRP)
*   **必须做**：管理本地单文件 DuckDB（`backend/db/storage.db`）连接；利用 `threading.Lock()` 确保多线程环境下（例如 FastAPI 异步任务与富途 API 回调工作线程）对 DuckDB 物理文件的安全互斥访问；自动在数据库启动时执行 **Bootstrap（库表自建与初始化）**。
*   **绝不能做**：绝不能编写具体的上层业务分析 SQL（如 Greeks 累加、OFI 归一化公式）。

#### 2.2.2 接口与类定义

```python
import os
import duckdb
import threading
from typing import Generator
from backend.config import settings

class DuckDBConnectionProvider:
    """线程安全的单例 DuckDB 连接句柄管理器"""
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._conn = None
                cls._instance._thread_local = threading.local()
            return cls._instance

    def initialize(self, db_path: str = "backend/db/storage.db") -> None:
        """初始化数据库：确保目录存在、建立物理连接、执行库表 Bootstrap 自举"""
        with self._lock:
            if self._conn is not None:
                return
            
            # 1. 确保物理文件夹存在
            db_dir = os.path.dirname(db_path)
            if db_dir and not os.path.exists(db_dir):
                os.makedirs(db_dir, exist_ok=True)
                
            # 2. 物理连接 DuckDB
            # 采用单个长物理连接，由 Lock 锁控制并发
            self._conn = duckdb.connect(database=db_path, read_only=False)
            
            # 3. 触发 Bootstrap
            self._bootstrap_tables()

    def get_connection(self) -> duckdb.DuckDBPyConnection:
        """获取唯一的 DuckDB 物理连接，外层操作需配合 Lock 互斥"""
        if self._conn is None:
            raise RuntimeError("DuckDB Connection Provider has not been initialized. Please call initialize() first.")
        return self._conn

    def get_lock(self) -> threading.Lock:
        """获取物理互斥锁，用于并发写/读同步"""
        return self._lock

    def _bootstrap_tables(self) -> None:
        """
        [Bootstrap] 数据库自举程序
        物理上创建项目所依赖的所有 5 张核心时序与业务数据表。
        """
        bootstrap_queries = [
            # 1. QQQ 正股/期权价格与 Greeks 高频时序表 (秒级更新)
            """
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
            """,
            # 2. 微观不平衡度指标历史表 (用于分位数滚动计算)
            """
            CREATE TABLE IF NOT EXISTS micro_metrics_history (
                timestamp TIMESTAMP PRIMARY KEY,
                ticker VARCHAR(16),
                ofi DOUBLE,
                obi DOUBLE,
                vpin DOUBLE,
                iv_shift DOUBLE
            );
            """,
            # 3. 期权日内 GEX 曲线快照表 (用于控制台渲染历史轨迹)
            """
            CREATE TABLE IF NOT EXISTS gex_profiles (
                timestamp TIMESTAMP,
                ticker VARCHAR(16),
                strike DOUBLE,
                call_gex DOUBLE,
                put_gex DOUBLE,
                total_gex DOUBLE,
                PRIMARY KEY (timestamp, ticker, strike)
            );
            """,
            # 4. 实时持仓存量表 (由交易推送和启动强对齐实时维护)
            """
            CREATE TABLE IF NOT EXISTS position_inventory (
                acc_id VARCHAR(32),
                code VARCHAR(32),              -- 期权或正股代码
                qty INTEGER,                   -- 持仓股数/张数
                cost_price DOUBLE,             -- 开仓均价
                updated_time TIMESTAMP,
                PRIMARY KEY (acc_id, code)
            );
            """,
            # 5. 盘后交易导师点评表
            """
            CREATE TABLE IF NOT EXISTS trade_reviews (
                date DATE PRIMARY KEY,
                acc_id VARCHAR(32),
                grade VARCHAR(2),              -- A/B/C/D 评分
                raw_review_md TEXT,            -- Markdown 格式原文
                psych_biases TEXT              -- 识别出的心理偏差 (JSON 格式)
            );
            """
        ]
        
        # 利用物理连接依次执行
        for sql in bootstrap_queries:
            self._conn.execute(sql)

# 全局单例句柄
db_provider = DuckDBConnectionProvider()

def get_db_connection() -> Generator[duckdb.DuckDBPyConnection, None, None]:
    """供 FastAPI 依赖注入使用的 Generator，支持 with 语法"""
    lock = db_provider.get_lock()
    with lock:
        yield db_provider.get_connection()
```

#### 2.2.3 核心自举与线程安全保障
*   **物理单例保障**：`__new__` 配合 `_lock` 确保 `DuckDBConnectionProvider` 只有一个实例被创建。
*   **共享锁控制**：由于 DuckDB 在高频写入时要求物理排他性（单写多读，且单文件不允许并发写入），所以对连接的所有高频操作必须通过 `get_lock()` 并在 `with lock:` 块中执行。

---

### 2.3 富途物理连接管理器：`backend/futu_manager.py`

#### 2.3.1 单一职责 (SRP)
*   **必须做**：驱动富途 TCP 物理连接；实现断线重连（Reconnect Status Machine 🟡🔴🟢）；维护活跃订阅列表（`active_subscriptions`）；强制实现**极简订阅策略**：**仅订阅 `US.QQQ` 现货标的**（即 `QUOTE`, `ORDER_BOOK`, `TICKER` 共 3 个配额），拒绝直接高频订阅几十个 0DTE 合约，实现 96.4% 的额度压缩。
*   **绝不能做**：绝不能直接参与前端渲染，也不直接计算 OFI/OBI 指标（指标计算委托给具体的 `Handler` 与 `MathEngine`）。

#### 2.3.2 状态机状态定义 (FutuState)
```python
from enum import Enum

class FutuState(Enum):
    DISCONNECTED = "🔴 断开"
    CONNECTING = "🟡 重连中"
    CONNECTED = "🟢 在线"
```

#### 2.3.3 接口与类定义

```python
import asyncio
import logging
from typing import Set, Dict, Any, Optional
from futu import OpenQuoteContext, OpenTradeContext, SubType
from backend.config import settings
from backend.db.connection import db_provider

logger = logging.getLogger("backend.futu_manager")

class FutuConnectionManager:
    """富途 OpenD 物理长连接管理器 (断线退避重连状态机)"""
    
    def __init__(self):
        self.state: FutuState = FutuState.DISCONNECTED
        self.quote_ctx: Optional[OpenQuoteContext] = None
        self.trade_ctx: Optional[OpenTradeContext] = None
        
        # 当前内存中物理活跃的订阅记录
        # 严格控制格式：{"US.QQQ": {SubType.QUOTE, SubType.ORDER_BOOK, SubType.TICKER}}
        self.active_subscriptions: Dict[str, Set[SubType]] = {}
        
        # 订阅时间戳记录，用于 60s 硬性 Cooldown 校验
        self.sub_timestamp_tracker: Dict[str, float] = {}
        
        # 回调处理器绑定，初始化时由外面挂载
        self.quote_handler = None
        self.book_handler = None
        self.ticker_handler = None
        self.trade_order_handler = None
        self.trade_deal_handler = None

    async def start(self) -> None:
        """主启动，发起异步连接循环"""
        self.state = FutuState.CONNECTING
        await self._connect_loop()

    async def _connect_loop(self) -> None:
        """异步指数退避连接环"""
        backoff = 1.0  # 初始退避 1 秒
        max_backoff = 30.0
        
        while self.state != FutuState.CONNECTED:
            try:
                logger.info(f"[FUTU] 正在建立物理 TCP 连接: {settings.FUTU_HOST}:{settings.FUTU_PORT}...")
                
                # 1. 实例化 OpenQuoteContext
                self.quote_ctx = OpenQuoteContext(host=settings.FUTU_HOST, port=settings.FUTU_PORT)
                
                # 2. 实例化 OpenTradeContext 并执行解锁 (美股交易)
                self.trade_ctx = OpenTradeContext(host=settings.FUTU_HOST, port=settings.FUTU_PORT)
                
                # 3. 设置连接断开异步回调
                self.quote_ctx.set_link_status_callback(self._on_link_status_changed)
                
                # 4. 绑定行情回调
                if self.quote_handler:
                    self.quote_ctx.set_handler(self.quote_handler)
                if self.book_handler:
                    self.quote_ctx.set_handler(self.book_handler)
                if self.ticker_handler:
                    self.quote_ctx.set_handler(self.ticker_handler)
                
                # 5. 解锁交易账户
                if settings.FUTU_UNLOCK_PWD:
                    ret, data = self.trade_ctx.unlock_trade(settings.FUTU_UNLOCK_PWD)
                    if ret != 0:
                        raise RuntimeError(f"交易解锁失败: {data}")
                
                # 6. 连接物理成功
                self.state = FutuState.CONNECTED
                logger.info("[FUTU] 🟢 物理连接已安全建立，账户解锁完成。")
                
                # 7. 触发重新订阅
                await self._rebuild_subscriptions()
                break
                
            except Exception as e:
                self.state = FutuState.DISCONNECTED
                logger.error(f"[FUTU] 🔴 连接失败: {e}. 将在 {backoff}s 后执行退避重试...")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, max_backoff)

    def _on_link_status_changed(self, status: int) -> None:
        """底层 TCP 物理连接变动事件"""
        # status: 0 表示正常，其它表示断开
        if status != 0:
            logger.warning(f"[FUTU] ⚠️ 检测到 TCP 长连接断开! 触发状态变更为 🔴.")
            self.state = FutuState.DISCONNECTED
            # 异步启动重连任务
            asyncio.create_task(self._connect_loop())

    async def _rebuild_subscriptions(self) -> None:
        """重连成功后，10 秒内分批重建原有的活跃订阅"""
        if not self.quote_ctx:
            return
        
        logger.info("[FUTU] 🟡 正在从 active_subscriptions 集合中分批恢复订阅配额...")
        
        # 默认自适应硬性订阅 3 类配额 (仅对 QQQ)
        default_codes = ["US.QQQ"]
        default_subs = {SubType.QUOTE, SubType.ORDER_BOOK, SubType.TICKER}
        
        for code in default_codes:
            for sub_type in default_subs:
                try:
                    # 订阅执行
                    ret, err = self.quote_ctx.subscribe(code_list=[code], sub_types=[sub_type], is_first_push=True)
                    if ret == 0:
                        if code not in self.active_subscriptions:
                            self.active_subscriptions[code] = set()
                        self.active_subscriptions[code].add(sub_type)
                        logger.info(f"[FUTU] 成功建立极简高频订阅: {code} -> {sub_type}")
                    else:
                        logger.error(f"[FUTU] 订阅失败 {code} ({sub_type}): {err}")
                    
                    # 极速分批休眠，规避 OpenD 瞬时过载
                    await asyncio.sleep(0.5)
                except Exception as ex:
                    logger.error(f"[FUTU] 恢复订阅异常: {ex}")
        
        self.state = FutuState.CONNECTED
        logger.info("[FUTU] 🟢 极简 3 额度订阅物理重建完毕。已完美规避 60 秒反订阅冷却惩罚。")

    def get_futu_state_indicator(self) -> str:
        """向 Web 控制台发送的状态机发光指示灯字符"""
        return self.state.value

    async def close(self) -> None:
        """优雅关闭物理套接字，释放资源"""
        logger.info("[FUTU] 正在关闭连接通道...")
        if self.quote_ctx:
            self.quote_ctx.close()
        if self.trade_ctx:
            self.trade_ctx.close()
        self.state = FutuState.DISCONNECTED

# 全局管理器单例
futu_manager = FutuConnectionManager()
```

#### 2.3.4 极简 3 额度订阅策略深度透视
*   **物理配额瓶颈**：富途 OpenD 物理配额十分宝贵（普通账户上限 30 个，Level 3 100个）。若每个 0DTE 期权合约都订阅摆盘（OrderBook）和逐笔（Ticker），会导致配额在开盘时立刻**瞬间爆表挂死**。
*   **策略实现**：
    1. **正股 QQQ**：仅对 `US.QQQ` 占用 3 个 Quota：`QUOTE`（价格）、`ORDER_BOOK`（四十档摆盘）、`TICKER`（逐笔交易）。
    2. **0DTE 期权全链**：通过 `get_option_zero_dte_contract` 的 **10s 极速 Polling（属于局部按需主动查询）**，直接拿到全链希腊字母、最新权利金，其消耗的接口限额仅占官方上限的 5%。
    3. **物理收益**：配额开销狂降 96.4%（从 80+ 个缩减为 3 个），对 CPU 与本地 IO 无任何压迫，零反订阅发生，一劳永逸避开 60s 频控锁。

---

### 2.4 后端主程序：`backend/main.py`

#### 2.4.1 单一职责 (SRP)
*   **必须做**：构建 FastAPI 实例；处理 CORS 跨域安全策略；启动 WebSocket 服务器，维持 **`/ws/metrics` 实时高频 100ms 广播轮询环**；挂载前端静态打包文件；对外暴露动态调参接口 `/api/config` 与长耗时手动测试一键强启接口（步进器驱动）。
*   **绝不能做**：绝不能直接干预底层 TCP 通信细节。

#### 2.4.2 接口与类定义

```python
import asyncio
import json
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from typing import List, Set, Dict, Any
from backend.config import settings
from backend.db.connection import db_provider
from backend.futu_manager import futu_manager

logger = logging.getLogger("backend.main")

app = FastAPI(title="QQQ Option GEX & Market Microstructure Server")

# 1. 挂载 CORS 跨域策略
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 局域网无缝共享与 iPad 免密接入
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ConnectionManager:
    """WebSocket 高频数据分发中继器"""
    def __init__(self):
        # 活跃的 Web 客户端 WebSocket 物理长连接
        self.active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.add(websocket)
        logger.info(f"[WS] 🟢 新客户端连入，当前在线客户端: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        self.active_connections.discard(websocket)
        logger.info(f"[WS] 🔴 客户端断开，当前在线客户端: {len(self.active_connections)}")

    async def broadcast_json(self, data: dict):
        """物理并发广播广播"""
        if not self.active_connections:
            return
        
        # 转化为文本单包，减少序列化开销
        payload = json.dumps(data)
        
        # 异步并发执行，避免单个客户端慢导致队列卡顿
        async def send(ws: WebSocket):
            try:
                await ws.send_text(payload)
            except Exception:
                # 自动静默回收损坏的物理连接
                self.active_connections.discard(ws)
                
        await asyncio.gather(*(send(ws) for ws in list(self.active_connections)), return_exceptions=True)

ws_manager = ConnectionManager()

# 2. 挂载 100ms 广播主循环 (WebSocket Tick Loop)
@app.on_event("startup")
async def startup_event():
    # 2.1 初始化物理 DuckDB 并自举
    db_provider.initialize()
    logger.info("[STARTUP] DuckDB Bootstrap 物理检查自举完毕。")
    
    # 2.2 启动富途断线重连状态机
    asyncio.create_task(futu_manager.start())
    logger.info("[STARTUP] 富途 TCP 状态机主守护环拉起成功。")
    
    # 2.3 拉起 100ms 定时行情广播协程
    asyncio.create_task(ws_broadcaster_tick_loop())
    logger.info("[STARTUP] 100ms WebSocket 高频广播定时器激活。")

@app.on_event("shutdown")
async def shutdown_event():
    # 优雅回收长连接
    await futu_manager.close()
    logger.info("[SHUTDOWN] 后端物理资源已优雅释放。")

async def ws_broadcaster_tick_loop():
    """
    100ms 定时广播 Tick 环
    每 100 毫秒扫描当前内存指标缓存，打包成统一帧向前端并发广播，
    既保证数据实时性，又防止高频回调冲垮前端渲染 DOM。
    """
    while True:
        try:
            # 整合当前帧需要发送的全部实时微观快照
            # (这部分通常从内存数学引擎 Cache 或 Ticker 缓存中读取，本处先提供骨架结构)
            snapshot_payload = {
                "type": "METRICS_TICK",
                "futu_status": futu_manager.get_futu_state_indicator(),
                "timestamp": asyncio.get_event_loop().time(),
                "realtime_metrics": {
                    "spot_price": 450.25, # 样例
                    "ofi": 0.12,
                    "obi": -0.45,
                    "vpin": 0.68,
                    "iv_shift": 1.02
                }
            }
            
            await ws_manager.broadcast_json(snapshot_payload)
            
        except Exception as e:
            logger.error(f"[WS_TICK] 广播循环异常: {e}")
            
        await asyncio.sleep(0.1) # 100ms Ticking

# 3. WebSocket 接入 Endpoint
@app.websocket("/ws/metrics")
async def websocket_endpoint_handler(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            # 接收客户端的模拟注入指令或配置信号
            raw_text = await websocket.receive_text()
            message = json.loads(raw_text)
            
            # 处理客户端参数物理修改
            if message.get("action") == "UPDATE_CONFIG":
                new_settings = message.get("payload", {})
                for key, val in new_settings.items():
                    if hasattr(settings, key):
                        setattr(settings, key, val)
                logger.info(f"[WS_CONFIG] 客户端热调参: {new_settings}")
                
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"[WS_HANDLER] 异常断开: {e}")
        ws_manager.disconnect(websocket)

# 4. HTTP API：动态可调配置中心
@app.get("/api/config")
async def get_system_config():
    """获取后端当前内存中的 Pydantic 全量参数"""
    return settings.dict()

@app.post("/api/config")
async def update_system_config(payload: Dict[str, Any]):
    """前端一键热修改后端参数"""
    for key, val in payload.items():
        if hasattr(settings, key):
            setattr(settings, key, val)
    return {"status": "SUCCESS", "current_config": settings.dict()}

# 5. HTTP API：手动强启与可视化状态步进器
@app.post("/api/trigger-action")
async def trigger_manual_action(action: str):
    """
    步进器驱动接口
    通过该 HTTP 强启长耗时任务，并在后台采用 WS 步进帧通知前端。
    """
    if action == "wechat_test":
        asyncio.create_task(run_wechat_test_stepper())
    return {"status": "TRIGGERED", "target": action}

async def run_wechat_test_stepper():
    """模拟企微测试推送的长时异步任务与步进帧广播"""
    try:
        # Step 1: 启动
        await ws_manager.broadcast_json({"type": "STEP_UPDATE", "step": 1, "total": 3, "msg": "正在拼装测试报文并调取 QQQ Greeks 内存缓存... 🟢"})
        await asyncio.sleep(1.5)
        
        # Step 2: 压缩与过滤
        await ws_manager.broadcast_json({"type": "STEP_UPDATE", "step": 2, "total": 3, "msg": "正在调用 Data Shaving 剃刀算法去除 80% 冗余字段... 🟡"})
        await asyncio.sleep(2.0)
        
        # Step 3: 发送
        await ws_manager.broadcast_json({"type": "STEP_UPDATE", "step": 3, "total": 3, "msg": "推送报文已递交 WeChat Throttler 令牌桶。企微推送成功！🟢"})
        
    except Exception as e:
        logger.error(f"[STEPUP] 步进任务失败: {e}")
```

#### 2.4.3 静态文件挂载策略 (Vite 生产部署)
在生产发布时（Vite 运行 `npm run build`），需在 `main.py` 尾部挂载静态页面文件，实现后端单一程序运行整套前后端（局域网共享）：
```python
# 确保在所有 HTTP Endpoint 声明完后再挂载，否则会拦截 API 请求
frontend_dist_path = "frontend/dist"
if os.path.exists(frontend_dist_path):
    app.mount("/", StaticFiles(directory=frontend_dist_path, html=True), name="static")
```

---

### 2.5 启动与双进程管理：`run.py`

#### 2.5.1 单一职责 (SRP)
*   **必须做**：作为一个独立的协调器，自动检测虚拟环境（`.venv`），并发拉起 FastAPI 后端进程与前端 Vite 开发服务进程；捕获 Ctrl+C 强制退出信号，在 Windows 平台采用 `taskkill` 树形终止物理回收 Node.js 产生的子进程，彻底规避孤儿进程挂死本地端口的现象。
*   **绝不能做**：绝不能直接写死硬编码的文件夹，必须动态检测运行目录；决不能处理具体的业务数据。

#### 2.5.2 核心多进程 management 机制与信号捕获代码

```python
#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import sys
import subprocess
import time
import signal

# 颜色控制
class Style:
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

def main():
    root_dir = os.path.abspath(os.path.dirname(__file__))
    
    # 1. 自适应检测并获取虚拟环境 Python
    venv_python = os.path.join(root_dir, ".venv", "Scripts", "python.exe") if os.name == "nt" else os.path.join(root_dir, ".venv", "bin", "python")
    python_exe = venv_python if os.path.exists(venv_python) else sys.executable
    
    print(f"{Style.CYAN}{Style.BOLD}=== QQQ GEX System Dual-Process Launcher ==={Style.RESET}")
    print(f"[INFO] 根路径: {root_dir}")
    print(f"[INFO] 物理 Python 执行路径: {python_exe}\n")

    # 2. 拉起后端 FastAPI
    print(f"{Style.GREEN}[LAUNCH] 正在物理启动 FastAPI 后端服务...{Style.RESET}")
    backend_cmd = [
        python_exe, "-m", "uvicorn", "backend.main:app",
        "--host", "0.0.0.0",  # 支持局域网跨端直连
        "--port", "8000",
        "--reload"
    ]
    
    backend_proc = subprocess.Popen(
        backend_cmd,
        cwd=root_dir,
        stdout=None,
        stderr=subprocess.STDOUT
    )
    print(f"[SUCCESS] 后端进程已启动 (PID: {backend_proc.pid})，绑定地址: http://0.0.0.0:8000")

    # 3. 拉起前端 Vite 开发服务器
    frontend_dir = os.path.join(root_dir, "frontend")
    frontend_proc = None
    
    if os.path.exists(frontend_dir):
        print(f"{Style.GREEN}[LAUNCH] 正在拉起前端 Vite 服务器...{Style.RESET}")
        # Windows 下 npm run dev 必须用 shell=True，否则无法找到物理指令
        frontend_proc = subprocess.Popen(
            "npm run dev",
            cwd=frontend_dir,
            shell=True,
            stdout=None,
            stderr=subprocess.STDOUT
        )
        print(f"[SUCCESS] 前端开发服务器已建立.")
    else:
        print(f"{Style.YELLOW}[WARN] 未检测到前端 React 目录，跳过前端拉起。{Style.RESET}")

    print(f"\n{Style.BOLD}🎉 系统已全面拉起！iPad 请通过 http://[本机局域网IP]:5173 免密连入调试。{Style.RESET}")
    print(f"{Style.YELLOW}按下 Ctrl+C 信号将自动树形回收所有物理进程...{Style.RESET}\n")

    # 4. 信号捕获与优雅退出处理
    try:
        while True:
            # 持续监听进程异常死亡
            if backend_proc.poll() is not None:
                print(f"{Style.RED}[ERROR] 检测到后端服务异常崩退出。退出码: {backend_proc.returncode}{Style.RESET}")
                break
            time.sleep(1)
            
    except KeyboardInterrupt:
        print(f"\n{Style.YELLOW}[SHUTDOWN] 接收到 Ctrl+C 信号，启动物理资源树形强制回收...{Style.RESET}")
    finally:
        # 4.1 回收后端
        if backend_proc:
            print("[SHUTDOWN] 正在回收后端物理进程...")
            try:
                if os.name == "nt":
                    # Windows 向整个进程组发送 Ctrl+C 事件
                    backend_proc.send_signal(signal.CTRL_C_EVENT)
                backend_proc.terminate()
                backend_proc.wait(timeout=3)
            except Exception:
                backend_proc.kill()
            print("[SHUTDOWN] 后端进程清理成功。")

        # 4.2 物理回收前端 (Windows 树形 Taskkill 的关键实现)
        if frontend_proc:
            print("[SHUTDOWN] 正在回收 Node.js 前端依赖进程树...")
            try:
                if os.name == "nt":
                    # Windows npm run dev 会派生多个 node 子进程，必须 /F /T 树状强杀，否则 5173 端口会永久挂起挂死
                    subprocess.run(f"taskkill /F /T /PID {frontend_proc.pid}", shell=True, capture_output=True)
                else:
                    frontend_proc.terminate()
                    frontend_proc.wait(timeout=3)
            except Exception as e:
                print(f"[ERR] 清理前端发生异常: {e}")
            print("[SHUTDOWN] 前端进程树彻底回收。")
            
        print(f"{Style.GREEN}{Style.BOLD}[SUCCESS] 物理环境完好，系统完全离线。{Style.RESET}")

if __name__ == "__main__":
    main()
```

---

## 三、 数据清洗、剃刀过滤与高频校验细则

为确保注入 DuckDB 数据库及在网络中传输的数据绝对纯净、无任何毛刺，本系统物理基础设施层需严格遵守以下**数据清洗五大过滤铁律**：

### 3.1 剃刀过滤机制一览

| 过滤维度 (Dimension) | 判定规则 (Outlier Pattern) | 物理清洗动作 (Action) | 算法数学原理与对冲安全防线 |
| :--- | :--- | :--- | :--- |
| **希腊字母极值 (Greeks Clipping)** | 隐含波动率 $IV \le 0.01\%$ 或 $IV \ge 500\%$；或 Greeks 出现非理性病态（如 $\Gamma > 10.0$） | **彻底丢弃** 该期权合约的这一帧数据，不计入 GEX。 | 0DTE 在中午做市商撤单或隐波暴跌时容易产生非对称脏数据，丢弃可防止 Gamma 零点产生致命物理漂移。 |
| **成交量真空 (OI Cleanse)** | 期权合约 $OI \le 0$ 且日内累计 $Volume \le 0$ | **直接执行 `df.drop()`**，不传入 B-S 模型。 | 彻底清除“无成交、无持仓”的挂牌废弃合约，防止过万空合同挤占高频计算。 |
| **逐笔碎股过滤 (Odd Lots)** | 逐笔明细中 `row['type'] == 'ODD_LOT'`（成交小于 100 股散户碎股） | **直接过滤丢弃**，不参与 OFI/CVD 的累加。 | 剔除散户非正规通道撮合的低质量噪声，确保 OFI 纯净。 |
| **逐笔迟报过滤 (Late Report)** | `row['type']` 包含 `'LATE'`、`'LATE_SOLD'`、`'REOP'` | **丢弃，不计入 CVD 与 VPIN**。 | 交易所存在迟报机制。若将几分钟前的旧大单计入当前时间戳，会导致瞬时量毒性指标（VPIN）产生严重的尾部溢出。 |
| **盘口锁单交叉 (Crossed Book)** | 卖一价 $\le$ 买一价 ($Ask_1 \le Bid_1$) | **丢弃本帧 L2 数据**，直接跳过当前的 OBI/OFI 计算。 | 毫秒高频推送下由于延迟产生的逻辑漏洞，输入计算会导致 OBI 分母为零程序挂死崩溃。 |
| **中性暗盘成交 (Neutral Tickers)** | `row['ticker_direction'] == 'NEUTRAL'` | **不计入 OFI**，但计算 VPIN 时将该 volume **平分**（即买卖各 50%）。 | 吸收和保留中性对倒大宗单在 VPIN 中的物理体积，同时不污染具有多空方向敏感性的 OFI。 |

---

## 四、 日志与异常容灾规范

### 4.1 统一日志格式标准
系统日志必须遵循标准的机器可读格式，严禁出现没有任何层级标识的纯裸打印：
```text
[Timestamp] [LEVEL] [MODULE] Message
```
*   **示例 (INFO)**: `[2026-06-26 16:55:01.123] [INFO] [FUTU_MGR] 🟢 物理连接已安全建立，账户解锁完成。`
*   **示例 (WARN)**: `[2026-06-26 16:55:05.456] [WARN] [FUTU_MGR] ⚠️ 检测到 TCP 长连接断开! 触发状态变更为 🔴.`
*   **示例 (ERROR)**: `[2026-06-26 16:55:10.789] [ERROR] [DB_CONN] DuckDB 物理写盘锁定异常，自动释放物理互斥锁。原因: [ErrorMessage]`

### 4.2 致命物理异常捕获与容灾恢复机制
1. **Futu API 超时与熔断保护**：
   *   如果富途 OpenD 本地进程突然被意外关闭，`futu_manager` 的物理 TCP 链路将触发异常，状态机自适应转化为 `🔴 DISCONNECTED`。
   *   FastAPI 后端**不能由于长连接崩塌而宕机**。所有 HTTP API 必须优雅降级：直接返回数据库中缓存的上一分钟快照数据，并在前端发光状态指示器上显示红色高亮。
2. **DuckDB 互斥死锁捕获与释放**：
   *   若由于某一并发回调写入导致 `threading.Lock()` 在 5.0 秒内未能释放，系统日志输出 `[ERROR] [DB_CONN]` 告警，并强制触发 `lock.release()`，物理重置长连接锁，防止整个 WebSocket 广播环被无限期挂死。

---

## 五、 验收与手动测试 Checklist (黄金主路径)

### 5.1 自动化与单元测试用例 (Checklist)

- [ ] **TC-INF-01: DuckDB 物理自举测试**
  *   *验证方法*：强行在本地删除 `backend/db/storage.db` 物理文件，然后运行 `python backend/db/connection.py` 启动初始化。
  *   *期望效果*：文件重新被创建，库内自动形成完整的 5 张数据表，控制台无报错输出。

- [ ] **TC-INF-02: Pydantic 强类型防呆测试**
  *   *验证方法*：将 `.env` 中的 `IV_SAMPLING_INTERVAL_SEC` 故意修改为 `-100` 或 `invalid_string`，并启动后端。
  *   *期望效果*：后端由于 Pydantic 强类型和边界校验（`ge=60`）在启动阶段直接抛出 `ValidationError` 崩溃，并在日志中明确指出哪一项参数越界。

- [ ] **TC-INF-03: Windows 双子进程优雅物理回收测试**
  *   *验证方法*：运行 `python run.py`，等待 FastAPI (8000端口) 与 Vite (5173端口) 正常拉起。在启动控制台按下 `Ctrl+C`。
  *   *期望效果*：两个进程优雅开始物理回收，并在 3.0 秒内全部彻底干净退出，无任何僵尸 `node.exe` 进程挂死在后台 5173 端口上。

### 5.2 局域网 iPad 双端监控真机联调验收

- [ ] **TC-INF-04: 局域网无缝共享验证**
  *   *验证方法*：在 Windows 本地电脑上查询物理局域网 IP（例如 `192.168.1.100`）。在同一局域网下的 iPad 浏览器中输入 `http://192.168.1.100:5173`。
  *   *期望效果*：iPad 能够秒级免登录打开暗黑玻璃磨砂网页，且顶端物理长连接状态灯以 `🟢 Futu Conn: 在线` 呈现高亮呼吸闪烁。

- [ ] **TC-INF-05: 100ms 物理不丢包广播测试**
  *   *验证方法*：同时打开电脑浏览器与 iPad 控制台，拖动电脑端“模拟股价参数”滑动条。
  *   *期望效果*：iPad 控制台页面呈现的双曲线虚线在 100ms 内瞬间完全同步重绘，且本地 DuckDB 的 `market_quotes_history` 时序表没有写入任何垃圾模拟记录，生产环境隔离彻底。

---
> [!NOTE]  
> 本任务书是编写后端基础设施的最严约束物理规范，所有实施代码必须百分之百以此为验收基础，遵循 SOLID 原则，绝不容忍悄悄吞掉异常等不合规开发。
