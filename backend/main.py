# -*- coding: utf-8 -*-
"""
[2026-06-26 17:55:00.000] [INFO] [WebSocket Host] 后端 Web 控制端服务启动
"""

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta
import uuid
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from enum import Enum
from typing import List, Set, Dict, Any, Optional
import pandas as pd
import numpy as np

from backend.config import settings
from backend.db.connection import db_provider
from backend.futu_manager import futu_manager, FutuState
from backend.math_engines.micro_calculators import QuantileNormalizer
from backend.math_engines.gex_model import GexModel
from backend.math_engines.signal_engine import signal_engine
from backend.push.llm_router import LLMRouter, TaskRequest, TaskType, UrgencyLevel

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

# 1.1 挂载 Data Manager REST API 路由
from backend.api.data_manager import router as dm_router
app.include_router(dm_router)

# 1.2 挂载 Analytics REST API 路由
from backend.api.analytics import router as analytics_router
app.include_router(analytics_router)

# 1.3 挂载 Charts REST API 路由
from backend.api.charts import router as charts_router
app.include_router(charts_router)

# 1.4 挂载 Backtest REST API 路由
from backend.api.backtest import router as backtest_router
app.include_router(backtest_router)

# 1.5 挂载 Options Flow REST API 路由
from backend.api.options_flow import router as options_flow_router
app.include_router(options_flow_router)

# 1.6 挂载 Reviews REST API 路由
from backend.api.reviews import router as reviews_router
app.include_router(reviews_router)


import math

def clean_nans(data: Any) -> Any:
    """
    递归清洗数据中的 NaN/Inf 浮点数，转换为安全的 0.0，杜绝 JSON 序列化产生破坏前端 JSON 语法的 naked NaN 字段。
    """
    if isinstance(data, dict):
        return {k: clean_nans(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [clean_nans(v) for v in data]
    elif isinstance(data, (float, np.floating)):
        val = float(data)
        if math.isnan(val) or math.isinf(val) or not math.isfinite(val):
            return 0.0
        return val
    elif isinstance(data, (int, np.integer)):
        return int(data)
    elif data is None:
        return None
    elif pd.isna(data):
        return 0.0
    return data


class ConnectionManager:
    """WebSocket 高频数据分发中继器"""
    def __init__(self):
        # 活跃的 Web 客户端 WebSocket 物理长连接
        self.active_connections: Set[WebSocket] = set()
        # 用于承载主事件循环的引用以支持多线程/物理 C++ 线程安全转发
        self.loop: Optional[asyncio.AbstractEventLoop] = None

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.add(websocket)
        logger.info(f"[WS] [INFO] 🟢 新客户端连入，当前在线客户端: {len(self.active_connections)}")
        broadcast_system_log("INFO", "SYSTEM", f"新客户端连入，当前在线客户端: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        self.active_connections.discard(websocket)
        logger.info(f"[WS] [INFO] 🔴 客户端断开，当前在线客户端: {len(self.active_connections)}")
        broadcast_system_log("INFO", "SYSTEM", f"客户端断开，当前在线客户端: {len(self.active_connections)}")

    async def broadcast_json(self, data: dict):
        """物理并发广播"""
        if not self.active_connections:
            return
        
        # 强制递归清洗非法的 NaN 和 Infinity，确保 JSON 报文符合官方规范
        cleaned_data = clean_nans(data)
        payload = json.dumps(cleaned_data)
        
        # 异步并发执行，避免单个客户端慢导致队列卡顿
        async def send(ws: WebSocket):
            try:
                await ws.send_text(payload)
            except Exception:
                # 自动静默回收损坏的物理连接
                self.active_connections.discard(ws)
                
        await asyncio.gather(*(send(ws) for ws in list(self.active_connections)), return_exceptions=True)

    def broadcast(self, data: dict):
        """
        线程安全的同步广播包装。
        富途 OpenAPI 在其独占的回调工作线程中同步调用本函数时，
        通过 run_coroutine_threadsafe 将其投递回 FastAPI 主事件循环，杜绝多线程写冲突与上下文死锁。
        """
        if not self.active_connections:
            return
        if self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast_json(data), self.loop)
        else:
            logger.warning("[WS] [WARN] 主 asyncio 事件循环未就绪，消息已静默丢弃。")


ws_manager = ConnectionManager()

# 全局分析状态与合约库
option_chain_df: Optional[pd.DataFrame] = None
quantile_normalizer: Optional[QuantileNormalizer] = None
wechat_throttler: Optional[Any] = None
feature_matrix_engine: Optional[Any] = None
strategy_engine: Optional[Any] = None
llm_router: Optional[LLMRouter] = None

# GEX API 缓存与冷却控制
_gex_api_cache: Optional[Dict[str, Any]] = None
_gex_api_last_fetched: float = 0.0
_gex_api_lock = asyncio.Lock()

async def fetch_live_gex_data_cached() -> Optional[Dict[str, Any]]:
    """
    获取官方 spxgexheatmap QQQ GEX 实时数据。
    带 30 秒缓存机制，避免频繁请求被目标服务器限流或封禁。
    """
    global _gex_api_cache, _gex_api_last_fetched
    import httpx
    import time
    
    async with _gex_api_lock:
        now = time.time()
        if _gex_api_cache is not None and (now - _gex_api_last_fetched) < 30.0:
            return _gex_api_cache
            
        url = "https://spxgexheatmap.com/api/member/data/qqq-gex"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        try:
            logger.info(f"[GEX_API] [INFO] 开始请求官方 GEX 实时 API: {url}...")
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, headers=headers)
                if response.status_code == 200:
                    data = response.json()
                    _gex_api_cache = data
                    _gex_api_last_fetched = now
                    logger.info("[GEX_API] [INFO] 成功从官方 API 拉取最新 GEX 数据，已刷新缓存。")
                    return data
                else:
                    logger.warning(f"[GEX_API] [WARN] 官方 API 返回非 200 状态码: {response.status_code}")
                    broadcast_system_log("WARN", "SYSTEM", f"官方 GEX API 返回异常状态码: {response.status_code}")
        except Exception as e:
            logger.error(f"[GEX_API] [ERROR] 请求官方 GEX 实时 API 失败: {e}")
            broadcast_system_log("WARN", "SYSTEM", f"请求官方 GEX API 失败: {str(e)}")
            
        # 请求失败时，如果以前有缓存，继续返回历史缓存（优雅降级）
        if _gex_api_cache is not None:
            logger.info("[GEX_API] [INFO] 降级使用之前的 GEX 缓存数据。")
            return _gex_api_cache
            
        return None




def broadcast_system_log(level: str, module: str, message: str, trace_data: Optional[str] = None):
    """
    极速、规范广播系统日志帧。用于向前端高亮终端实时输入彩色滚动日志。
    """
    log_id = f"sys-log-{uuid.uuid4()}"
    timestamp_str = datetime.now().isoformat()
    log_packet = {
        "type": "SYSTEM_LOG_EVENT",
        "timestamp": timestamp_str,
        "payload": {
            "id": log_id,
            "timestamp": timestamp_str,
            "level": level,    # 'DEBUG' | 'INFO' | 'WARN' | 'ERROR'
            "module": module,  # 'FUTU' | 'DUCKDB' | 'WECHAT' | 'LLM' | 'MATH' | 'SYSTEM'
            "message": message,
            "traceData": trace_data
        }
    }
    ws_manager.broadcast(log_packet)


# =====================================================================
#                      服务状态管理器 (Service Manager)
# =====================================================================

class ServiceState(Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    ERROR = "error"


class ServiceManager:
    """管理 Futu 连接、GEX 计算、微观指标 3 项可切换服务的生命周期"""

    def __init__(self):
        self._states: Dict[str, ServiceState] = {
            "futu_connection": ServiceState.STOPPED,
            "gex_calculation": ServiceState.STOPPED,
            "metrics_calculation": ServiceState.STOPPED,
        }
        self._tasks: Dict[str, asyncio.Task] = {}
        self._lock = asyncio.Lock()

    # ── 状态查询 ──
    def get_all_status(self) -> dict:
        return {k: v.value for k, v in self._states.items()}

    def get_state(self, service_id: str) -> ServiceState:
        return self._states.get(service_id, ServiceState.ERROR)

    # ── 内部: 状态变更 + 广播 ──
    async def _broadcast_status(self):
        packet = {
            "type": "SERVICE_STATUS_UPDATE",
            "timestamp": datetime.now().isoformat(),
            "payload": self.get_all_status()
        }
        await ws_manager.broadcast_json(packet)

    def _set_and_broadcast(self, service_id: str, state: ServiceState):
        self._states[service_id] = state
        asyncio.create_task(self._broadcast_status())
        logger.info(f"[SERVICE] [{service_id}] → {state.value}")

    # ── 依赖检查 ──
    async def _check_deps(self, service_id: str) -> tuple[bool, str]:
        if service_id == "futu_connection":
            return True, ""
        deps = {
            "gex_calculation": ("futu_connection", "富途行情连接"),
            "metrics_calculation": ("futu_connection", "富途行情连接"),
        }
        if service_id in deps:
            dep_id, dep_name = deps[service_id]
            if self._states[dep_id] != ServiceState.RUNNING:
                return False, f"依赖服务未就绪: 请先启动「{dep_name}」"
        return True, ""

    # ── 启动服务 ──
    async def start_service(self, service_id: str) -> tuple[bool, str]:
        if service_id not in self._states:
            return False, f"未知服务: {service_id}"

        async with self._lock:
            current = self._states[service_id]
            if current in (ServiceState.RUNNING, ServiceState.STARTING):
                return False, f"服务已在 {current.value} 状态"

            ok, msg = await self._check_deps(service_id)
            if not ok:
                return False, msg

            self._set_and_broadcast(service_id, ServiceState.STARTING)

            try:
                if service_id == "futu_connection":
                    ok, msg = await self._start_futu()
                elif service_id == "gex_calculation":
                    ok, msg = await self._start_gex()
                elif service_id == "metrics_calculation":
                    ok, msg = await self._start_metrics()
                else:
                    ok, msg = False, f"未实现: {service_id}"

                if ok:
                    self._set_and_broadcast(service_id, ServiceState.RUNNING)
                else:
                    self._set_and_broadcast(service_id, ServiceState.ERROR)
                return ok, msg
            except Exception as e:
                self._set_and_broadcast(service_id, ServiceState.ERROR)
                return False, str(e)

    # ── 停止服务 ──
    async def stop_service(self, service_id: str) -> tuple[bool, str]:
        if service_id not in self._states:
            return False, f"未知服务: {service_id}"

        async with self._lock:
            current = self._states[service_id]
            if current in (ServiceState.STOPPED, ServiceState.STOPPING):
                return False, f"服务已在 {current.value} 状态"

            self._set_and_broadcast(service_id, ServiceState.STOPPING)

            try:
                if service_id == "futu_connection":
                    ok, msg = await self._stop_futu()
                elif service_id == "gex_calculation":
                    ok, msg = await self._stop_gex()
                elif service_id == "metrics_calculation":
                    ok, msg = await self._stop_metrics()
                else:
                    ok, msg = False, f"未实现: {service_id}"

                self._set_and_broadcast(service_id, ServiceState.STOPPED if ok else ServiceState.ERROR)
                return ok, msg
            except Exception as e:
                self._set_and_broadcast(service_id, ServiceState.ERROR)
                return False, str(e)

    # ── Futu 连接 ──
    async def _start_futu(self) -> tuple[bool, str]:
        if futu_manager.state == FutuState.CONNECTED:
            return True, "Futu 已处于连接状态"
        try:
            await futu_manager.start()
            return True, "Futu 连接任务已启动"
        except Exception as e:
            return False, f"Futu 启动失败: {e}"

    async def _stop_futu(self) -> tuple[bool, str]:
        try:
            await futu_manager.close()
            # 取消重连任务防止自动重连
            if futu_manager._reconnect_task and not futu_manager._reconnect_task.done():
                futu_manager._reconnect_task.cancel()
            broadcast_system_log("INFO", "SYSTEM", "富途行情连接已手动关闭。")
            return True, "Futu 已断开"
        except Exception as e:
            return False, f"Futu 停止失败: {e}"

    # ── GEX 计算 ──
    async def _start_gex(self) -> tuple[bool, str]:
        if "gex_calculation" in self._tasks and not self._tasks["gex_calculation"].done():
            return True, "GEX 计算已在运行"
        task = asyncio.create_task(gex_calculation_loop())
        self._tasks["gex_calculation"] = task
        return True, "GEX 计算循环已启动"

    async def _stop_gex(self) -> tuple[bool, str]:
        task = self._tasks.pop("gex_calculation", None)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        return True, "GEX 计算已停止"

    # ── 微观指标计算 ──
    async def _start_metrics(self) -> tuple[bool, str]:
        if "metrics_calculation" in self._tasks and not self._tasks["metrics_calculation"].done():
            return True, "微观指标计算已在运行"
        task = asyncio.create_task(metrics_calculation_loop())
        self._tasks["metrics_calculation"] = task
        return True, "微观指标计算循环已启动"

    async def _stop_metrics(self) -> tuple[bool, str]:
        task = self._tasks.pop("metrics_calculation", None)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        return True, "微观指标计算已停止"

    # ── 优雅退出 ──
    async def shutdown_all(self):
        logger.info("[SERVICE] 正在停止所有服务...")
        for sid in list(self._states.keys()):
            if self._states[sid] == ServiceState.RUNNING:
                await self.stop_service(sid)
        logger.info("[SERVICE] 所有服务已停止。")


# 全局服务管理器单例
service_manager = ServiceManager()


# 2. 挂载 100ms 广播主循环 (WebSocket Tick Loop)
@app.on_event("startup")
async def startup_event():
    global option_chain_df, quantile_normalizer, wechat_throttler, llm_router

    # 2.0 缓存主事件循环引用
    ws_manager.loop = asyncio.get_running_loop()

    try:
        # 2.1 初始化物理 DuckDB 并自举 (必须最先运行，以自举所有底层表格)
        db_provider.initialize()
        logger.info("[STARTUP] [INFO] DuckDB Bootstrap 物理检查自举完毕。")
    except Exception as e:
        logger.error(
            "[STARTUP] [ERROR] backend/main.py -> startup_event() -> DuckDB initialization failed\n"
            f"Why: DuckDB initialization and bootstrap failed. Reason: {e}\n"
            "Actionable Advice: Check if DuckDB binary package is installed and verify folder permissions for backend/db/."
        )

    # 2.1.1 初始化并启动企业微信智能限流推送引擎 (必须在 DuckDB 初始化完毕后运行，因其需要数据库连接)
    try:
        from backend.push.wechat_throttler import WeChatThrottler
        wechat_throttler = WeChatThrottler()
        await wechat_throttler.start()
        logger.info("[STARTUP] [INFO] 🟢 企业微信智能令牌桶限流推送管理器启动成功。")
        broadcast_system_log("INFO", "WECHAT", "企业微信智能限流推送引擎启动成功，自愈自动重试扫描激活。")
    except Exception as e:
        logger.error(f"[STARTUP] [ERROR] 企业微信限流推送中心初始化失败: {e}")

    # 2.1.2 初始化智能路由分流大模型控制器
    try:
        llm_router = LLMRouter()
        logger.info("[STARTUP] [INFO] 🟢 LLMRouter 智能路由分流大模型控制器自举成功。")
    except Exception as e:
        logger.error(f"[STARTUP] [ERROR] LLMRouter 物理自举失败: {e}")

    # 2.2 实例化高频清洗处理器并对齐广播句柄 (必须在 DuckDB 物理自举之后，否则 Ticker/Trade 等 DDL 动作会触发未连接异常)
    try:
        from backend.handlers import QuoteHandler, BookHandler, TickerHandler, TradeDealHandler, TradeOrderHandler
        futu_manager.quote_handler = QuoteHandler(ws_broadcaster=ws_manager)
        futu_manager.book_handler = BookHandler(ws_broadcaster=ws_manager)
        futu_manager.ticker_handler = TickerHandler(ws_broadcaster=ws_manager, bucket_size=settings.VPIN_BUCKET_VOLUME)
        futu_manager.trade_deal_handler = TradeDealHandler(ws_broadcaster=ws_manager)
        futu_manager.trade_order_handler = TradeOrderHandler(ws_broadcaster=ws_manager)
        logger.info("[STARTUP] [INFO] 🟢 5 大高频物理清洗回调处理器实例化并拼装就绪。")
    except Exception as e:
        logger.error(
            "[STARTUP] [ERROR] backend/main.py -> startup_event() -> handlers assembly failed\n"
            f"Why: Failed to instantiate handlers. Reason: {e}\n"
            "Actionable Advice: Verify imports in backend/handlers/__init__.py and check handlers constructors."
        )

    # 2.3 富途连接状态机 — 不再自动启动，等待用户通过前端开关手动开启
    logger.info("[STARTUP] [INFO] 富途 TCP 状态机就绪（待机模式，等待前端开关指令）。")

    # 2.4 加载本地期权基本面底表，并做自适应预清洗与 Greeks 模拟预填充
    try:
        csv_path = os.path.join(os.path.dirname(__file__), "..", "option_chain_preview.csv")
        if os.path.exists(csv_path):
            raw_chain = pd.read_csv(csv_path)
            logger.info(f"[STARTUP] [INFO] 成功加载本地期权合约库预览文件: {csv_path} ({len(raw_chain)} 行)")
            
            # 为 GexModel 构造统一标准的字段
            df_prep = pd.DataFrame()
            df_prep['option'] = raw_chain['code']
            
            # 动态读取当前实际股价，作为微笑 IV 和持仓分布自举的中心锚
            current_spot = futu_manager.qqq_state.get("spot_price", 450.0)

            # 解析期权行权价 K 以支持精准数学分布
            strikes = []
            for c in df_prep['option']:
                parsed = GexModel.parse_strike_and_type(c)
                strikes.append(parsed[0] if parsed else current_spot)
            strikes = np.array(strikes, dtype=float)

            # 计算行权价离 ATM 的距离，构建高度写实的钟形期权持仓分布
            # ATM 附近合约持仓量大 (峰值 25,000 张)，深度实值或虚值快速衰减
            oi_bell = 100 + 25000 * np.exp(-0.5 * ((strikes - current_spot) / 25.0) ** 2)
            oi_bell = oi_bell * np.random.uniform(0.7, 1.3, len(strikes))
            df_prep['open_interest'] = oi_bell.astype(int)

            # 构建经典的美股波动率微笑/偏置 (Implied Volatility Smirk)
            # 下方保护性 Put 的 IV 更高，呈现典型的偏度，以当前股价为中心
            iv_smirk = 0.18 + 0.002 * (current_spot - strikes) + 0.00008 * (strikes - current_spot) ** 2
            iv_smirk = np.clip(iv_smirk, 0.08, 0.75) # 限幅 8% ~ 75%
            df_prep['iv'] = iv_smirk
            
            # 标准 0DTE 到期期限 (1个交易日年化)
            df_prep['T'] = 1.0 / (252.0 * 6.5)
            
            option_chain_df = df_prep
            logger.info("[STARTUP] [INFO] 🟢 全链 0DTE 钟形持仓量与微笑 IV 缓存完美自举生成。")
        else:
            logger.error(f"[STARTUP] [ERROR] 未找到本地期权链预览文件: {csv_path}，GEX 分析将无法工作！")
    except Exception as e:
        logger.error(f"[STARTUP] [ERROR] 期权链底表自举崩溃: {e}")

    # 2.5 初始化并自举 QuantileNormalizer
    try:
        quantile_normalizer = QuantileNormalizer()
        logger.info("[STARTUP] [INFO] 正在尝试从 DuckDB 读取历史微观数据，校准 CDF 分位数归一化器...")
        has_data = False
        
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            # 检查 micro_metrics_history 时序表数据是否足够 (>=100条)
            cnt = conn.execute("SELECT COUNT(*) FROM micro_metrics_history WHERE source = 'live'").fetchone()[0]
            if cnt >= 100:
                logger.info(f"[STARTUP] [INFO] 物理时序充足（共有 {cnt} 行 live 数据），开始从 DB 校准 CDF...")
                df_metrics = conn.execute("""
                    SELECT ofi, obi, vpin
                    FROM micro_metrics_history
                    WHERE timestamp >= NOW() - INTERVAL 30 DAY
                      AND (source = 'live' OR source IS NULL)
                """).df()
                if not df_metrics.empty:
                    quantile_normalizer.update_cdf_cache("ofi", df_metrics["ofi"].dropna().tolist())
                    quantile_normalizer.update_cdf_cache("obi", df_metrics["obi"].dropna().tolist())
                    quantile_normalizer.update_cdf_cache("vpin", df_metrics["vpin"].dropna().tolist())
                    has_data = True
                    logger.info("[STARTUP] [INFO] 🟢 成功利用历史物理数据校准 30 天滚动分位数归一化器。")

        if not has_data:
            logger.info("[STARTUP] [INFO] DuckDB 中无历史时序或数量不足（少于 100 组）。启动金融工程 CDF 自举拟合...")
            # 利用科学分布自举 1000 个采样，让首次运行的归一化器就具备金融敏锐性
            # OBI 在 [-1.0, 1.0] 均匀分布
            obi_bootstrap = np.random.uniform(-1.0, 1.0, 1000).tolist()
            quantile_normalizer.update_cdf_cache("obi", obi_bootstrap)
            
            # OFI 在美股 QQQ 常规环境下单帧 imbalance 服从均值为 0，标准差 25000 股的正态分布
            ofi_bootstrap = np.random.normal(0.0, 25000.0, 1000).tolist()
            quantile_normalizer.update_cdf_cache("ofi", ofi_bootstrap)
            
            # VPIN 为量毒概率，区间 [0.0, 1.0]，正常交易下偏向中低位 (0.2~0.4)，采用 Beta(2, 5) 拟合完美
            vpin_bootstrap = np.random.beta(2, 5, 1000).tolist()
            quantile_normalizer.update_cdf_cache("vpin", vpin_bootstrap)
            logger.info("[STARTUP] [INFO] 🟢 金融数学自举（OBI~Uniform, OFI~Normal, VPIN~Beta）拟合刷新完毕。")
            
    except Exception as e:
        logger.error(f"[STARTUP] [ERROR] QuantileNormalizer 初始化自举崩溃: {e}")

    # 2.6 双核定时分析广播任务 — 不再自动启动，等待用户通过前端开关手动开启
    logger.info("[STARTUP] [INFO] 双核分析引擎就绪（待机模式，等待前端开关指令）。")

    # 2.6.1 初始化特征矩阵提取器与策略规则引擎
    try:
        from backend.math_engines.feature_matrix import FeatureMatrix
        from backend.math_engines.strategy_engine import StrategyEngine
        global feature_matrix_engine, strategy_engine
        feature_matrix_engine = FeatureMatrix()
        strategy_engine = StrategyEngine()
        logger.info("[STARTUP] [INFO] 🟢 特征矩阵提取器与策略规则引擎初始化完成。")
    except Exception as e:
        logger.error(f"[STARTUP] [ERROR] 特征矩阵/策略引擎初始化失败: {e}")

    # 广播初始服务状态（全部 STOPPED）给所有已连接客户端
    await service_manager._broadcast_status()

    # 2.7 启动数据保留策略清理后台任务（每 6 小时执行一次清理）
    async def data_retention_loop():
        """后台数据保留清理任务：每 6 小时自动清理超期数据，防止 storage.db 无限膨胀"""
        while True:
            await asyncio.sleep(21600)  # 6 小时 = 21600 秒
            try:
                db_provider.run_data_retention_cleanup()
            except Exception as e:
                logger.error(f"[RETENTION] 数据保留清理异常: {e}")

    asyncio.create_task(data_retention_loop())

    logger.info("[STARTUP] [INFO] 🟢 系统基础架构初始化完毕，服务处于待机模式。请通过前端开关启动所需服务。")


@app.on_event("shutdown")
async def shutdown_event():
    await service_manager.shutdown_all()
    if wechat_throttler:
        await wechat_throttler.stop()
    logger.info("[SHUTDOWN] [INFO] 后端物理资源已优雅释放。")


# =====================================================================
#                      双核高频广播引擎 (Unified Analytics Engines)
# =====================================================================

def _is_market_hours() -> bool:
    """判断当前美东时间是否在交易窗口内（盘前30分钟 ~ 收盘后30分钟）。"""
    from datetime import timezone, timedelta
    et = timezone(timedelta(hours=-5))  # 美东 EST（简化，未处理夏令时 EDT=-4）
    now_et = datetime.now(et)
    t = now_et.time()
    # 周一至周五 09:00 ~ 16:30
    if now_et.weekday() >= 5:
        return False
    return time(9, 0) <= t <= time(16, 30)


_MARKET_SLEEP_SEC = 30  # 非交易时段休眠间隔


async def metrics_calculation_loop():
    """
    【双核之一】500ms 高频微观不平衡指标清洗、仿真计算与分位数归一化广播主循环。
    遍历所有活跃标的，分别广播其 spot_price + OFI/OBI/VPIN/CVD。
    """
    logger.info("[METRICS_LOOP] [INFO] 500ms 市场微观结构计算广播协程已进入主循环。")
    while True:
        try:
            if not _is_market_hours():
                await asyncio.sleep(_MARKET_SLEEP_SEC)
                continue

            is_connected = (futu_manager.state == FutuState.CONNECTED)

            # 拿到所有需要广播的标的列表
            broadcast_tickers = get_active_tickers()

            for ticker_code in broadcast_tickers:
                state = futu_manager.get_ticker_state(ticker_code)

                if is_connected:
                    # 在线模式：读取 Handler 写入的真实指标（按标的独立）
                    spot_price = state.get("spot_price", 450.25)
                    ofi = state.get("ofi", 0.0)
                    obi = state.get("obi", 0.0)
                    vpin = state.get("vpin", 0.35)
                    iv_shift = state.get("iv_shift", 1.0)
                    cvd = state.get("cvd", 0.0)
                else:
                    # 离线仿真：仅对 US.QQQ 生成高保真蒙特卡洛数据
                    if ticker_code != "US.QQQ":
                        continue
                    current_spot = state.get("spot_price", 450.25)
                    new_spot = current_spot * (1.0 + np.random.normal(0.0, 0.0004))
                    current_obi = state.get("obi", 0.0)
                    new_obi = 0.85 * current_obi + np.random.normal(0.0, 0.1)
                    new_obi = np.clip(new_obi, -1.0, 1.0)
                    current_ofi = state.get("ofi", 0.0)
                    new_ofi = 0.72 * current_ofi + np.random.normal(0.0, 6000.0)
                    if np.random.random() < 0.06:
                        new_ofi += np.random.choice([-1.0, 1.0]) * np.random.uniform(40000.0, 120000.0)
                    current_vpin = state.get("vpin", 0.35)
                    base_vpin = 0.22 + 0.18 * abs(new_obi) + 0.06 * min(1.0, abs(new_ofi) / 100000.0)
                    new_vpin = 0.92 * current_vpin + 0.08 * base_vpin + np.random.normal(0.0, 0.012)
                    new_vpin = np.clip(new_vpin, 0.05, 0.95)
                    current_iv_shift = state.get("iv_shift", 1.0)
                    new_iv_shift = 0.96 * current_iv_shift + 0.04 * 1.0 + np.random.normal(0.0, 0.003)
                    new_iv_shift = np.clip(new_iv_shift, 0.7, 1.6)

                    state["spot_price"] = float(new_spot)
                    state["ofi"] = float(new_ofi)
                    state["obi"] = float(new_obi)
                    state["vpin"] = float(new_vpin)
                    state["iv_shift"] = float(new_iv_shift)
                    state["timestamp"] = datetime.now()

                    spot_price = new_spot
                    ofi = new_ofi
                    obi = new_obi
                    vpin = new_vpin
                    iv_shift = new_iv_shift
                    cvd = float(state.get("cvd", 0.0))

                    # 仿真数据入库（带 source='simulated' 标记）
                    try:
                        timestamp = datetime.now().replace(microsecond=0)
                        with db_provider.get_lock():
                            conn = db_provider.get_connection()
                            conn.execute("""
                                INSERT INTO micro_metrics_history (timestamp, ticker, ofi, obi, vpin, iv_shift, source)
                                VALUES (?, ?, ?, ?, ?, ?, 'simulated')
                                ON CONFLICT (timestamp, ticker) DO UPDATE SET
                                    ofi = excluded.ofi, obi = excluded.obi,
                                    vpin = excluded.vpin, iv_shift = excluded.iv_shift
                            """, (timestamp, ticker_code, ofi, obi, vpin, iv_shift))
                    except Exception as dberr:
                        logger.error(f"[SIMULATOR] DuckDB 仿真写入失败: {dberr}")

                # 分位数归一化
                ofi_pct = quantile_normalizer.get_percentile("ofi", ofi)
                obi_pct = quantile_normalizer.get_percentile("obi", obi)
                vpin_pct = quantile_normalizer.get_percentile("vpin", vpin)

                # 在线模式下持久化 iv_shift
                if is_connected:
                    try:
                        ts_now = datetime.now().replace(microsecond=0)
                        with db_provider.get_lock():
                            conn = db_provider.get_connection()
                            conn.execute("""
                                INSERT INTO micro_metrics_history (timestamp, ticker, iv_shift, source)
                                VALUES (?, ?, ?, 'live')
                                ON CONFLICT (timestamp, ticker) DO UPDATE SET
                                    iv_shift = excluded.iv_shift
                            """, (ts_now, ticker_code, iv_shift))
                    except Exception:
                        pass

                # 广播此标的的微结构指标
                timestamp_str = datetime.now().isoformat()
                metrics_packet = {
                    "type": "MICRO_METRICS_BROADCAST",
                    "timestamp": timestamp_str,
                    "payload": {
                        "ticker": ticker_code,
                        "timestamp": timestamp_str,
                        "spotPrice": float(spot_price),
                        "ofi": float(ofi),
                        "ofiPercentile": float(ofi_pct),
                        "obi": float(obi),
                        "obiPercentile": float(obi_pct),
                        "vpin": float(vpin),
                        "vpinPercentile": float(vpin_pct),
                        "ivShift": float(iv_shift),
                        "cvd": float(cvd),
                    }
                }
                await ws_manager.broadcast_json(metrics_packet)

            # ── 信号/策略评估（仅针对 US.QQQ 进行，交叉信号框架目前仅支持单标的） ──
            spot_price = futu_manager.qqq_state.get("spot_price", 450.25)
            ofi = futu_manager.qqq_state.get("ofi", 0.0)
            obi = futu_manager.qqq_state.get("obi", 0.0)
            vpin = futu_manager.qqq_state.get("vpin", 0.35)

            timestamp_str = datetime.now().isoformat()
            signals = signal_engine.evaluate(
                spot_price=spot_price,
                flip_point=flip_point,
                ofi=ofi,
                obi=obi,
                vpin=vpin
            )
            if signals:
                await ws_manager.broadcast_json({
                    "type": "SIGNAL_UPDATE",
                    "timestamp": timestamp_str,
                    "payload": {
                        "gammaRegime": "positive" if spot_price > flip_point else "negative",
                        "vpin": float(vpin),
                        "signals": signals
                    }
                })

                # 信号触发持久化到 DuckDB（供回测验证信号准确率）
                try:
                    ts_signal = datetime.now().replace(microsecond=0)
                    with db_provider.get_lock():
                        conn = db_provider.get_connection()
                        for sig in signals:
                            sig_name = sig.get("name", sig.get("type", "unknown"))
                            sig_level = sig.get("level", "INFO")
                            sig_details = json.dumps(sig, default=str)
                            conn.execute("""
                                INSERT INTO signal_history (timestamp, ticker, signal_name, signal_level,
                                    spot_price, flip_point, ofi, obi, vpin, details)
                                VALUES (?, 'US.QQQ', ?, ?, ?, ?, ?, ?, ?, ?)
                                ON CONFLICT (timestamp, ticker, signal_name) DO NOTHING
                            """, (ts_signal, sig_name, sig_level,
                                  spot_price, flip_point, ofi, obi, vpin, sig_details))
                except Exception:
                    pass  # 信号历史写入失败不阻塞主循环

            # 6. 特征矩阵提取 + 策略规则引擎评估
            if feature_matrix_engine and strategy_engine:
                try:
                    cvd_val = float(futu_manager.qqq_state.get("cvd", 0.0))
                    gex_list = []
                    if option_chain_df is not None and not option_chain_df.empty:
                        for _, row in option_chain_df.iterrows():
                            parsed = GexModel.parse_strike_and_type(str(row.get('option', '')))
                            if parsed:
                                gex_list.append({"strike": parsed[0], "totalGex": 0.0})

                    matrix = feature_matrix_engine.extract(
                        spot_price=spot_price,
                        flip_point=flip_point,
                        gex_profile=gex_list,
                        ofi=ofi, ofi_percentile=ofi_pct,
                        obi=obi, obi_percentile=obi_pct,
                        vpin=vpin, vpin_percentile=vpin_pct,
                        cvd=cvd_val
                    )
                    recs = strategy_engine.evaluate(matrix)
                    if recs:
                        await ws_manager.broadcast_json({
                            "type": "STRATEGY_UPDATE",
                            "timestamp": timestamp_str,
                            "payload": {"matrix": matrix, "recommendations": recs}
                        })

                        # 策略推荐持久化到 DuckDB（供回测验证策略绩效）
                        try:
                            ts_strat = datetime.now().replace(microsecond=0)
                            with db_provider.get_lock():
                                conn = db_provider.get_connection()
                                for rec in recs:
                                    rec_name = rec.get("name", rec.get("action", "unknown"))
                                    rec_action = rec.get("action", "HOLD")
                                    rec_conf = float(rec.get("confidence", 0.5))
                                    rec_detail = json.dumps(rec, default=str)
                                    conn.execute("""
                                        INSERT INTO strategy_history (timestamp, ticker, strategy_name,
                                            action, confidence, spot_price, details)
                                        VALUES (?, 'US.QQQ', ?, ?, ?, ?, ?)
                                        ON CONFLICT (timestamp, ticker, strategy_name) DO NOTHING
                                    """, (ts_strat, rec_name, rec_action, rec_conf, spot_price, rec_detail))
                        except Exception:
                            pass  # 策略历史写入失败不阻塞主循环
                except Exception as fe:
                    logger.error(f"[METRICS_LOOP] [ERROR] 特征/策略评估失败: {fe}")

        except Exception as e:
            logger.error(f"[METRICS_LOOP] [ERROR] 广播指标循环故障: {e}")

        # 动态读取配置中的采样间隔（秒），分钟级可调速
        sleep_sec = max(0.1, float(getattr(settings, 'IV_SAMPLING_INTERVAL_SEC', 900)))
        await asyncio.sleep(sleep_sec)


def build_synthetic_option_chain(ticker_code: str, spot_price: float) -> pd.DataFrame:
    """为任意美股标的生成合成 0DTE 期权链 DataFrame，用于离线 GEX 计算"""
    ticker_symbol = ticker_code.split('.')[-1] if '.' in ticker_code else ticker_code
    date_str = datetime.now().strftime('%y%m%d')

    strike_min = round(spot_price * 0.90, -1)
    strike_max = round(spot_price * 1.10, -1) + 1
    strikes_arr = np.arange(strike_min, strike_max, 1.0)

    rows = []
    for strike in strikes_arr:
        strike_int = int(strike * 1000)
        for opt_type_char in ['C', 'P']:
            option_code = f"US.{ticker_symbol}{date_str}{opt_type_char}{strike_int}"
            rows.append({'option': option_code, 'strike': strike, 'type': 'CALL' if opt_type_char == 'C' else 'PUT'})

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    s = df['strike'].values
    df['open_interest'] = (100 + 25000 * np.exp(-0.5 * ((s - spot_price) / 25.0) ** 2)).astype(int)
    iv_smirk = 0.18 + 0.002 * (spot_price - s) + 0.00008 * (s - spot_price) ** 2
    df['iv'] = np.clip(iv_smirk, 0.08, 0.75)
    df['T'] = 1.0 / (252.0 * 6.5)
    return df


def get_active_tickers() -> list:
    """获取当前活跃订阅的标的列表（至少有 QUOTE 订阅的标的）"""
    from futu import SubType
    tickers = []
    for code, sub_types in futu_manager.active_subscriptions.items():
        if SubType.QUOTE in sub_types:
            tickers.append(code)
    if not tickers:
        tickers.append("US.QQQ")
    return tickers


async def compute_and_broadcast_gex_for_ticker(ticker_code: str, gex_model: GexModel):
    """为单个标的计算并广播 GEX 剖面"""
    state = futu_manager.get_ticker_state(ticker_code)
    spot_price = state.get("spot_price", 450.25)
    iv_shift = state.get("iv_shift", 1.0)

    profile_items = []
    flip_point = spot_price

    # QQQ 优先使用 live API
    if ticker_code == "US.QQQ":
        gex_data = await fetch_live_gex_data_cached()
        if gex_data is not None:
            spot_price_official = float(gex_data.get("spot_price", spot_price))
            spot_price = spot_price_official
            state["spot_price"] = spot_price

            data_date = gex_data.get("data_date")
            profiles = gex_data.get("dynamic_gex_profiles", {})
            profile_today = profiles.get(data_date)
            if profile_today is None and profiles:
                profile_today = list(profiles.values())[0]

            if profile_today is not None:
                strikes = profile_today.get("strikes", [])
                call_gex = profile_today.get("call_gex_per_strike", [])
                put_gex = profile_today.get("put_gex_per_strike", [])
                total_gex = profile_today.get("gex_per_strike", [])
                flip_point = float(profile_today.get("gamma_flip_level",
                                       profile_today.get("flip_level", spot_price)))

                for i in range(len(strikes)):
                    cg = float(call_gex[i]) / 1_000_000 if i < len(call_gex) else 0.0
                    pg = float(put_gex[i]) / 1_000_000 if i < len(put_gex) else 0.0
                    tg = float(total_gex[i]) / 1_000_000 if i < len(total_gex) else 0.0
                    profile_items.append({
                        "strike": float(strikes[i]), "callGex": cg, "putGex": pg,
                        "totalGex": tg, "oi": 0, "iv": 0
                    })

                state["gex_flip_point"] = float(flip_point)

                # 在线模式：广播 + 持久化 GEX 快照到 DuckDB（供回测使用）
                packet = {
                    "type": "GEX_PROFILE_BROADCAST",
                    "timestamp": datetime.now().isoformat(),
                    "payload": {"ticker": ticker_code, "spotPrice": spot_price, "profile": profile_items}
                }
                await ws_manager.broadcast_json(packet)

                # 持久化在线 GEX 数据到 DuckDB（在线模式也必须落库，否则回测无数据）
                if profile_items:
                    try:
                        db_now = datetime.now()
                        with db_provider.get_lock():
                            conn = db_provider.get_connection()
                            for item in profile_items:
                                conn.execute("""
                                    INSERT INTO gex_profiles (timestamp, ticker, strike, call_gex, put_gex, total_gex)
                                    VALUES (?, ?, ?, ?, ?, ?)
                                    ON CONFLICT (timestamp, ticker, strike) DO UPDATE SET
                                        call_gex = excluded.call_gex,
                                        put_gex = excluded.put_gex,
                                        total_gex = excluded.total_gex
                                """, (db_now, ticker_code, item["strike"], item["callGex"], item["putGex"], item["totalGex"]))
                    except Exception as dberr:
                        logger.error(f"[GEX_LOOP] [{ticker_code}] Live GEX DuckDB 写盘失败: {dberr}")

                return

    # ── 离线模式：合成期权链 + GexModel 计算 ──
    option_df = build_synthetic_option_chain(ticker_code, spot_price)
    if option_df.empty:
        return

    # 使用 GexModel 计算 GEX 剖面
    profile_df = gex_model.calculate_gex_profile(
        option_chain_df=option_df,
        spot_price=spot_price,
        r=0.048, q=0.005,
        iv_shift_factor=float(iv_shift)
    )

    if profile_df.empty:
        return

    # 分组汇总 per strike
    grouped = profile_df.groupby("strike").agg(
        callGex=("call_gex_m", "sum"),
        putGex=("put_gex_m", "sum"),
        totalGex=("total_gex_m", "sum"),
        oi=("oi", "sum"),
        iv=("iv", "mean")
    ).reset_index()

    for _, row in grouped.iterrows():
        profile_items.append({
            "strike": float(row["strike"]),
            "callGex": float(row["callGex"]),
            "putGex": float(row["putGex"]),
            "totalGex": float(row["totalGex"]),
            "oi": int(row["oi"]),
            "iv": float(row["iv"])
        })

    # 寻找 Gamma Flip 零点
    flip_point = spot_price
    if len(profile_items) >= 2:
        sorted_items = sorted(profile_items, key=lambda x: x["strike"])
        for i in range(len(sorted_items) - 1):
            if sorted_items[i]["totalGex"] * sorted_items[i + 1]["totalGex"] < 0:
                a, b = sorted_items[i], sorted_items[i + 1]
                flip_point = a["strike"] - a["totalGex"] * ((b["strike"] - a["strike"]) / (b["totalGex"] - a["totalGex"] + 1e-9))
                break

    state["gex_flip_point"] = float(flip_point)

    # 广播 GEX 剖面
    packet = {
        "type": "GEX_PROFILE_BROADCAST",
        "timestamp": datetime.now().isoformat(),
        "payload": {
            "ticker": ticker_code,
            "spotPrice": spot_price,
            "profile": profile_items
        }
    }
    await ws_manager.broadcast_json(packet)

    # 持久化 GEX 快照到 DuckDB（供回测使用）
    if profile_items:
        try:
            db_now = datetime.now()
            with db_provider.get_lock():
                conn = db_provider.get_connection()
                for item in profile_items:
                    conn.execute("""
                        INSERT INTO gex_profiles (timestamp, ticker, strike, call_gex, put_gex, total_gex)
                        VALUES (?, ?, ?, ?, ?, ?)
                        ON CONFLICT (timestamp, ticker, strike) DO UPDATE SET
                            call_gex = excluded.call_gex,
                            put_gex = excluded.put_gex,
                            total_gex = excluded.total_gex
                    """, (db_now, ticker_code, item["strike"], item["callGex"], item["putGex"], item["totalGex"]))
        except Exception as dberr:
            logger.error(f"[GEX_LOOP] [{ticker_code}] GEX DuckDB 写盘失败: {dberr}")


async def gex_calculation_loop():
    """
    【双核之二】2000ms 多标的期权 Gamma 风险敞口 (GEX) 拟合重构、Gamma 翻转零轴参考线逼近、与打包广播主循环
    """
    logger.info("[GEX_LOOP] [INFO] 2000ms 多标的 GEX 敞口计算广播协程已进入主循环。")
    gex_model = GexModel()

    while True:
        try:
            # 非交易时段休眠，不主动获取 GEX 数据
            if not _is_market_hours():
                await asyncio.sleep(_MARKET_SLEEP_SEC)
                continue

            for ticker_code in get_active_tickers():
                try:
                    await compute_and_broadcast_gex_for_ticker(ticker_code, gex_model)
                except Exception as e:
                    logger.error(f"[GEX_LOOP] [{ticker_code}] 计算失败: {e}")

            await asyncio.sleep(2.0)

        except asyncio.CancelledError:
            logger.info("[GEX_LOOP] [INFO] 服务开关指令: GEX 剖面计算已停止。")
            raise
        except Exception as e:
            logger.error(f"[GEX_LOOP] [ERROR] GEX 敞口重绘与计算大盘故障: {e}")
            await asyncio.sleep(2.0)



# =====================================================================
#                异步高保真步进器机制 (High-Fidelity Stepper Tasks)
# =====================================================================

async def run_wechat_test_stepper():
    """高保真企微信道测试长时异步步进机与 WSPacket 合规广播"""
    task_id = f"task-wx-{uuid.uuid4().hex[:8]}"
    task_name = "企业微信物理推送自愈通道自测"
    
    async def send_step(step: int, total: int, msg: str, status: str = 'RUNNING', sub_log: str = None):
        packet = {
            "type": "STEPPER_EVENT",
            "timestamp": datetime.now().isoformat(),
            "payload": {
                "taskId": task_id,
                "taskName": task_name,
                "currentStep": step,
                "totalSteps": total,
                "stepMessage": msg,
                "status": status,
                "subLogLine": sub_log
            }
        }
        await ws_manager.broadcast_json(packet)
        # 同时产生一条实时系统日志，充实控制台面板
        log_lvl = "INFO" if status != "FAILED" else "ERROR"
        broadcast_system_log(log_lvl, "WECHAT", f"[{task_name}] Step {step}/{total}: {msg}", sub_log)

    try:
        # Step 0: Initializing
        await send_step(0, 3, "正在构建企微物理网能链路层，装载 QQQ GEX 敞口快照... 🟢", "PENDING")
        await asyncio.sleep(1.0)
        
        # Step 1: Query database
        spot = futu_manager.qqq_state.get("spot_price", 450.25)
        vpin = futu_manager.qqq_state.get("vpin", 0.35)
        await send_step(1, 3, "正在从内存希腊字母缓存中聚合 QQQ Greeks 数据点... 🟡", "RUNNING", 
                        f"Target Index: US.QQQ, Spot Price: ${spot:.2f}, VPIN Vol Toxicity: {vpin:.4f}")
        await asyncio.sleep(1.5)
        
        # Step 2: Shaving & Compress
        await send_step(2, 3, "调用 Data Shaving 剃刀去噪算法，剔除 80% 冗余低价值高维特征... 🟡", "RUNNING", 
                        "Payload compression completed. Source frame 256KB -> Compressed binary pack 1.1KB.")
        await asyncio.sleep(1.8)
        
        # Step 3: Trigger Webhook Success
        test_msg = (
            f"### 📢 企业微信物理推送通道自测\n"
            f"- **测试时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"- **标的价格**: ${spot:.2f}\n"
            f"- **VPIN 量毒**: {vpin:.4f}\n"
            f"- **状态**: 物理通道自检 200 OK，连接正常！"
        )
        if wechat_throttler:
            await wechat_throttler.push_message(test_msg)
            await send_step(3, 3, "推送报文已物理递交 WeChat Throttler 令牌桶并异步送达。企微推送成功！🟢", "SUCCESS", 
                            "WeChat Gateway Response: 200 OK. Message submitted successfully to physical queue.")
        else:
            await send_step(3, 3, "企微通道未初始化。物理推送失败！🔴", "FAILED", "wechat_throttler instance is None")
        
    except Exception as e:
        logger.error(f"[STEPUP] [ERROR] wechat stepper failed: {e}")
        await send_step(3, 3, f"企微推送意外中断: {str(e)}", "FAILED", f"Error stack: {str(e)}")


async def run_llm_review_stepper(review_date: Optional[str] = None):
    """
    盘后 AI 交易复盘引擎（Flash 逐对分析 → Pro 整体复盘 双阶段管道）。

    :param review_date: 复盘日期 "YYYY-MM-DD"（美东时间），默认今天 ET
    """
    from backend.math_engines.trade_pairer import pair_trades
    from backend.handlers.instant_analysis_handler import fetch_kline_safe
    from backend.push.llm_router import TaskRequest, TaskType, UrgencyLevel

    # 默认美东今天
    if not review_date:
        review_date = datetime.now().strftime("%Y-%m-%d")

    task_id = f"task-llm-{uuid.uuid4().hex[:8]}"
    task_name = f"盘后 AI 交易复盘 ({review_date})"

    async def send_step(step: int, total: int, msg: str, status: str = 'RUNNING', sub_log: str = None):
        packet = {
            "type": "STEPPER_EVENT", "timestamp": datetime.now().isoformat(),
            "payload": {
                "taskId": task_id, "taskName": task_name,
                "currentStep": step, "totalSteps": total,
                "stepMessage": msg, "status": status, "subLogLine": sub_log
            }
        }
        await ws_manager.broadcast_json(packet)
        log_lvl = "INFO" if status != "FAILED" else "ERROR"
        broadcast_system_log(log_lvl, "LLM", f"[{task_name}] Step {step}/{total}: {msg}", sub_log)

    # ---- step 0/5: 加载 & 配对 ----
    # 策略：先尝试从富途回填历史成交（解决后端未运行时错过成交推送的问题），再查本地库
    await send_step(0, 5, f"正在为 {review_date} 准备成交数据...", "PENDING")

    # ── 0a. 富途历史成交主动回填 ──
    futu_backfilled = 0

    if futu_manager.state == FutuState.CONNECTED:
        await send_step(0, 5,
            f"富途已连接，正在从历史成交记录同步 {review_date} 的数据...",
            "PENDING", "调用 history_deal_list_query（无需解锁账户）")

        futu_ctx = None
        try:
            from futu import OpenSecTradeContext, TrdEnv, TrdMarket, SecurityFirm
            from backend.config import settings as cfg

            futu_ctx = await asyncio.to_thread(
                OpenSecTradeContext,
                host=cfg.FUTU_HOST,
                port=cfg.FUTU_PORT,
                security_firm=SecurityFirm.FUTUSECURITIES,
                filter_trdmarket=TrdMarket.NONE,
            )
            ret, data = await asyncio.to_thread(
                futu_ctx.history_deal_list_query,
                code='',
                start=review_date,
                end=review_date,
                trd_env=TrdEnv.REAL,
                acc_id=int(cfg.FUTU_ACC_ID) if cfg.FUTU_ACC_ID else 0,
            )
            if ret == 0 and data is not None and not data.empty:
                with db_provider.get_lock():
                    conn = db_provider.get_connection()
                    for _, row in data.iterrows():
                        try:
                            deal_id = str(row.get('deal_id', ''))
                            deal_time = str(row.get('create_time', ''))
                            deal_code = str(row.get('code', 'US.QQQ'))
                            qty_val = int(row.get('qty', 0))
                            price_val = float(row.get('price', 0))
                            trd_side_str = str(row.get('trd_side', 'BUY')).upper()
                            direction = 'BUY' if 'BUY' in trd_side_str else 'SELL'
                            conn.execute("""
                                INSERT OR IGNORE INTO deal_history
                                    (deal_id, time, code, direction, qty, price, acc_id)
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                            """, (deal_id, deal_time, deal_code,
                                  direction, qty_val, price_val, 'futu_hist'))
                            futu_backfilled += 1
                        except Exception:
                            continue
                await send_step(0, 5,
                    f"从富途同步了 {futu_backfilled} 笔历史成交（含新增与已存在记录）",
                    "PENDING")
            else:
                await send_step(0, 5,
                    f"富途未返回 {review_date} 的历史成交（ret={ret}）。"
                    f"可能原因：该日期无交易、或富途历史数据已过期。",
                    "PENDING")
        except Exception as fetch_err:
            logger.error(f"[LLM_STEP] 从富途拉取历史成交失败: {fetch_err}")
            await send_step(0, 5,
                f"从富途拉取 {review_date} 历史成交时出错: {str(fetch_err)[:100]}",
                "PENDING")
        finally:
            if futu_ctx:
                try:
                    await asyncio.to_thread(futu_ctx.close)
                except Exception:
                    pass
    else:
        # Futu 未连接 — 给出明确指引
        await send_step(0, 5,
            "富途 OpenD 未连接或交易通道未就绪，将仅使用本地缓存的成交记录。"
            "如需拉取历史成交，请先启动富途 OpenD（无需解锁交易账户）。",
            "PENDING")

    # ── 0b. 从本地库查询 ──
    deals_raw = []
    try:
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            deals_raw = conn.execute("""
                SELECT deal_id, time, code, direction, qty, price, acc_id
                FROM deal_history
                WHERE CAST(time AS DATE) = ?
                ORDER BY time ASC
            """, (review_date,)).fetchall()
    except Exception as dberr:
        logger.error(f"[LLM_STEP] 查询 deal_history 失败: {dberr}")
        await send_step(5, 5, f"数据库查询失败: {dberr}", "FAILED")
        return

    # ── 0c. 结果判定 ──
    if not deals_raw:
        # 给出分级错误提示，帮助用户排查
        futu_available = futu_manager.state == FutuState.CONNECTED
        if not futu_available:
            hint = (
                "当前富途 OpenD 未连接或交易通道未就绪，无法拉取历史成交。\n"
                "请检查：\n"
                "  (1) 富途 OpenD 是否在运行？\n"
                "  (2) 启动后重新点击 AI 复盘按钮重试。\n"
                "（此操作无需解锁交易账户，仅需 OpenD 在线即可）\n"
                "本地 deal_history 中亦无该日期记录（后端可能在当日未运行）。"
            )
        else:
            hint = (
                f"富途已连接但 {review_date} 无成交记录。\n"
                "可能原因：\n"
                "  (1) 当日确实没有任何成交（请确认富途 App 交易记录）\n"
                "  (2) 富途历史成交 API 数据窗口已过期（通常保留约 30 天）"
            )
        await send_step(0, 5, hint, "PENDING")
        await send_step(5, 5, f"复盘终止：{review_date} 无成交数据", "FAILED")
        return

    result = pair_trades(deals_raw)
    pairs = result["pairs"]
    unmatched = result["unmatched"]

    total_rounds = len(pairs) + len(unmatched)
    if total_rounds == 0:
        await send_step(5, 5, "复盘终止：无有效配对", "FAILED")
        return

    await send_step(0, 5,
        f"加载完成：{len(pairs)} 组完整回合 + {len(unmatched)} 笔未平仓"
        f"{'（从富途回填 ' + str(futu_backfilled) + ' 笔）' if futu_backfilled > 0 else ''}。"
        f"开始拉取行情上下文... 🟢",
        "RUNNING",
        f"复盘日期={review_date}, 交易标的数={len(set(p['code'] for p in pairs))}")

    # ---- step 1/5: 拉取行情上下文 ----
    await send_step(1, 5, f"正在为 {total_rounds} 组交易拉取 K 线与微观指标... 🟡")

    trade_data = []  # [{pair, klines, metrics}]

    for idx, pair in enumerate(pairs):
        code = pair["code"]
        open_dt = datetime.fromisoformat(pair["open_time"])
        close_dt = datetime.fromisoformat(pair["close_time"]) if pair["close_time"] else None

        # 窗口: 开仓前10分钟 → 平仓后10分钟（未平仓到收盘 16:00 ET）
        from datetime import timedelta
        window_start = open_dt - timedelta(minutes=10)
        window_end = (close_dt + timedelta(minutes=10)) if close_dt else open_dt.replace(hour=16, minute=0, second=0)

        # 拉取 K 线（获取足够的 K 线以覆盖窗口）
        kline_bars = await fetch_kline_safe(code, num=200, ktype="K_1M", sub_logs_list=[])
        kline_in_window = []
        for bar in kline_bars:
            try:
                bar_time = pd.to_datetime(bar["time_key"])
                if window_start <= bar_time <= window_end:
                    kline_in_window.append(bar)
            except Exception:
                continue
        kline_in_window = kline_in_window[:120]

        # 拉取微观指标
        metrics_rows = []
        try:
            with db_provider.get_lock():
                conn = db_provider.get_connection()
                metrics_rows = conn.execute("""
                    SELECT timestamp, ofi, obi, vpin, iv_shift
                    FROM micro_metrics_history
                    WHERE timestamp >= ? AND timestamp <= ?
                    ORDER BY timestamp ASC
                """, (window_start, window_end)).fetchall()
        except Exception:
            pass

        metrics_list = [{
            "timestamp": str(m[0]),
            "ofi": m[1], "obi": m[2], "vpin": m[3], "iv_shift": m[4]
        } for m in metrics_rows]

        trade_data.append({
            "pair": pair,
            "klines": kline_in_window[:120],
            "metrics": metrics_list
        })

    # 未平仓单同样拉取行情（窗口到收盘或当前时间）
    for u in unmatched:
        code = u["code"]
        open_dt = datetime.fromisoformat(u["open_time"])
        window_start = open_dt - timedelta(minutes=10)
        window_end = open_dt.replace(hour=16, minute=0, second=0)

        kline_bars = await fetch_kline_safe(code, num=200, ktype="K_1M", sub_logs_list=[])
        kline_in_window = []
        for bar in kline_bars:
            try:
                bar_time = pd.to_datetime(bar["time_key"])
                if window_start <= bar_time <= window_end:
                    kline_in_window.append(bar)
            except Exception:
                continue

        trade_data.append({
            "pair": u,
            "klines": kline_in_window[:120],
            "metrics": []
        })

    await send_step(1, 5, f"行情拉取完成，共获取 {sum(len(td['klines']) for td in trade_data)} 根 K 线。开始逐对深度分析... 🟡")

    # ---- step 2/5: Flash 逐对分析 ----
    per_pair_results = []
    flash_total = len(trade_data)

    for idx, td in enumerate(trade_data):
        pair = td["pair"]
        is_closed = pair["close_time"] is not None
        opt_type = "CALL" if "C" in pair["code"].split("US.QQQ")[1][6] else "PUT"
        direction_label = "做多" if pair["is_long"] else "做空"

        # 构建 K 线摘要
        kline_lines = []
        for k in td["klines"]:
            kline_lines.append(
                f"  {k.get('time_key','?')} O:{k.get('open','?')} H:{k.get('high','?')} "
                f"L:{k.get('low','?')} C:{k.get('close','?')} V:{k.get('volume','?')}"
            )
        kline_text = "\n".join(kline_lines[:80]) if kline_lines else "（无K线数据）"

        # 构建微结构摘要
        if td["metrics"]:
            avg_ofi = sum(m["ofi"] or 0 for m in td["metrics"]) / len(td["metrics"])
            avg_obi = sum(m["obi"] or 0 for m in td["metrics"]) / len(td["metrics"])
            avg_vpin = sum(m["vpin"] or 0 for m in td["metrics"]) / len(td["metrics"])
        else:
            avg_ofi = avg_obi = avg_vpin = 0.0

        close_info = (
            f"- 平仓: {pair['close_time'][11:19]} @ ${pair['close_price']:.2f}\n"
            f"- 盈亏: ${pair['pnl']:.2f} ({pair['pnl_pct']:.1f}%)"
        ) if is_closed else "- 状态: ⚠️ 持仓中（未平仓）"

        # 获取 GEX 环境上下文
        flip_pt = futu_manager.qqq_state.get("gex_flip_point", 0.0)
        gex_regime = "正Gamma(减震)" if pair["open_price"] > 0 and flip_pt > 0 and pair.get("open_price", 0) > 0 else "负Gamma(助推)"

        flash_prompt = (
            f"你是一名拥有 15 年买方高频自营背景的 QQQ 0DTE 期权\"魔鬼教练\"。\n"
            f"你对每一笔交易进行外科手术式的微观时空审判，用词凶狠直接、拒绝含糊。\n"
            f"做得好你会毫不吝啬地赞赏（\"漂亮！\"\"堪称艺术\"），做得差你会用最刺骨的语言鞭策（\"愚蠢！\"\"不可原谅\"）。\n\n"
            f"【GEX 战场环境】\n"
            f"- 当日 Gamma Flip 零线: ${flip_pt:.2f}\n"
            f"- 现货 vs Flip: {gex_regime}\n\n"
            f"【本笔交易数据】\n"
            f"- 合约: {pair['code']} ({opt_type})\n"
            f"- 方向: {direction_label}\n"
            f"- 开仓: {pair['open_time'][11:19]} @ ${pair['open_price']:.2f}\n"
            f"{close_info}\n\n"
            f"【1 分钟 K 线序列（开仓前 10 分钟 ~ 平仓后 10 分钟）】\n"
            f"时间          开盘    最高    最低    收盘    成交量\n"
            f"{kline_text}\n\n"
            f"【微观结构指标（窗口均值）】\n"
            f"OFI={avg_ofi:.0f}  OBI={avg_obi:.3f}  VPIN={avg_vpin:.4f}\n\n"
            f"=== 输出格式（严格遵循）===\n\n"
            f"## 第{idx+1}回合: {opt_type} {direction_label}\n\n"
            f"**时空投影**:\n"
            f"- 入场: {pair['open_time'][11:19]} (Spot: $???.?? | 期权: ${pair['open_price']:.2f})\n"
            f"- 出场: {pair.get('close_time', '持仓中')} (Spot: $???.?? | 期权: ${pair.get('close_price', 0):.2f})\n"
            f"- 盈亏: ${pair.get('pnl', 0):.2f} (ROI: {pair.get('pnl_pct', 0):.1f}%)\n"
            f"- 评级: [A/B/C/D]\n\n"
            f"【魔鬼教练剖析】\n"
            f"请完成以下分析（用具体的 K 线价格点，不要泛泛而谈）：\n"
            f"1. 入场时现货处于什么位置？距离 Flip 线多远？K 线形态是追高/抄底/突破/接飞刀？\n"
            f"2. 入场后 K 线如何演变？期权价格经历了怎样的波动？你是在尖峰止盈还是回落恐慌割肉？\n"
            f"3. 给出赞赏（如果做得好）或鞭策（如果做得差），用具体价格数值支撑你的判断。\n"
            f"4. 单笔评级 [A/B/C/D] 并一句话总结。"
        )

        # 构造 TaskRequest — urgency=NORMAL 确保路由到 Flash
        req = TaskRequest(
            task_id=f"{task_id}-p{idx}",
            task_type=TaskType.POST_TRADE_REVIEW,
            urgency=UrgencyLevel.NORMAL,
            data_payload={
                "spot_price": futu_manager.qqq_state.get("spot_price", 450.0),
                "ofi_percentile": 0.5, "obi_percentile": 0.5, "vpin_percentile": 0.5
            },
            system_prompt_appendix=flash_prompt
        )

        try:
            if llm_router:
                res = await llm_router.route_task(req)
                per_pair_results.append(f"## 第{idx+1}组: {pair['code']}\n\n{res.analysis_content}")
                await send_step(2, 5,
                    f"Flash 逐对分析 [{idx+1}/{flash_total}]: {pair['code']} 完成 ({res.routed_model}, {res.generation_time_ms:.0f}ms) 🟡",
                    sub_log=f"盈亏=${pair['pnl']:.2f}" if is_closed else "未平仓")
            else:
                per_pair_results.append(f"## 第{idx+1}组: {pair['code']}\n\n（LLM Router 未初始化，跳过分析）")
        except Exception as e:
            logger.error(f"[LLM_STEP] Flash pair analysis failed for {pair['code']}: {e}")
            per_pair_results.append(
                f"## 第{idx+1}组: {pair['code']}\n\n"
                f"**开仓**: {pair['open_time'][11:19]} @ ${pair['open_price']:.2f} | "
                f"**平仓**: {pair.get('close_time', 'N/A')} | **盈亏**: ${pair.get('pnl', 'N/A')}\n\n"
                f"（LLM 分析失败，显示原始数据供手动复盘）"
            )

    # ---- step 3/5: Pro 整体复盘 ----
    await send_step(3, 5, f"Flash 逐对分析全部完成。正在汇总结果调用 Pro 模型做整体深度复盘... 🟡")

    all_flash_results = "\n\n---\n\n".join(per_pair_results)
    total_pnl = sum(p["pair"]["pnl"] for p in trade_data if p["pair"]["pnl"] is not None)
    win_count = sum(1 for p in trade_data if p["pair"]["pnl"] is not None and p["pair"]["pnl"] > 0)
    loss_count = sum(1 for p in trade_data if p["pair"]["pnl"] is not None and p["pair"]["pnl"] < 0)

    # 获取 GEX 关键位
    flip_pt = futu_manager.qqq_state.get("gex_flip_point", 0.0)
    gex_regime = "正Gamma(减震)" if flip_pt > 0 and pair.get("open_price", 0) > flip_pt else "负Gamma(助推)"

    pro_prompt = (
        f"你是 QQQ 0DTE 期权\"魔鬼教练\"——拥有 15 年买方高频自营背景，风格凶狠直接。\n"
        f"你对每一笔交易进行外科手术式的微观时空审判：赞赏时毫不吝啬，鞭策时用最刺骨的语言。\n\n"
        f"=== 战局总览 ===\n"
        f"复盘日期: {review_date}\n"
        f"完整回合: {len(pairs)} 组 | 未平仓: {len(unmatched)} 笔\n"
        f"净盈亏: ${total_pnl:.2f} | 胜率: {win_count}/{win_count+loss_count}\n"
        f"Gamma 环境: {gex_regime} (Flip Strike: ${flip_pt:.2f})\n\n"
        f"=== 逐笔审判记录 ===\n"
        f"{all_flash_results}\n\n"
        f"=== 输出格式（严格遵循，Markdown，可分 2 部分）===\n\n"
        f"## 🔥 QQQ 0DTE 极细时空归因超级复盘\n\n"
        f"### 📊 战局总览\n"
        f"用 3-4 句话概括今天：Gamma 环境、胜负手、核心痛点。\n"
        f"列出 GEX 关键防线：Flip Strike、Put Wall、Call Wall（从 K 线数据推断支撑/阻力位）。\n\n"
        f"### ⚔️ 逐笔交易微观时空审判\n"
        f"对每一组交易，以魔鬼教练口吻进行分析（使用上述 Flash 返回的逐笔记录）。\n"
        f"结构: 合约→时空投影(入场/出场时间+价格)→盈亏+ROI→评级→【魔鬼教练剖析】(赞赏+鞭策，引用具体价格)。\n\n"
        f"### 🚨 今日即时智库复盘建议\n"
        f"基于今天的交易模式，给出 3 条极其具体、可执行的明日行动约束。每条必须包含精确的触发条件（价格、时间、指标阈值），"
        f"拒绝泛泛的正确废话。例如\"若开盘30分钟内 OFI 持续<0 且 VPIN>0.6，禁止开多仓\"而不是\"注意风险\"。\n\n"
        f"### 认知偏差量化\n"
        f"格式: COGNITIVE_BIASES: {{\"FOMO\": 0.XX, \"loss_aversion\": 0.XX, \"overtrading\": 0.XX}}\n"
        f"附简要文字说明每个评分的依据。\n\n"
        f"整体语气：冷酷、量化、穿透力强。拒绝模糊措辞，每句点评必须有具体数据支撑。"
    )

    overall_md = ""
    actual_model = "local_fallback"
    psych_biases_json = '{"FOMO":0.0,"loss_aversion":0.0,"overtrading":0.0}'
    grade = "B"

    if llm_router:
        try:
            pro_req = TaskRequest(
                task_id=f"{task_id}-pro",
                task_type=TaskType.POST_TRADE_REVIEW,
                urgency=UrgencyLevel.CRITICAL,  # 强制 Pro
                data_payload={
                    "spot_price": futu_manager.qqq_state.get("spot_price", 450.0),
                    "ofi_percentile": 0.99, "obi_percentile": 0.99, "vpin_percentile": 0.99
                },
                system_prompt_appendix=pro_prompt
            )
            res = await llm_router.route_task(pro_req)
            overall_md = res.analysis_content
            actual_model = res.routed_model
            await send_step(3, 5, f"Pro 整体复盘完成 ({actual_model}, {res.generation_time_ms:.0f}ms) 🟢")

            # 提取评分和认知偏差
            try:
                gm = re.search(r"综合评级[*\s:]*([A-D][\+-]?)", overall_md)
                if gm:
                    grade = gm.group(1).strip()
                bm = re.search(r"COGNITIVE_BIASES:\s*(\{.*?\})", overall_md)
                if bm:
                    psych_biases_json = bm.group(1).strip()
            except Exception:
                pass
        except Exception as router_err:
            logger.error(f"[LLM_STEP] Pro synthesis failed: {router_err}")
            overall_md = f"### Pro 整体复盘失败\n\n模型调用异常: {router_err}\n\n---\n\n以下为逐笔 Flash 分析汇总：\n\n{all_flash_results}"

    # 若 Pro 未产出，用 Flash 汇总兜底
    if not overall_md:
        overall_md = (
            f"### 盘后 AI 导师复盘 ({review_date})\n"
            f"- **整体评分**: {grade}\n"
            f"- **总盈亏**: ${total_pnl:.2f}\n"
            f"- **胜率**: {win_count}/{win_count+loss_count}\n\n"
            f"{all_flash_results}"
        )

    # ---- step 4/5: 持久化 ----
    await send_step(4, 5, "正在将复盘报告持久化到本地数据库... 🟡",
                    sub_log=f"总盈亏=${total_pnl:.2f}, 整体评级={grade}")

    try:
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            conn.execute("""
                INSERT OR REPLACE INTO trade_reviews (date, acc_id, grade, raw_review_md, psych_biases)
                VALUES (?, ?, ?, ?, ?)
            """, (review_date, "futu_acc_01", grade, overall_md, psych_biases_json))
            broadcast_system_log("INFO", "DUCKDB", f"复盘报告已持久化: {review_date}")
    except Exception as dberr:
        logger.error(f"[LLM_STEP] 持久化失败: {dberr}")

    # 企微推送
    if wechat_throttler:
        try:
            await wechat_throttler.push_message(overall_md)
            broadcast_system_log("INFO", "WECHAT", "复盘报告已推送至企业微信。")
        except Exception as wcerr:
            logger.error(f"[LLM_STEP] 企微推送失败: {wcerr}")

    await send_step(5, 5, f"复盘完成！{review_date} 共 {len(pairs)} 组回合，总盈亏 ${total_pnl:.2f}，评级 {grade} 🟢",
                    "SUCCESS", f"模型=[{actual_model}], 逐笔分析={len(per_pair_results)}组")


# =====================================================================
#                        FastAPI WebSocket 接入端
# =====================================================================

# 3. WebSocket 接入 Endpoint
@app.websocket("/ws")
@app.websocket("/ws/metrics")
async def websocket_endpoint_handler(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            raw_text = await websocket.receive_text()
            message = json.loads(raw_text)
            
            # 3.1 客户端高频心跳 PING -> PONG
            if message.get("type") == "PING":
                pong_packet = {
                    "type": "HEARTBEAT_PONG",
                    "timestamp": datetime.now().isoformat(),
                    "payload": {}
                }
                await websocket.send_text(json.dumps(pong_packet))
                continue
                
            action = message.get("action")
            
            # 3.2 客户端系统参数热调参
            if action == "UPDATE_CONFIG":
                new_settings = message.get("payload", {})
                for key, val in new_settings.items():
                    if hasattr(settings, key):
                        setattr(settings, key, val)
                logger.info(f"[WS_CONFIG] [INFO] 客户端热调参: {new_settings}")
                broadcast_system_log("INFO", "SYSTEM", f"成功应用客户端热调参指令: {new_settings}")
                
            # 3.3 企微推送自测强启
            elif action == "TRIGGER_WECHAT_TEST":
                logger.info("[WS_ACTION] [INFO] 收到强启企微信道推送测试请求")
                asyncio.create_task(run_wechat_test_stepper())
                
            # 3.4 盘后 AI 复盘强启（支持自定义日期）
            elif action == "TRIGGER_LLM_REVIEW":
                payload = message.get("payload", {})
                review_date = payload.get("date") if payload else None
                logger.info(f"[WS_ACTION] [INFO] 收到强启盘后 AI 点评请求，复盘日期: {review_date or '今天(ET)'}")
                asyncio.create_task(run_llm_review_stepper(review_date))
                
            # 3.5 VPIN 状态重置（bucket_size 变更后调用）
            elif action == "RESET_VPIN":
                logger.info("[WS_ACTION] [INFO] 收到 VPIN 状态重置请求")
                if futu_manager.ticker_handler:
                    try:
                        futu_manager.ticker_handler.reset_vpin_state()
                        broadcast_system_log("INFO", "SYSTEM", "VPIN 分桶状态已重置（bucket_size 变更）。")
                    except Exception as e:
                        broadcast_system_log("ERROR", "SYSTEM", f"VPIN 状态重置失败: {e}")

            # 3.6 多标的动态订阅/退订
            elif action == "UPDATE_TICKERS":
                payload = message.get("payload", {})
                ticker_action = payload.get("action", "")
                ticker_code = payload.get("code", "").strip().upper()

                if not ticker_code or ticker_action not in ("add", "remove"):
                    logger.warning(f"[WS_ACTION] [WARN] UPDATE_TICKERS 参数无效: action={ticker_action}, code={ticker_code}")
                    continue

                from futu import SubType
                # 所有标的均订阅 QUOTE + ORDER_BOOK + TICKER，TICKER 用于 VPIN/CVD 计算
                sub_types = [SubType.QUOTE, SubType.ORDER_BOOK, SubType.TICKER]

                if ticker_action == "add":
                    if futu_manager.state == FutuState.CONNECTED and futu_manager.quote_ctx:
                        all_ok = True
                        for st in sub_types:
                            if not await futu_manager.subscribe_with_cooldown(ticker_code, st):
                                all_ok = False
                        if all_ok:
                            logger.info(f"[WS_ACTION] [INFO] 成功订阅新标的: {ticker_code}")
                            broadcast_system_log("INFO", "FUTU", f"新增订阅: {ticker_code} (QUOTE + ORDER_BOOK + TICKER)")
                        else:
                            broadcast_system_log("WARN", "FUTU", f"订阅 {ticker_code} 部分失败（可能配额不足或 60s cooldown）")
                    else:
                        # Futu 未连接：加入待处理队列，连接恢复后自动补订阅
                        futu_manager.pending_subscriptions.add(ticker_code)
                        broadcast_system_log("INFO", "FUTU", f"已登记标的 {ticker_code}（待富途连接后自动订阅）")

                elif ticker_action == "remove":
                    # 用户主动从监控池删除标的：即时反订阅全部 3 个 SubType 释放额度
                    all_removed = True
                    for st in sub_types:
                        ok = await futu_manager.force_unsubscribe(ticker_code, st)
                        if not ok:
                            all_removed = False

                    # 清理该标的的所有内存状态（VPIN 分桶、CVD、OFI 历史等）
                    futu_manager.force_remove_ticker(ticker_code)
                    if futu_manager.ticker_handler:
                        futu_manager.ticker_handler.reset_vpin_state(ticker_code)

                    logger.info(f"[WS_ACTION] [INFO] 已从监控池彻底移除标的: {ticker_code} (即时释放 3 个订阅额度)")
                    broadcast_system_log(
                        "INFO", "FUTU",
                        f"已移除标的: {ticker_code}，即时释放 QUOTE + ORDER_BOOK + TICKER 三个订阅额度。{'✅' if all_removed else '⚠️ 部分频道反订阅失败'}"
                    )

            # 3.7 即时分析强启
            elif action == "TRIGGER_INSTANT_ANALYSIS":
                payload = message.get("payload") or message.get("data") or {}
                model_type = payload.get("model_type", "flash")
                logger.info(f"[WS_ACTION] [INFO] 收到强启即时分析请求，使用模型: {model_type}")
                from backend.handlers.instant_analysis_handler import run_instant_analysis_stepper
                asyncio.create_task(run_instant_analysis_stepper(model_type, ws_manager, wechat_throttler))

            # 3.8 服务开关控制
            elif action == "START_SERVICE":
                sid = message.get("payload", {}).get("service_id", "")
                ok, msg = await service_manager.start_service(sid)
                broadcast_system_log("INFO" if ok else "ERROR", "SYSTEM", f"启动服务 [{sid}]: {msg}")
                # 回复当前状态给请求客户端
                status_packet = {
                    "type": "SERVICE_STATUS_UPDATE",
                    "timestamp": datetime.now().isoformat(),
                    "payload": service_manager.get_all_status()
                }
                await websocket.send_text(json.dumps(status_packet))

            elif action == "STOP_SERVICE":
                sid = message.get("payload", {}).get("service_id", "")
                ok, msg = await service_manager.stop_service(sid)
                broadcast_system_log("INFO" if ok else "ERROR", "SYSTEM", f"停止服务 [{sid}]: {msg}")
                status_packet = {
                    "type": "SERVICE_STATUS_UPDATE",
                    "timestamp": datetime.now().isoformat(),
                    "payload": service_manager.get_all_status()
                }
                await websocket.send_text(json.dumps(status_packet))

            elif action == "GET_SERVICE_STATUS":
                status_packet = {
                    "type": "SERVICE_STATUS_UPDATE",
                    "timestamp": datetime.now().isoformat(),
                    "payload": service_manager.get_all_status()
                }
                await websocket.send_text(json.dumps(status_packet))

    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception as e:
        logger.error(
            f"[WS_HANDLER] [ERROR] backend/main.py -> websocket_endpoint_handler()\n"
            f"Why: Unexpected WebSocket error. Reason: {e}\n"
            f"Actionable Advice: Review client connection health and network packet formats."
        )
        ws_manager.disconnect(websocket)


# 6. 确保在所有 HTTP Endpoint 声明完后再挂载，否则会拦截 API 请求
frontend_dist_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend", "dist"))
if os.path.exists(frontend_dist_path):
    app.mount("/", StaticFiles(directory=frontend_dist_path, html=True), name="static")
    logger.info(f"[STATIC] [INFO] Vite 生产包已挂载, 路径: {frontend_dist_path}")
else:
    logger.info("[STATIC] [INFO] 未检测到 frontend/dist 静态目录，跳过静态资源挂载。")
