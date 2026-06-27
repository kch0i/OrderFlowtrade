# -*- coding: utf-8 -*-
"""
Path: tests/test_wechat.py
Description: QQQ Option GEX & Microstructure System - WeChat Throttler and Splitter testing suite.
"""

import unittest
import asyncio
import time
import logging
from datetime import datetime, timedelta
import duckdb
from unittest.mock import patch

from backend.config import settings
from backend.db.connection import db_provider
from backend.push.wechat_throttler import WeChatThrottler, TokenBucket, WeChatPushTask, PushStatus, get_wechat_total_pushed_count, get_wechat_failed_persisted_count

# --- 统一日志标准 ---
class CorporateFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created)
        return dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def format(self, record):
        record.asctime = self.formatTime(record)
        return f"[{record.asctime}] [{record.levelname}] [{record.name}] {record.getMessage()}"

logger = logging.getLogger("TEST_WECHAT")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(CorporateFormatter())
    logger.addHandler(handler)
    logger.propagate = False


class TestWeChatThrottlerAndSplitter(unittest.IsolatedAsyncioTestCase):
    """
    企业微信消息推送令牌桶频控与 Markdown 智能自愈切分测试类
    """

    async def asyncSetUp(self):
        """
        初始化内存 DuckDB 以及 WeChatThrottler 实例供测试
        """
        # 1. 建立内存 DuckDB 连接
        self.db_conn = duckdb.connect(database=":memory:", read_only=False)
        # 初始化 db_provider 注入我们的连接
        db_provider._conn = self.db_conn
        
        # 2. 物理初始化 throttler 实例
        # 设定虚构的 Webhook URL
        self.webhook_url = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test_mock_token_123456"
        self.throttler = WeChatThrottler(db_conn=self.db_conn, webhook_url=self.webhook_url)
        self.throttler._init_db_schema()

    async def asyncTearDown(self):
        """
        关闭数据库物理句柄并安全停止协程
        """
        # 停止推送服务
        if self.throttler.is_running:
            await self.throttler.stop()
        self.db_conn.close()

    async def test_token_bucket_consume(self):
        """
        验证令牌桶的瞬时消费与充填平滑速率
        """
        # 建立一个小容量令牌桶进行快速高精度测试
        # 容量 3.0，每秒充 1.0 个令牌
        bucket = TokenBucket(capacity=3.0, refill_rate=1.0)
        
        # 1. 瞬间消费 3 个令牌应该全部通过
        res1 = await bucket.consume(1.0)
        res2 = await bucket.consume(1.0)
        res3 = await bucket.consume(1.0)
        self.assertTrue(res1)
        self.assertTrue(res2)
        self.assertTrue(res3)
        
        # 2. 此时桶空，第 4 次瞬间消费应该被拒绝
        res4 = await bucket.consume(1.0)
        self.assertFalse(res4)
        
        # 3. 等待 1.1 秒，应该充入 1.0 个以上令牌，可以成功消费一个
        await asyncio.sleep(1.1)
        res5 = await bucket.consume(1.0)
        self.assertTrue(res5)
        logger.info("[TEST_WECHAT] Passed token bucket manual consumption and refill test.")

    async def test_token_bucket_wait_and_consume(self):
        """
        验证 wait_and_consume 强行阻塞等待充填并获取令牌
        """
        bucket = TokenBucket(capacity=1.0, refill_rate=10.0) # 10 tokens/sec
        
        # 消费掉唯一的初始令牌
        await bucket.consume(1.0)
        
        # 再次请求 wait_and_consume 1 个令牌，应该能在一瞬间（~0.1秒）完成，不发生无限卡死
        start = time.time()
        await bucket.wait_and_consume(1.0)
        duration = time.time() - start
        
        self.assertLess(duration, 0.5)
        logger.info(f"[TEST_WECHAT] Passed wait_and_consume test. Waited for {duration:.4f}s.")

    def test_markdown_splitter_basic(self):
        """
        测试 markdown 正常切分，不超 4000 字节
        """
        # 创造 6000 字节的纯文本 (包含 150 行)
        long_text = "\n".join([f"This is normal line {i} to fill bytes" for i in range(150)])
        self.assertGreater(len(long_text.encode('utf-8')), 4000)
        
        segments = self.throttler._split_markdown(long_text, max_bytes=2000)
        
        self.assertGreater(len(segments), 1)
        for i, seg in enumerate(segments):
            seg_b = len(seg.encode('utf-8'))
            self.assertLessEqual(seg_b, 2000, f"Segment {i} bytes {seg_b} exceeds limit 2000!")
            
        # 拼回去应该和原文非常贴近
        logger.info(f"[TEST_WECHAT] Passed basic markdown splitting. Content length {len(long_text)} split into {len(segments)} segments.")

    def test_markdown_splitter_codeblock_healing(self):
        """
        测试代码块(```)在切片边界处执行状态机自愈（自动闭合与下一包自动重开）
        """
        code_text = (
            "Some preamble text here.\n"
            "```python\n"
            "def test_func():\n"
            "    print('Line 1 inside codeblock')\n"
            "    print('Line 2 inside codeblock')\n"
            "    print('Line 3 inside codeblock')\n"
            "    print('Line 4 inside codeblock')\n"
            "    print('Line 5 inside codeblock')\n"
            "```\n"
            "Some postamble text."
        )
        
        # 强行设置极小的 max_bytes，使得它必须在代码块内部切断
        # max_bytes = 100 字节，足以容纳开头几行
        segments = self.throttler._split_markdown(code_text, max_bytes=100)
        
        self.assertGreater(len(segments), 1)
        
        # 验证每一个切片，如果切片内部包含代码块内容，它必须是完整的 [```python ... ```]
        for idx, seg in enumerate(segments):
            lines = seg.splitlines()
            code_ticks = [line.strip() for line in lines if line.strip().startswith("```")]
            self.assertEqual(len(code_ticks) % 2, 0, f"Segment {idx} contains odd number of code block ticks! Segment content:\n{seg}")
            
            # 如果是中间包，开头必然重开：
            if idx > 0 and ("print" in seg or "def" in seg):
                self.assertTrue(lines[0].startswith("```python") or lines[0].startswith("```"), f"Segment {idx} did not auto-resume! Content:\n{seg}")
                
        logger.info("[TEST_WECHAT] Passed markdown codeblock state-machine healing and physical closure tests.")

    def test_markdown_long_line_char_splitting(self):
        """
        测试单行长度爆表时，采取字符切分保底机制
        """
        # 一行就长达 5000 字节
        giant_line = "A" * 5000
        segments = self.throttler._split_markdown(giant_line, max_bytes=2000)
        
        self.assertGreater(len(segments), 1)
        for idx, seg in enumerate(segments):
            seg_b = len(seg.encode('utf-8'))
            self.assertLessEqual(seg_b, 2000, f"Giant line split segment {idx} has bytes {seg_b} exceeding limit 2000!")
            
        logger.info("[TEST_WECHAT] Passed giant line character-splitting safety defense test.")

    async def test_wechat_throttler_database_failover(self):
        """
        测试在 HTTP 物理发送失败时，自动转储 DuckDB，并在网路恢复后自动 30s 重试补发
        """
        # 1. 启动 throttler，让后台协程跑起来
        await self.throttler.start()
        
        # 2. 我们通过修改 _send_http_payload 模拟微信网络全瘫痪
        async def mock_fail_send(content, task):
            return False
        self.throttler._send_http_payload = mock_fail_send
        
        # 3. 投递一个消息
        test_content = "This is an alert that should fail and go to DuckDB"
        await self.throttler.push_message(content=test_content, priority_high=False)
        
        # 4. 等待一下让消费协程处理完毕
        await asyncio.sleep(1.5)
        
        # 5. 校验 DuckDB failed_push_queue 表是否有一条 PENDING
        failed_count = get_wechat_failed_persisted_count()
        self.assertEqual(failed_count, 1)
        
        # 6. 网络自愈：让 _send_http_payload 变成成功
        async def mock_success_send(content, task):
            return True
        self.throttler._send_http_payload = mock_success_send
        
        # 7. 手动调整 DuckDB 中任务的 next_retry_time 为过去，模拟 30秒已过
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            past_time = datetime.now() - timedelta(seconds=10)
            conn.execute("UPDATE failed_push_queue SET next_retry_time = ?", (past_time,))
            
        # 8. 手动调用 _start_retry_loop 里面的核心扫描代码
        async def trigger_once():
            tasks_to_retry = []
            lock = db_provider.get_lock()
            with lock:
                conn = db_provider.get_connection()
                now = datetime.now()
                rows = conn.execute(
                    """
                    SELECT task_id, recipient_url, content, retry_count, max_retries
                    FROM failed_push_queue
                    WHERE status = 'PENDING'
                      AND next_retry_time <= ?
                      AND retry_count < max_retries
                    """,
                    (now,)
                ).fetchall()
                for row in rows:
                    tasks_to_retry.append({
                        "task_id": row[0],
                        "recipient_url": row[1],
                        "content": row[2],
                        "retry_count": row[3],
                        "max_retries": row[4]
                    })
            for t in tasks_to_retry:
                await self.throttler.push_message(content=t["content"], priority_high=False, task_id=t["task_id"])
                
        await trigger_once()
        
        # 等待一会，内存消费队列重新发送完毕，并调用 _update_db_status 更新 DB 状态为 SENT
        await asyncio.sleep(1.5)
        
        # 9. 断言 DuckDB 中的状态已经完美变更为 SENT (失败堆积归零)
        failed_count_after = get_wechat_failed_persisted_count()
        self.assertEqual(failed_count_after, 0)
        
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            status = conn.execute("SELECT status FROM failed_push_queue").fetchone()[0]
            self.assertEqual(status, "SENT")
            
        logger.info("[TEST_WECHAT] Passed WeChat throttler database failover, indexing, scanning, and automatic retrying test.")

    async def test_wechat_throttler_stress_test(self):
        """
        Stress-test the WeChat Webhook throttler.
        Push 30 massive markdown payloads (8000 bytes each) in 1 second.
        Assert that:
        - Message packets are split with clean markdown closing blocks.
        - Sending frequency stays under 15/minute (throttling and queuing work smoothly).
        - Failed sends are registered into the DuckDB retry database and re-sent successfully.
        """
        # 1. 启动 throttler
        await self.throttler.start()

        # 2. 构造 30 个 8000 字节的超长 markdown 消息 (带有代码块)
        payloads = []
        for i in range(30):
            header = f"### Stress Test Payload {i:02d}\n"
            code_block_start = "```python\n"
            # 每一行约 50 字节，生成 150 行，共约 7500 字节
            code_body = "".join([f"    print('Line {j:03d} in payload {i:02d} for QQQ options GEX stress testing.')\n" for j in range(150)])
            code_block_end = "```\n"
            footer = f"Footer for payload {i:02d}"
            payloads.append(header + code_block_start + code_body + code_block_end + footer)

        # 3. 拦截/Mock 微信发送 HTTP 调用，记录发送情况
        sent_contents = []
        sent_timestamps = []
        
        # 为了测试失败重试，我们让前 10 个发送请求失败，其余成功
        fail_count = 0
        async def mock_send(content, task):
            nonlocal fail_count
            sent_contents.append(content)
            sent_timestamps.append(time.time())
            
            if fail_count < 10:
                fail_count += 1
                return False  # 模拟失败
            return True  # 模拟成功

        self.throttler._send_http_payload = mock_send

        # 4. 使用 fast_sleep 模拟加速时间
        original_sleep = asyncio.sleep
        original_time = time.time
        virtual_time = 0.0
        start_real_time = original_time()

        def mock_time():
            return start_real_time + virtual_time

        async def fast_sleep(seconds):
            nonlocal virtual_time
            virtual_time += seconds
            await original_sleep(0.001)

        # 5. 瞬间推送 30 个超大 Payload
        with patch("asyncio.sleep", side_effect=fast_sleep), patch("time.time", side_effect=mock_time):
            # 将所有 30 个消息并发推送
            push_tasks = [self.throttler.push_message(p) for p in payloads]
            await asyncio.gather(*push_tasks)

            # 等待队列消费完毕
            start_wait_real = original_time()
            while not self.throttler.memory_queue.empty():
                await original_sleep(0.01)
                # 防止死锁安全阀 (测量真实运行秒数而非虚拟秒数)
                if original_time() - start_wait_real > 10.0:
                    break

            # 给一点尾部时间让当前正在执行的处理完成
            await original_sleep(0.1)

        # 6. 断言消息已被切片且正确闭合
        self.assertGreater(len(sent_contents), 30)
        for idx, seg in enumerate(sent_contents):
            # 检查代码块闭合对齐：每一段 of ``` 必须是偶数个
            lines = seg.splitlines()
            code_ticks = [line.strip() for line in lines if line.strip().startswith("```")]
            self.assertEqual(len(code_ticks) % 2, 0, f"Segment {idx} contains odd number of code block ticks!")

        # 7. 断言发送速率：除前 15 个突发外，后续的发送时间间隔必须 >= 4.0 虚拟秒 (即 15条/分钟 的频控限制)
        if len(sent_timestamps) > 15:
            intervals = []
            for k in range(15, len(sent_timestamps)):
                intervals.append(sent_timestamps[k] - sent_timestamps[k-1])
            avg_interval = sum(intervals) / len(intervals)
            # 理论上应该非常接近 4.0 秒
            self.assertGreaterEqual(avg_interval, 3.9)
            logger.info(f"[TEST_WECHAT] Passed throttling frequency check. Average interval after burst: {avg_interval:.2f}s (target >= 4.0s).")

        # 8. 断言失败存储：有 10 个包发送失败并进入 DuckDB
        failed_count = get_wechat_failed_persisted_count()
        self.assertEqual(failed_count, 10, f"Expected 10 failed sends in DuckDB, got {failed_count}")

        # 9. 测试重试与网路恢复：让后续发送全部成功
        async def mock_success_send(content, task):
            sent_contents.append(content)
            return True
        self.throttler._send_http_payload = mock_success_send

        # 手动调整 DuckDB 中的 next_retry_time 为过去，模拟 30 秒已过
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            past_time = datetime.now() - timedelta(seconds=10)
            conn.execute("UPDATE failed_push_queue SET next_retry_time = ?", (past_time,))

        # 手动调用重试扫描代码
        async def trigger_once_retry():
            tasks_to_retry = []
            lock = db_provider.get_lock()
            with lock:
                conn = db_provider.get_connection()
                now = datetime.now()
                rows = conn.execute(
                    """
                    SELECT task_id, recipient_url, content, retry_count, max_retries
                    FROM failed_push_queue
                    WHERE status = 'PENDING'
                      AND next_retry_time <= ?
                      AND retry_count < max_retries
                    """,
                    (now,)
                ).fetchall()
                for row in rows:
                    tasks_to_retry.append({
                        "task_id": row[0],
                        "recipient_url": row[1],
                        "content": row[2],
                        "retry_count": row[3],
                        "max_retries": row[4]
                    })
            for t in tasks_to_retry:
                await self.throttler.push_message(content=t["content"], priority_high=False, task_id=t["task_id"])

        # 再次使用 fast_sleep 加速发送重试消息
        with patch("asyncio.sleep", side_effect=fast_sleep), patch("time.time", side_effect=mock_time):
            await trigger_once_retry()
            # 等待队列清空
            start_wait_real = original_time()
            while not self.throttler.memory_queue.empty():
                await original_sleep(0.01)
                if original_time() - start_wait_real > 10.0:
                    break
            await original_sleep(0.1)

        # 断言所有失败的消息现在都成功发送，且 PENDING 计数归零
        failed_count_after = get_wechat_failed_persisted_count()
        self.assertEqual(failed_count_after, 0)

        with db_provider.get_lock():
            conn = db_provider.get_connection()
            status_list = [row[0] for row in conn.execute("SELECT status FROM failed_push_queue").fetchall()]
            self.assertTrue(all(s == "SENT" for s in status_list))

        logger.info("[TEST_WECHAT] Passed 30 massive payloads stress and automatic retry tests.")


if __name__ == "__main__":
    unittest.main()
