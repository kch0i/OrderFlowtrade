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
        物理上创建项目所依赖的所有核心时序与业务数据表。
        包含统一管理的 ticker_history, deal_history, order_history 等表。
        """
        logger.info("[DB_CONN] [INFO] 开始执行数据库库表自举 (Bootstrap)...")
        bootstrap_queries = [
            # 1. QQQ 正股/期权价格与 Greeks 高频时序表 (秒级更新)
            #    volume 字段存储区间增量（当前帧累计量 - 上一帧累计量），非 Futu 原始累计量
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
            # 2. 微观不平衡度指标历史表 (用于分位数滚动计算 + 策略回测，支持多标的)
            #    source: 'live' = 真实行情, 'simulated' = 离线仿真, QuantileNormalizer 仅取 'live'
            """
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
                code VARCHAR(32),
                qty INTEGER,
                cost_price DOUBLE,
                updated_time TIMESTAMP,
                PRIMARY KEY (acc_id, code)
            );
            """,
            # 5. 盘后交易导师点评表
            """
            CREATE TABLE IF NOT EXISTS trade_reviews (
                date DATE PRIMARY KEY,
                acc_id VARCHAR(32),
                grade VARCHAR(2),
                raw_review_md TEXT,
                psych_biases TEXT
            );
            """,
            # 6. 逐笔成交历史表 (原在 TickerHandler 中按需创建，现统一管理)
            """
            CREATE TABLE IF NOT EXISTS ticker_history (
                sequence BIGINT PRIMARY KEY,
                time TIMESTAMP,
                code VARCHAR(32),
                price DOUBLE,
                volume BIGINT,
                ticker_direction VARCHAR(16),
                type VARCHAR(32)
            );
            """,
            # 7. 成交流水去重表 (原在 TradeDealHandler 中按需创建，现统一管理)
            """
            CREATE TABLE IF NOT EXISTS deal_history (
                deal_id VARCHAR(64) PRIMARY KEY,
                time TIMESTAMP,
                code VARCHAR(32),
                direction VARCHAR(16),
                qty INTEGER,
                price DOUBLE,
                acc_id VARCHAR(32)
            );
            """,
            # 8. 订单状态变更历史表 (审计订单生命周期)
            """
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
            """,
            # 9. 摆盘快照表 (周期性采样，供回测复盘使用)
            """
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
            """,
            # 10. 信号触发历史表 (用于回测信号准确率)
            """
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
            """,
            # 11. 策略推荐历史表 (用于回测策略绩效)
            """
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
            """,
            # 12. 历史K线数据表 (由 Data Manager 从 Futu API 拉取入库)
            """
            CREATE TABLE IF NOT EXISTS kline_history (
                time_key TIMESTAMP,
                code VARCHAR(32),
                ktype VARCHAR(8),
                open DOUBLE,
                high DOUBLE,
                low DOUBLE,
                close DOUBLE,
                volume BIGINT,
                turnover DOUBLE,
                PRIMARY KEY (time_key, code, ktype)
            );
            """,
        ]

        # 利用物理连接依次执行
        try:
            for sql in bootstrap_queries:
                self._conn.execute(sql)

            # ── 兼容已有数据库的列迁移 (ALTER TABLE ADD COLUMN IF NOT EXISTS) ──
            # 对已存在的 micro_metrics_history 补充新增列
            alter_statements = [
                "ALTER TABLE micro_metrics_history ADD COLUMN IF NOT EXISTS obi_l5 DOUBLE;",
                "ALTER TABLE micro_metrics_history ADD COLUMN IF NOT EXISTS obi_l20 DOUBLE;",
                "ALTER TABLE micro_metrics_history ADD COLUMN IF NOT EXISTS obi_l40 DOUBLE;",
                "ALTER TABLE micro_metrics_history ADD COLUMN IF NOT EXISTS source VARCHAR(8) DEFAULT 'live';",
            ]
            for stmt in alter_statements:
                try:
                    self._conn.execute(stmt)
                except Exception:
                    pass  # 列已存在或旧版 DuckDB 不支持，静默跳过

            # ── 创建高频查询列的二级索引 ──
            index_statements = [
                "CREATE INDEX IF NOT EXISTS idx_market_quotes_code ON market_quotes_history(code);",
                "CREATE INDEX IF NOT EXISTS idx_market_quotes_ts ON market_quotes_history(timestamp);",
                "CREATE INDEX IF NOT EXISTS idx_micro_metrics_ts ON micro_metrics_history(timestamp);",
                "CREATE INDEX IF NOT EXISTS idx_micro_metrics_source ON micro_metrics_history(source);",
                "CREATE INDEX IF NOT EXISTS idx_gex_profiles_ts ON gex_profiles(timestamp);",
                "CREATE INDEX IF NOT EXISTS idx_ticker_history_ts ON ticker_history(time);",
                "CREATE INDEX IF NOT EXISTS idx_ticker_history_code ON ticker_history(code);",
                "CREATE INDEX IF NOT EXISTS idx_deal_history_time ON deal_history(time);",
                "CREATE INDEX IF NOT EXISTS idx_order_history_time ON order_history(time);",
                "CREATE INDEX IF NOT EXISTS idx_signal_history_ts ON signal_history(timestamp);",
                "CREATE INDEX IF NOT EXISTS idx_strategy_history_ts ON strategy_history(timestamp);",
                "CREATE INDEX IF NOT EXISTS idx_kline_history_ts ON kline_history(time_key);",
                "CREATE INDEX IF NOT EXISTS idx_kline_history_code ON kline_history(code);",
            ]
            for stmt in index_statements:
                try:
                    self._conn.execute(stmt)
                except Exception:
                    pass

            logger.info("[DB_CONN] [INFO] 🟢 DuckDB 数据库自举完成，12 张核心表检查/创建成功。")
        except Exception as e:
            logger.error(
                f"[DB_CONN] [ERROR] backend/db/connection.py -> _bootstrap_tables()\n"
                f"Why: SQL execution failed during Bootstrap. Reason: {e}\n"
                f"Actionable Advice: Please verify if the SQL syntax or DuckDB version is correct and if existing tables have conflicting schemas."
            )
            raise e

    def run_data_retention_cleanup(self) -> int:
        """
        执行数据保留策略清理：根据配置的保留天数，清理超期数据。

        保留策略:
          - ticker_history: 默认 90 天（高频逐笔数据量巨大）
          - market_quotes_history: 默认 365 天
          - micro_metrics_history: 默认 365 天
          - gex_profiles: 默认 365 天
          - orderbook_snapshots: 默认 90 天
          - signal_history / strategy_history: 默认 365 天

        返回: 删除的总行数
        """
        from backend.config import settings
        retention_days = {
            "ticker_history": getattr(settings, 'DATA_RETENTION_TICKER_DAYS', 90),
            "market_quotes_history": getattr(settings, 'DATA_RETENTION_QUOTES_DAYS', 365),
            "micro_metrics_history": getattr(settings, 'DATA_RETENTION_METRICS_DAYS', 365),
            "gex_profiles": getattr(settings, 'DATA_RETENTION_GEX_DAYS', 365),
            "orderbook_snapshots": getattr(settings, 'DATA_RETENTION_ORDERBOOK_DAYS', 90),
            "signal_history": getattr(settings, 'DATA_RETENTION_SIGNALS_DAYS', 365),
            "strategy_history": getattr(settings, 'DATA_RETENTION_STRATEGY_DAYS', 365),
        }

        total_deleted = 0
        timestamp_col = {
            "ticker_history": "time",
            "market_quotes_history": "timestamp",
            "micro_metrics_history": "timestamp",
            "gex_profiles": "timestamp",
            "orderbook_snapshots": "timestamp",
            "signal_history": "timestamp",
            "strategy_history": "timestamp",
        }

        with self._lock:
            for table, days in retention_days.items():
                ts_col = timestamp_col.get(table, "timestamp")
                try:
                    result = self._conn.execute(
                        f"DELETE FROM {table} WHERE {ts_col} < NOW() - INTERVAL '{days} days'"
                    )
                    deleted = result.fetchall()[0][0] if hasattr(result, 'fetchall') else 0
                    total_deleted += deleted
                    if deleted > 0:
                        logger.info(f"[DB_CLEANUP] 已从 {table} 清理 {deleted} 条超过 {days} 天的旧数据。")
                except Exception as e:
                    logger.debug(f"[DB_CLEANUP] 清理 {table} 时跳过: {e}")

        return total_deleted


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
            "Raising RuntimeError to prevent forced lock acquisition which could cause data corruption."
        )
        raise RuntimeError(
            "DuckDB write lock acquisition timed out after 5.0 seconds. "
            "Possible deadlock or excessively long transaction. Refusing to force-acquire."
        )
        
    try:
        yield db_provider.get_connection()
    finally:
        try:
            lock.release()
        except RuntimeError:
            pass
