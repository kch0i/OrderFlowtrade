# -*- coding: utf-8 -*-
"""
Path: backend/push/wechat_throttler.py
Description: 企业微信智能令牌桶限流推送与长文本分包切分管理器。
"""

import asyncio
import time
import uuid
import logging
import httpx
from datetime import datetime, timedelta
from enum import Enum
from typing import List, Optional, Tuple, Dict, Any
import duckdb

from backend.config import settings
from backend.db.connection import db_provider

# --- 统一日志标准 ---
class CorporateFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created)
        return dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def format(self, record):
        record.asctime = self.formatTime(record)
        return f"[{record.asctime}] [{record.levelname}] [{record.name}] {record.getMessage()}"

logger = logging.getLogger("WeChat Throttler")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(CorporateFormatter())
    logger.addHandler(handler)
    logger.propagate = False

_total_pushed_count = 0


class PushStatus(str, Enum):
    PENDING = "PENDING"
    FAILED = "FAILED"
    SENT = "SENT"


class WeChatPushTask:
    """企业微信推送任务实体数据类"""
    def __init__(
        self,
        content: str,
        task_id: Optional[str] = None,
        recipient_url: Optional[str] = None,
        retry_count: int = 0,
        max_retries: int = 5,
        timestamp: Optional[datetime] = None
    ):
        self.task_id: str = task_id or f"msg_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        self.content: str = content
        self.recipient_url: str = recipient_url or settings.WECHAT_WEBHOOK_URL
        self.retry_count: int = retry_count
        self.max_retries: int = max_retries
        self.timestamp: datetime = timestamp or datetime.now()


class TokenBucket:
    """令牌桶算法限流器"""
    def __init__(self, capacity: float, refill_rate: float):
        self.capacity: float = capacity          # 桶最大容量（如 15.0）
        self.refill_rate: float = refill_rate    # 每秒补充速率（如 15/60 = 0.25）
        self.tokens: float = capacity            # 当前可用令牌数
        self.last_update: float = time.time()    # 上次刷新时间戳
        self._lock = asyncio.Lock()

    async def consume(self, tokens_to_consume: float = 1.0) -> bool:
        """尝试消费指定数量的令牌，若不足则返回 False"""
        async with self._lock:
            self._refill()
            if self.tokens >= tokens_to_consume:
                self.tokens -= tokens_to_consume
                return True
            return False

    async def wait_and_consume(self, tokens_to_consume: float = 1.0) -> None:
        """强行阻塞等待，直到获取到足够令牌并消费"""
        while True:
            async with self._lock:
                self._refill()
                if self.tokens >= tokens_to_consume:
                    self.tokens -= tokens_to_consume
                    return
                # 计算需要等待的物理秒数
                needed_tokens = tokens_to_consume - self.tokens
                sleep_seconds = needed_tokens / self.refill_rate
            await asyncio.sleep(sleep_seconds)

    def _refill(self) -> None:
        """内部刷新令牌数量（无锁保护，必须在外部 Lock 块中调用）"""
        now = time.time()
        delta_t = now - self.last_update
        self.tokens = min(self.capacity, self.tokens + delta_t * self.refill_rate)
        self.last_update = now


class WeChatThrottler:
    """企业微信限流、切分、持久化与自动重试推送中心"""
    def __init__(self, db_conn: Optional[duckdb.DuckDBPyConnection] = None, webhook_url: Optional[str] = None):
        self.db_conn = db_conn or db_provider.get_connection()
        self.webhook_url = webhook_url or settings.WECHAT_WEBHOOK_URL
        # 令牌桶配置：最大容量 15.0，每秒自动生产 0.25 个令牌 (一分钟刚好 15 个)
        self.limiter = TokenBucket(capacity=15.0, refill_rate=15.0 / 60.0)
        self.memory_queue: asyncio.Queue[WeChatPushTask] = asyncio.Queue()
        self.is_running: bool = False
        self._worker_task: Optional[asyncio.Task] = None
        self._retry_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """拉起推送守护协程与 30s 自动补发扫描器"""
        self.is_running = True
        self._init_db_schema()
        self._worker_task = asyncio.create_task(self._process_queue())
        self._retry_task = asyncio.create_task(self._start_retry_loop())
        logger.info("[WeChat Throttler] 🟢 企业微信消息推送引擎及 30s 自动重试守护任务启动成功。")

    async def stop(self) -> None:
        """安全停止推送器"""
        self.is_running = False
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        if self._retry_task:
            self._retry_task.cancel()
            try:
                await self._retry_task
            except asyncio.CancelledError:
                pass
        logger.info("[WeChat Throttler] 🔴 企业微信消息推送引擎已终止。")

    async def push_message(self, content: str, priority_high: bool = False, task_id: Optional[str] = None) -> None:
        """外部调用入口：将消息内容包装成 WeChatPushTask 并压入待推送队列"""
        if not content or not content.strip():
            return
            
        task = WeChatPushTask(content=content, task_id=task_id, recipient_url=self.webhook_url)
        
        # 智能切片
        segments = self._split_markdown(task.content)
        
        # 将切片包装成独立的子任务投递
        for idx, seg in enumerate(segments):
            # 如果是切片，可以给 task_id 加上后缀以防主键冲突
            seg_task_id = f"{task.task_id}_{idx}" if len(segments) > 1 else task.task_id
            seg_task = WeChatPushTask(
                content=seg,
                task_id=seg_task_id,
                recipient_url=task.recipient_url,
                retry_count=task.retry_count,
                max_retries=task.max_retries,
                timestamp=task.timestamp
            )
            
            if priority_high:
                await self.memory_queue.put(seg_task)
            else:
                await self.memory_queue.put(seg_task)
                
        logger.info(f"[WeChat Throttler] Pushed message (split into {len(segments)} segments) to memory queue.")

    def _init_db_schema(self) -> None:
        """在 DuckDB 中建立失败消息表"""
        lock = db_provider.get_lock()
        with lock:
            try:
                self.db_conn.execute("""
                CREATE TABLE IF NOT EXISTS failed_push_queue (
                    task_id VARCHAR(64) PRIMARY KEY,
                    timestamp TIMESTAMP NOT NULL,
                    recipient_url TEXT NOT NULL,
                    content TEXT NOT NULL,
                    retry_count INTEGER DEFAULT 0,
                    max_retries INTEGER DEFAULT 5,
                    last_error TEXT,
                    status VARCHAR(16) DEFAULT 'PENDING',
                    next_retry_time TIMESTAMP NOT NULL
                );
                """)
            except Exception as e:
                logger.error(
                    f"[WeChat Throttler] [ERROR] failed to init database schema: {e}\n"
                    f"Where: _init_db_schema()\n"
                    f"Actionable Advice: Please check if DuckDB has lock issues."
                )

    async def _process_queue(self) -> None:
        """主消费循环：从内存 queue 中调取任务，申请令牌，智能切分并调用微信 HTTP API"""
        while self.is_running:
            try:
                task = await self.memory_queue.get()
                
                # 消费令牌
                await self.limiter.wait_and_consume(1.0)
                
                # 发送
                success = await self._send_http_payload(task.content, task)
                
                if success:
                    global _total_pushed_count
                    _total_pushed_count += 1
                    
                    # 检查是否是在数据库中的任务，若是，更新其状态为 SENT
                    await self._update_db_status(task.task_id, "SENT")
                else:
                    # 写入 DuckDB 暂存，等待重试
                    await self._save_to_db(task, "HTTP Send Failure")
                    
                self.memory_queue.task_done()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[WeChat Throttler] Error in _process_queue: {e}")
                await asyncio.sleep(1.0)

    def _split_markdown(self, content: str, max_bytes: int = 4000) -> List[str]:
        """将超过最大字节数的 Markdown 文本按换行自然切分，并针对代码块(```)执行状态机自愈，返回合法子包列表"""
        if len(content.encode('utf-8')) <= max_bytes:
            return [content]
            
        lines = content.splitlines()
        segments = []
        current_segment = []
        current_bytes = 0
        
        in_code_block = False
        code_block_lang = "python"
        
        for line in lines:
            line_bytes = len(line.encode('utf-8')) + 1  # 计入换行符
            
            # 检测是否进入或退出代码块
            if line.strip().startswith("```"):
                in_code_block = not in_code_block
                if in_code_block:
                    lang = line.strip().lstrip("`").strip()
                    code_block_lang = lang if lang else "python"
            
            # 预估加上这一行是否会超限
            # 考虑到如果需要自动补齐 ``` 尾部，需预留 10 字节安全裕度
            reserve_bytes = 10 if in_code_block else 0
            if current_bytes + line_bytes + reserve_bytes > max_bytes:
                # 极端情况：如果当前段是空的，说明单行就超过了最大限制，必须强行截断
                if not current_segment:
                    # 字符保底硬切割
                    line_data = line.encode('utf-8')
                    while len(line_data) > max_bytes:
                        chunk_data = line_data[:max_bytes - 100]
                        line_data = line_data[max_bytes - 100:]
                        segments.append(chunk_data.decode('utf-8', errors='ignore'))
                    line = line_data.decode('utf-8', errors='ignore')
                    line_bytes = len(line.encode('utf-8')) + 1
                
                if in_code_block:
                    # 1. 强行闭合上一包的代码块
                    current_segment.append("```")
                    segments.append("\n".join(current_segment))
                    # 2. 在下一包开头重开代码块并补齐语言标识
                    current_segment = [f"```{code_block_lang}", line]
                    current_bytes = len(f"```{code_block_lang}\n{line}\n".encode('utf-8'))
                else:
                    # 正常切分
                    segments.append("\n".join(current_segment))
                    current_segment = [line]
                    current_bytes = line_bytes
            else:
                current_segment.append(line)
                current_bytes += line_bytes

        if current_segment:
            if in_code_block:
                current_segment.append("```")
            segments.append("\n".join(current_segment))
            
        return [seg for seg in segments if seg.strip()]

    async def _send_http_payload(self, content: str, task: WeChatPushTask) -> bool:
        """物理执行 HTTP POST 企微 Webhook，返回是否成功"""
        if not self.webhook_url:
            logger.warning("[WeChat Throttler] ⚠️ Webhook URL is empty, skipping physical send.")
            return False
            
        payload = {
            "msgtype": "markdown",
            "markdown": {
                "content": content
            }
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(self.webhook_url, json=payload)
                if res.status_code == 200:
                    ret = res.json()
                    if ret.get("errcode") == 0:
                        return True
                    else:
                        logger.error(f"[WeChat Throttler] WeChat Server returned error: {ret}")
                        return False
                else:
                    logger.error(f"[WeChat Throttler] HTTP Status Code: {res.status_code}")
                    return False
        except Exception as e:
            logger.error(f"[WeChat Throttler] Network Error sending to WeChat: {e}")
            return False

    async def _save_to_db(self, task: WeChatPushTask, error_msg: str) -> None:
        """将失败的任务写入 DuckDB 暂存"""
        lock = db_provider.get_lock()
        with lock:
            try:
                now = datetime.now()
                # 设定下次重试时间为 30 秒后
                next_retry = now + timedelta(seconds=30)
                
                # Check if task already exists
                exists = self.db_conn.execute("SELECT COUNT(*) FROM failed_push_queue WHERE task_id = ?", (task.task_id,)).fetchone()[0]
                if exists > 0:
                    self.db_conn.execute("""
                    UPDATE failed_push_queue 
                    SET retry_count = retry_count + 1,
                        last_error = ?,
                        next_retry_time = ?
                    WHERE task_id = ?
                    """, (error_msg, next_retry, task.task_id))
                else:
                    self.db_conn.execute("""
                    INSERT INTO failed_push_queue (task_id, timestamp, recipient_url, content, retry_count, max_retries, last_error, status, next_retry_time)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
                    """, (task.task_id, now, task.recipient_url, task.content, task.retry_count, task.max_retries, error_msg, next_retry))
            except Exception as e:
                logger.error(f"[WeChat Throttler] Failed to save failure to database: {e}")

    async def _update_db_status(self, task_id: str, status: str) -> None:
        """更新数据库任务状态"""
        lock = db_provider.get_lock()
        with lock:
            try:
                # 检查是否存在
                exists = self.db_conn.execute("SELECT COUNT(*) FROM failed_push_queue WHERE task_id = ?", (task_id,)).fetchone()[0]
                if exists > 0:
                    self.db_conn.execute("""
                    UPDATE failed_push_queue 
                    SET status = ?
                    WHERE task_id = ?
                    """, (status, task_id))
            except Exception as e:
                logger.error(f"[WeChat Throttler] Failed to update status in database: {e}")

    async def _start_retry_loop(self) -> None:
        """每隔 30 秒，扫描 DuckDB 中的 PENDING 记录并执行退避重试"""
        while self.is_running:
            try:
                await asyncio.sleep(30.0)
                
                tasks_to_retry = []
                lock = db_provider.get_lock()
                with lock:
                    try:
                        now = datetime.now()
                        rows = self.db_conn.execute("""
                        SELECT task_id, recipient_url, content, retry_count, max_retries 
                        FROM failed_push_queue 
                        WHERE status = 'PENDING' 
                          AND next_retry_time <= ? 
                          AND retry_count < max_retries 
                        ORDER BY timestamp ASC;
                        """, (now,)).fetchall()
                        for row in rows:
                            tasks_to_retry.append({
                                "task_id": row[0],
                                "recipient_url": row[1],
                                "content": row[2],
                                "retry_count": row[3],
                                "max_retries": row[4]
                            })
                    except Exception as e:
                        logger.error(f"[WeChat Throttler] Failed to query failures for retry: {e}")
                
                for task_dict in tasks_to_retry:
                    # 重新投递发送
                    # 重新打包，递增 retry_count
                    seg_task = WeChatPushTask(
                        content=task_dict["content"],
                        task_id=task_dict["task_id"],
                        recipient_url=task_dict["recipient_url"],
                        retry_count=task_dict["retry_count"] + 1,
                        max_retries=task_dict["max_retries"]
                    )
                    await self.memory_queue.put(seg_task)
                    logger.info(f"[WeChat Throttler] Retrying message {task_dict['task_id']}...")
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[WeChat Throttler] Exception in retry loop: {e}")


def get_wechat_total_pushed_count() -> int:
    """获取累计推送消息数"""
    global _total_pushed_count
    return _total_pushed_count


def get_wechat_failed_persisted_count() -> int:
    """获取数据库里挂起或失败的队列消息数"""
    lock = db_provider.get_lock()
    with lock:
        try:
            conn = db_provider.get_connection()
            res = conn.execute("SELECT COUNT(*) FROM failed_push_queue WHERE status = 'PENDING'").fetchone()
            return res[0] if res else 0
        except Exception:
            return 0
