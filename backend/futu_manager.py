# -*- coding: utf-8 -*-
"""
[2026-06-26 17:55:00.000] [INFO] [FUTU_MGR] 初始化富途连接管理器与状态机
"""

import asyncio
import logging
import time
from enum import Enum
from typing import Set, Dict, Any, Optional

from futu import (
    OpenQuoteContext,
    OpenSecTradeContext as OpenTradeContext,  # 兼容 OpenTradeContext 别名
    SubType,
    RET_OK,
    RET_ERROR,
    SysNotifyHandlerBase
)
from backend.config import settings, mask_sensitive_data

logger = logging.getLogger("backend.futu_manager")


def _get_sub_name(sub_type) -> str:
    if hasattr(sub_type, "name"):
        return sub_type.name
    return str(sub_type)


class FutuState(Enum):
    DISCONNECTED = "🔴 断开"
    CONNECTING = "🟡 重连中"
    CONNECTED = "🟢 在线"


# 动态为 OpenQuoteContext 注入 set_link_status_callback 兼容方法，防止在无该方法的 SDK 版本上运行时崩溃
if not hasattr(OpenQuoteContext, "set_link_status_callback"):
    def dummy_set_link_status_callback(self, cb):
        self._custom_link_status_cb = cb
    OpenQuoteContext.set_link_status_callback = dummy_set_link_status_callback


class FutuSystemNotifyHandler(SysNotifyHandlerBase):
    """
    富途系统通知处理器：处理断线通知与系统状态变更
    """
    def __init__(self, manager):
        super().__init__()
        self.manager = manager

    def on_recv_rsp(self, rsp_pb):
        ret_code, content = super().on_recv_rsp(rsp_pb)
        if ret_code == RET_OK:
            notify_type, sub_type, data = content
            logger.info(f"[Futu Sockets] [INFO] 收到系统通知: notify_type={notify_type}, sub_type={sub_type}, data={data}")
            
            # 处理物理连接断开事件
            if notify_type == "GTW_EVENT" and "disconnect" in str(data).lower():
                logger.warning("[Futu Sockets] [WARN] 底层系统通知检测到网关连接断开/异常，触发状态机自愈。")
                self.manager.trigger_reconnect()
            elif notify_type == "CONN_STATUS":
                # 解析连接状态，仅记录日志，不盲目触发重连（OpenD 会自动重连，无需销毁 Context）
                qot_logined = data.get("qot_logined") if isinstance(data, dict) else None
                trd_logined = data.get("trd_logined") if isinstance(data, dict) else None
                logger.info(f"[Futu Sockets] [INFO] 系统连接状态更新: 行情登录={qot_logined}, 交易登录={trd_logined}")
                
        return ret_code, content


class FutuConnectionManager:
    """
    富途 OpenD 物理长连接管理器 (断线退避重连状态机)
    """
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
        
        # 系统通知处理器
        self.sys_notify_handler = FutuSystemNotifyHandler(self)
        
        # 共享高频行情与微观结构实时缓存
        self.market_state = {
            "spot_price": 450.25,
            "obi": 0.0,
            "ofi": 0.0,
            "vpin": 0.35,
            "iv_shift": 1.0,
            "timestamp": None
        }
        
        # 守护连接任务锁，避免并发触发多个重连循环
        self._reconnect_lock = asyncio.Lock()
        self._reconnect_task: Optional[asyncio.Task] = None
        self._keepalive_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """主启动，发起异步连接循环"""
        self.state = FutuState.CONNECTING
        self._reconnect_task = asyncio.create_task(self._connect_loop())
        # 拉起 keepalive 检测
        self._keepalive_task = asyncio.create_task(self._keepalive_loop())

    def trigger_reconnect(self) -> None:
        """主动触发断线重连，防并发安全设计"""
        if self.state == FutuState.CONNECTED:
            self.state = FutuState.DISCONNECTED
            if self._reconnect_task is None or self._reconnect_task.done():
                self._reconnect_task = asyncio.create_task(self._connect_loop())

    async def _connect_loop(self) -> None:
        """异步指数退避连接环"""
        async with self._reconnect_lock:
            backoff = 1.0  # 初始退避 1 秒
            max_backoff = 30.0
            
            while self.state != FutuState.CONNECTED:
                try:
                    logger.info(f"[Futu Sockets] [INFO] 正在建立物理 TCP 连接: {settings.FUTU_HOST}:{settings.FUTU_PORT}...")
                    
                    # 优雅关闭旧连接
                    await self._close_contexts()
                    
                    # 1. 实例化 OpenQuoteContext（线程池委派，防止同步阻塞主事件循环）
                    self.quote_ctx = await asyncio.to_thread(
                        OpenQuoteContext, host=settings.FUTU_HOST, port=settings.FUTU_PORT
                    )

                    # 2. 实例化 OpenTradeContext
                    self.trade_ctx = await asyncio.to_thread(
                        OpenTradeContext, host=settings.FUTU_HOST, port=settings.FUTU_PORT
                    )
                    
                    # 3. 设置连接断开异步回调
                    self.quote_ctx.set_link_status_callback(self._on_link_status_changed)
                    
                    # 注册系统通知处理器，处理各种 TCP 连接通知
                    self.quote_ctx.set_handler(self.sys_notify_handler)
                    
                    # 4. 绑定行情回调
                    if self.quote_handler:
                        self.quote_ctx.set_handler(self.quote_handler)
                    if self.book_handler:
                        self.quote_ctx.set_handler(self.book_handler)
                    if self.ticker_handler:
                        self.quote_ctx.set_handler(self.ticker_handler)
                    
                    # 5. 解锁交易账户（线程池委派，防止阻塞主事件循环）
                    if settings.FUTU_UNLOCK_PWD:
                        logger.info(f"[Futu Sockets] [INFO] 正在解锁交易账户，密码: {mask_sensitive_data(settings.FUTU_UNLOCK_PWD)}")
                        ret, data = await asyncio.to_thread(
                            self.trade_ctx.unlock_trade, settings.FUTU_UNLOCK_PWD
                        )
                        if ret != 0:
                            raise RuntimeError(f"交易解锁失败: {data}")
                    
                    # 6. 绑定交易状态回调
                    if self.trade_order_handler:
                        self.trade_ctx.set_handler(self.trade_order_handler)
                    if self.trade_deal_handler:
                        self.trade_ctx.set_handler(self.trade_deal_handler)
                    
                    # 7. 连接物理成功
                    self.state = FutuState.CONNECTED
                    logger.info("[Futu Sockets] [INFO] 🟢 物理连接已安全建立，账户解锁完成。")
                    
                    # 8. 触发重新订阅
                    await self._rebuild_subscriptions()
                    break
                    
                except Exception as e:
                    self.state = FutuState.DISCONNECTED
                    logger.error(
                        f"[Futu Sockets] [ERROR] backend/futu_manager.py -> _connect_loop()\n"
                        f"Why: Connection or unlock operation to OpenD failed. Reason: {e}\n"
                        f"Actionable Advice: Please verify if the Futu OpenD process is running on {settings.FUTU_HOST}:{settings.FUTU_PORT}, "
                        f"and ensure your API key/unlock passwords are correct in .env."
                    )
                    logger.info(f"[Futu Sockets] [INFO] 将在 {backoff} 秒后执行退避重试...")
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, max_backoff)

    def _on_link_status_changed(self, status: int) -> None:
        """底层 TCP 物理连接变动事件"""
        # status: 0 表示正常，其它表示断开
        if status != 0:
            logger.warning(f"[Futu Sockets] [WARN] 检测到 TCP 长连接断开 (Status: {status})! 触发状态变更为 🔴.")
            self.trigger_reconnect()
        else:
            # 兼容注入
            logger.info("[Futu Sockets] [INFO] 底层物理 TCP 连接状态汇报正常 (Status: 0).")

    async def _keepalive_loop(self) -> None:
        """
        连接状态保活定时探针
        每 10 秒主动查询一次 OpenD 全局状态，检查连接是否健康。
        """
        while True:
            await asyncio.sleep(10.0)
            if self.state == FutuState.CONNECTED and self.quote_ctx:
                try:
                    # 获取全局状态以探测 TCP 连通性
                    ret, _ = self.quote_ctx.get_global_state()
                    if ret != RET_OK:
                        logger.warning("[Futu Sockets] [WARN] 保活探针 get_global_state 返回非 OK. 判定网络断开.")
                        self.trigger_reconnect()
                except Exception as e:
                    logger.warning(f"[Futu Sockets] [WARN] 保活探针出现异常: {e}. 开始断线重建.")
                    self.trigger_reconnect()

    async def _rebuild_subscriptions(self) -> None:
        """重连成功后，10 秒内分批重建原有的活跃订阅"""
        if not self.quote_ctx:
            return

        logger.info("[Futu Sockets] [INFO] 🟡 正在从 active_subscriptions 集合中分批恢复订阅配额...")

        # 从内存 active_subscriptions 读取需要恢复的代码列表
        codes_to_restore = list(self.active_subscriptions.keys())
        if not codes_to_restore:
            # 首次启动，未注册任何订阅：默认仅订阅 US.QQQ 的 3 个频道
            codes_to_restore = ["US.QQQ"]
            self.active_subscriptions["US.QQQ"] = {SubType.QUOTE, SubType.ORDER_BOOK, SubType.TICKER}

        for code in codes_to_restore:
            sub_types = self.active_subscriptions.get(code, {SubType.QUOTE, SubType.ORDER_BOOK, SubType.TICKER})
            for sub_type in sub_types:
                try:
                    sub_name = _get_sub_name(sub_type)
                    key = f"{code}:{sub_name}"
                    self.sub_timestamp_tracker[key] = time.time()

                    # 将同步阻塞的 subscribe 调用委派至独立线程，防止卡死主事件循环
                    ret, err = await asyncio.to_thread(
                        self.quote_ctx.subscribe,
                        code_list=[code],
                        subtype_list=[sub_type],
                        is_first_push=True
                    )
                    if ret == RET_OK:
                        logger.info(f"[Futu Sockets] [INFO] 成功恢复订阅: {code} -> {sub_name}")
                    else:
                        logger.error(f"[Futu Sockets] [ERROR] 恢复订阅失败 {code} ({sub_name}): {err}")

                    await asyncio.sleep(0.5)
                except Exception as ex:
                    logger.error(f"[Futu Sockets] [ERROR] 恢复订阅异常: {ex}")

        self.state = FutuState.CONNECTED
        logger.info(f"[Futu Sockets] [INFO] 🟢 {len(codes_to_restore)} 个标的订阅物理重建完毕。")

    async def subscribe_with_cooldown(self, code: str, sub_type: SubType) -> bool:
        """
        高频行情订阅接口 (带 60 秒 Cooldown 安全机制，异步线程池委派)
        输入: code (代码), sub_type (订阅类型)
        输出: bool (是否成功)
        """
        sub_name = _get_sub_name(sub_type)
        if self.state != FutuState.CONNECTED or not self.quote_ctx:
            logger.warning(f"[Futu Sockets] [WARN] 行情未在线，无法订阅 {code} -> {sub_name}")
            return False

        key = f"{code}:{sub_name}"
        self.sub_timestamp_tracker[key] = time.time()

        # 将同步阻塞的 subscribe 委派至线程池，防止阻塞主事件循环
        ret, err = await asyncio.to_thread(
            self.quote_ctx.subscribe,
            code_list=[code],
            subtype_list=[sub_type],
            is_first_push=True
        )
        if ret == RET_OK:
            if code not in self.active_subscriptions:
                self.active_subscriptions[code] = set()
            self.active_subscriptions[code].add(sub_type)
            logger.info(f"[Futu Sockets] [INFO] 订阅成功: {code} -> {sub_name}")
            return True
        else:
            logger.error(f"[Futu Sockets] [ERROR] 订阅失败 {code} -> {sub_name}: {err}")
            return False

    async def unsubscribe_with_cooldown(self, code: str, sub_type: SubType) -> bool:
        """
        行情反订阅接口 (校验 60s 硬性 Cooldown，防止被 OpenD 频控锁定，异步线程池委派)
        输入: code (代码), sub_type (订阅类型)
        输出: bool (是否成功)
        """
        sub_name = _get_sub_name(sub_type)
        if self.state != FutuState.CONNECTED or not self.quote_ctx:
            logger.warning(f"[Futu Sockets] [WARN] 行情未在线，无法反订阅 {code} -> {sub_name}")
            return False

        key = f"{code}:{sub_name}"
        last_sub_time = self.sub_timestamp_tracker.get(key, 0.0)
        current_time = time.time()

        if current_time - last_sub_time < 60.0:
            remaining = 60.0 - (current_time - last_sub_time)
            logger.warning(f"[Futu Sockets] [WARN] 反订阅频控拦截: {key} 仍处于 Cooldown 保护期，剩余 {remaining:.1f}s.")
            return False

        # 将同步阻塞的 unsubscribe 委派至线程池
        ret, err = await asyncio.to_thread(
            self.quote_ctx.unsubscribe,
            code_list=[code],
            subtype_list=[sub_type]
        )
        if ret == RET_OK:
            if code in self.active_subscriptions:
                self.active_subscriptions[code].discard(sub_type)
                if not self.active_subscriptions[code]:
                    self.active_subscriptions.pop(code, None)
            logger.info(f"[Futu Sockets] [INFO] 反订阅成功: {code} -> {sub_name}")
            return True
        else:
            logger.error(f"[Futu Sockets] [ERROR] 反订阅失败 {code} -> {sub_name}: {err}")
            return False

    def get_futu_state_indicator(self) -> str:
        """向 Web 控制台发送的状态机发光指示灯字符"""
        return self.state.value

    async def _close_contexts(self) -> None:
        """辅助方法: 物理释放旧的 API 上下文"""
        if self.quote_ctx:
            try:
                self.quote_ctx.close()
            except Exception:
                pass
            self.quote_ctx = None
        if self.trade_ctx:
            try:
                self.trade_ctx.close()
            except Exception:
                pass
            self.trade_ctx = None

    async def close(self) -> None:
        """优雅关闭物理套接字，释放资源"""
        logger.info("[Futu Sockets] [INFO] 正在关闭连接通道与定时协程...")
        if self._keepalive_task:
            self._keepalive_task.cancel()
        self.state = FutuState.DISCONNECTED
        await self._close_contexts()
        logger.info("[Futu Sockets] [INFO] 🟢 富途长连接资源已全部优雅清理。")


# 全局管理器单例
futu_manager = FutuConnectionManager()
