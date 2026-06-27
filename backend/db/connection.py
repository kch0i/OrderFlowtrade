# -*- coding: utf-8 -*-
"""
[2026-06-26 17:55:00.000] [INFO] [DB_CONN] 建立与自举 DuckDB 数据库连接
"""

import os
import duckdb
import threading
import logging
import time
from typing import Generator
from backend.config import settings

logger = logging.getLogger("backend.db.connection")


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
        """
        初始化数据库：确保目录存在、建立物理连接、执行库表 Bootstrap 自举
        输入: db_path (数据库文件路径)
        输出: 无
        """
        with self._lock:
            if self._conn is not None:
                return
            
            # 1. 确保物理文件夹存在
            db_dir = os.path.dirname(db_path)
            if db_dir and not os.path.exists(db_dir):
                os.makedirs(db_dir, exist_ok=True)
                
            # 2. 物理连接 DuckDB
            # 采用单个长物理连接，由 Lock 锁控制并发
            logger.info(f"[DB_CONN] [INFO] 正在初始化 DuckDB 连接，路径: {db_path}")
            try:
                self._conn = duckdb.connect(database=db_path, read_only=False)
            except Exception as e:
                logger.error(
                    f"[DB_CONN] [ERROR] backend/db/connection.py -> initialize()\n"
                    f"Why: Failed to connect to DuckDB file at {db_path}. Reason: {e}\n"
                    f"Actionable Advice: Please verify if the database file is already locked by another process or if the directory path has correct write permissions."
                )
                raise e
            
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
        物理上创建项目所依赖的所有 6 张核心时序与业务数据表。
        """
        logger.info("[DB_CONN] [INFO] 开始执行数据库库表自举 (Bootstrap)...")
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
            # 2. 微观不平衡度指标历史表 (用于分位数滚动计算，支持多标的)
            """
            DROP TABLE IF EXISTS micro_metrics_history;
            CREATE TABLE micro_metrics_history (
                timestamp TIMESTAMP,
                ticker VARCHAR(16),
                ofi DOUBLE,
                obi DOUBLE,
                vpin DOUBLE,
                iv_shift DOUBLE,
                PRIMARY KEY (timestamp, ticker)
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
            """,
            # 6. 微信消息重试队列时序表
            """
            CREATE TABLE IF NOT EXISTS wechat_retry_queue (
                msg_id VARCHAR(64) PRIMARY KEY,
                timestamp TIMESTAMP,
                message TEXT,
                status VARCHAR(16),            -- 'pending', 'failed', 'sent'
                retry_count INTEGER,
                last_error TEXT
            );
            """
        ]
        
        # 利用物理连接依次执行
        try:
            for sql in bootstrap_queries:
                self._conn.execute(sql)
            logger.info("[DB_CONN] [INFO] 🟢 DuckDB 数据库自举完成，六张核心表检查/创建成功。")
        except Exception as e:
            logger.error(
                f"[DB_CONN] [ERROR] backend/db/connection.py -> _bootstrap_tables()\n"
                f"Why: SQL execution failed during Bootstrap. Reason: {e}\n"
                f"Actionable Advice: Please verify if the SQL syntax or DuckDB version is correct and if existing tables have conflicting schemas."
            )
            raise e


# 全局单例句柄
db_provider = DuckDBConnectionProvider()


def get_db_connection() -> Generator[duckdb.DuckDBPyConnection, None, None]:
    """
    供 FastAPI 依赖注入使用的 Generator，支持 with 语法
    实现互斥死锁捕获与释放机制 (5秒超时自动释放重置)
    """
    lock = db_provider.get_lock()
    acquired = lock.acquire(timeout=5.0)
    
    if not acquired:
        logger.error(
            "[DB_CONN] [ERROR] backend/db/connection.py -> get_db_connection()\n"
            "Why: DuckDB physical write lock acquisition timed out after 5.0 seconds.\n"
            "Actionable Advice: Check for long-running transactions, slow queries, or deadlocks in high-frequency threads. "
            "The lock will now be forcefully released and reset to prevent system deadlock."
        )
        try:
            lock.release()
        except RuntimeError:
            pass # 锁没有被本线程拥有
        
        # 强制释放后重新尝试获取
        lock.acquire()
        
    try:
        yield db_provider.get_connection()
    finally:
        try:
            lock.release()
        except RuntimeError:
            pass
