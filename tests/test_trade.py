# -*- coding: utf-8 -*-
"""
Path: tests/test_trade.py
Description: Unit test suite for TradeDealHandler and TradeOrderHandler callback pipelines.
"""

import unittest
import pandas as pd
import logging
from datetime import datetime
from unittest.mock import MagicMock

# 引入待测试的处理器
from backend.handlers.trade_handler import TradeDealHandler, TradeOrderHandler
from backend.db.connection import db_provider
from futu import RET_OK

# --- 统一日志标准 ---
class CorporateFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created)
        return dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def format(self, record):
        record.asctime = self.formatTime(record)
        return f"[{record.asctime}] [{record.levelname}] [{record.name}] {record.getMessage()}"

logger = logging.getLogger("TEST_TRADE")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(CorporateFormatter())
    logger.addHandler(handler)
    logger.propagate = False


class TestTradeHandlers(unittest.TestCase):
    """
    成交与订单推送处理器单元测试类
    """

    def setUp(self):
        """
        初始化物理 DuckDB 临时连接与模拟组件
        """
        # 使用真实的单例 db_provider 并确保表格自举已经完成
        self.db = db_provider
        self.db.initialize("backend/db/storage_test.db") # 独立于生产的测试库

        # 清空测试库中的持仓和成流水表
        with self.db.get_lock():
            conn = self.db.get_connection()
            conn.execute("DROP TABLE IF EXISTS deal_history;")
            conn.execute("DROP TABLE IF EXISTS position_inventory;")
            conn.execute("DROP TABLE IF EXISTS market_quotes_history;")
        
        # 重新初始化/触发 Bootstrap 检查
        self.db._bootstrap_tables()

        # 模拟 WebSocket Broadcaster 与 Scheduler
        self.mock_ws = MagicMock()
        self.mock_ws.broadcast = MagicMock()
        
        self.mock_sched = MagicMock()
        self.mock_sched.accelerate_polling = MagicMock()

        # 实例化处理器
        self.deal_handler = TradeDealHandler(
            db_conn=self.db,
            ws_broadcaster=self.mock_ws,
            scheduler_handler=self.mock_sched
        )
        self.order_handler = TradeOrderHandler(ws_broadcaster=self.mock_ws)

    def tearDown(self):
        """
        清理临时测试库物理文件或表格
        """
        with self.db.get_lock():
            conn = self.db.get_connection()
            conn.execute("DROP TABLE IF EXISTS deal_history;")
            conn.execute("DROP TABLE IF EXISTS position_inventory;")
            conn.execute("DROP TABLE IF EXISTS market_quotes_history;")

    def test_trade_deal_idempotency(self):
        """
        验证成交推送幂等去重过滤算法：传入两笔完全相同 deal_id 的成交推送，校验第二笔被拦截
        """
        # 人为构造两笔相同成交
        df_deal = pd.DataFrame([{
            "deal_id": "DEAL100203",
            "code": "US.QQQ",
            "qty": 100,
            "price": 450.0,
            "trd_side": "BUY",
            "acc_id": "test_acc_id",
            "create_time": "2026-06-26 16:00:00"
        }])

        # 1. 第一次处理：应该成功写入并触发 Greeks 重算和广播
        self.deal_handler.process_deal(df_deal)
        
        # 检查数据库
        with self.db.get_lock():
            conn = self.db.get_connection()
            count_deals = conn.execute("SELECT COUNT(1) FROM deal_history WHERE deal_id = 'DEAL100203'").fetchone()[0]
            count_pos = conn.execute("SELECT qty, cost_price FROM position_inventory WHERE acc_id = 'test_acc_id' AND code = 'US.QQQ'").fetchone()
            
        self.assertEqual(count_deals, 1)
        self.assertIsNotNone(count_pos)
        self.assertEqual(count_pos[0], 100)
        self.assertAlmostEqual(count_pos[1], 450.0)

        # 重置 Mock 调用状态
        self.mock_ws.broadcast.reset_mock()
        self.mock_sched.accelerate_polling.reset_mock()

        # 2. 第二次处理相同成交：应该触发幂等拦截，静默退出
        self.deal_handler.process_deal(df_deal)

        # 广播不应再次被触发，调度器提频也不应触发
        self.mock_ws.broadcast.assert_not_called()
        self.mock_sched.accelerate_polling.assert_not_called()
        
        # 数据库依然只有 1 笔记录
        with self.db.get_lock():
            conn = self.db.get_connection()
            count_deals2 = conn.execute("SELECT COUNT(1) FROM deal_history WHERE deal_id = 'DEAL100203'").fetchone()[0]
        self.assertEqual(count_deals2, 1)
        
        logger.info("[TEST_TRADE] Trade deal idempotency check verified successfully.")

    def test_trade_ledger_bookkeeping_rules(self):
        """
        验证持仓物理增量 UPSERT 账本规则（买开、卖开、平仓、反向等）以及归零 physical DELETE
        """
        # 场景 A: 多头加仓 (Qty_old=0 -> BUY 2 @ 450 -> BUY 1 @ 460 -> Qty=3, Cost=453.33)
        df_deal1 = pd.DataFrame([{
            "deal_id": "DEAL_A1", "code": "US.QQQ", "qty": 2, "price": 450.0, "trd_side": "BUY",
            "acc_id": "test_acc_ledger", "create_time": "2026-06-26 16:00:01"
        }])
        self.deal_handler.process_deal(df_deal1)

        # 检查多头初开
        with self.db.get_lock():
            conn = self.db.get_connection()
            pos = conn.execute("SELECT qty, cost_price FROM position_inventory WHERE acc_id = 'test_acc_ledger' AND code = 'US.QQQ'").fetchone()
        self.assertEqual(pos[0], 2)
        self.assertAlmostEqual(pos[1], 450.0)

        # 加多头仓
        df_deal2 = pd.DataFrame([{
            "deal_id": "DEAL_A2", "code": "US.QQQ", "qty": 1, "price": 463.0, "trd_side": "BUY",
            "acc_id": "test_acc_ledger", "create_time": "2026-06-26 16:00:02"
        }])
        self.deal_handler.process_deal(df_deal2)

        # 检查加仓后：Qty=3, Cost=(2*450 + 1*463)/3 = 454.333333
        with self.db.get_lock():
            conn = self.db.get_connection()
            pos = conn.execute("SELECT qty, cost_price FROM position_inventory WHERE acc_id = 'test_acc_ledger' AND code = 'US.QQQ'").fetchone()
        self.assertEqual(pos[0], 3)
        self.assertAlmostEqual(pos[1], 454.333333, places=5)

        # 场景 B: 多头平仓但不归零 (SELL 1 @ 470 -> Qty=2, Cost保持 454.333333 不漂移)
        df_deal3 = pd.DataFrame([{
            "deal_id": "DEAL_B1", "code": "US.QQQ", "qty": 1, "price": 470.0, "trd_side": "SELL",
            "acc_id": "test_acc_ledger", "create_time": "2026-06-26 16:00:03"
        }])
        self.deal_handler.process_deal(df_deal3)

        with self.db.get_lock():
            conn = self.db.get_connection()
            pos = conn.execute("SELECT qty, cost_price FROM position_inventory WHERE acc_id = 'test_acc_ledger' AND code = 'US.QQQ'").fetchone()
        self.assertEqual(pos[0], 2)
        self.assertAlmostEqual(pos[1], 454.333333, places=5)

        # 场景 C: 平仓归零触发物理删除 (SELL 2 @ 470 -> Qty=0, 应当在底表中物理 DELETE 清除行)
        df_deal4 = pd.DataFrame([{
            "deal_id": "DEAL_C1", "code": "US.QQQ", "qty": 2, "price": 470.0, "trd_side": "SELL",
            "acc_id": "test_acc_ledger", "create_time": "2026-06-26 16:00:04"
        }])
        self.deal_handler.process_deal(df_deal4)

        with self.db.get_lock():
            conn = self.db.get_connection()
            pos = conn.execute("SELECT COUNT(1) FROM position_inventory WHERE acc_id = 'test_acc_ledger' AND code = 'US.QQQ'").fetchone()[0]
        self.assertEqual(pos, 0) # 0 行，已被物理 DELETE

        # 场景 D: 空头开仓与加空 (SELL 2 @ 450 -> Qty=-2, Cost=450 -> SELL 3 @ 460 -> Qty=-5, Cost=456)
        df_deal5 = pd.DataFrame([{
            "deal_id": "DEAL_D1", "code": "US.QQQ", "qty": 2, "price": 450.0, "trd_side": "SELL",
            "acc_id": "test_acc_ledger", "create_time": "2026-06-26 16:00:05"
        }])
        self.deal_handler.process_deal(df_deal5)

        # 检查空头初开
        with self.db.get_lock():
            conn = self.db.get_connection()
            pos = conn.execute("SELECT qty, cost_price FROM position_inventory WHERE acc_id = 'test_acc_ledger' AND code = 'US.QQQ'").fetchone()
        self.assertEqual(pos[0], -2)
        self.assertAlmostEqual(pos[1], 450.0)

        # 加空头仓
        df_deal6 = pd.DataFrame([{
            "deal_id": "DEAL_D2", "code": "US.QQQ", "qty": 3, "price": 460.0, "trd_side": "SELL",
            "acc_id": "test_acc_ledger", "create_time": "2026-06-26 16:00:06"
        }])
        self.deal_handler.process_deal(df_deal6)

        # 检查加空后：Qty=-5, Cost=(2*450 + 3*460)/5 = 456.0
        with self.db.get_lock():
            conn = self.db.get_connection()
            pos = conn.execute("SELECT qty, cost_price FROM position_inventory WHERE acc_id = 'test_acc_ledger' AND code = 'US.QQQ'").fetchone()
        self.assertEqual(pos[0], -5)
        self.assertAlmostEqual(pos[1], 456.0)

        # 场景 E: 组合翻转 (空头持仓 Qty=-5, Cost=456 -> BUY 7 @ 458 -> 最终 Qty=2, Cost=458)
        df_deal7 = pd.DataFrame([{
            "deal_id": "DEAL_E1", "code": "US.QQQ", "qty": 7, "price": 458.0, "trd_side": "BUY",
            "acc_id": "test_acc_ledger", "create_time": "2026-06-26 16:00:07"
        }])
        self.deal_handler.process_deal(df_deal7)

        with self.db.get_lock():
            conn = self.db.get_connection()
            pos = conn.execute("SELECT qty, cost_price FROM position_inventory WHERE acc_id = 'test_acc_ledger' AND code = 'US.QQQ'").fetchone()
        self.assertEqual(pos[0], 2)
        self.assertAlmostEqual(pos[1], 458.0)

        logger.info("[TEST_TRADE] All complex bookkeeping ledger calculation rules verified successfully.")

    def test_portfolio_greeks_recalculations(self):
        """
        验证 Portfolio Greeks 的重算逻辑和 WebSocket 广播联动
        """
        # 人为往行情时序底表里写入 QQQ 正股价格
        with self.db.get_lock():
            conn = self.db.get_connection()
            conn.execute("""
                INSERT INTO market_quotes_history (timestamp, code, last_price, volume, iv, delta, gamma)
                VALUES (?, 'US.QQQ', 450.0, 1000, 0.0, 1.0, 0.0)
            """, (datetime.now(),))

        # 成交 1 张期权合约: QQQ平值看涨 (US.QQQ260626C450000)，乘数为 100
        # 人为往行情时序底表里写入该期权最新的 Delta 与 Gamma 行情
        with self.db.get_lock():
            conn = self.db.get_connection()
            conn.execute("""
                INSERT INTO market_quotes_history (timestamp, code, last_price, volume, iv, delta, gamma)
                VALUES (?, 'US.QQQ260626C450000', 4.5, 10, 0.15, 0.52, 0.02)
            """, (datetime.now(),))

        # 执行成交推送
        df_deal = pd.DataFrame([{
            "deal_id": "DEAL_OPTION_1",
            "code": "US.QQQ260626C450000",
            "qty": 2, # 买入 2 张 Call
            "price": 4.5,
            "trd_side": "BUY",
            "acc_id": "test_acc_greeks",
            "create_time": "2026-06-26 16:10:00"
        }])

        self.mock_ws.broadcast.reset_mock()
        self.deal_handler.process_deal(df_deal)

        # 检查是否调用了 WebSocket 广播：且发送的数据里，含有 Greeks 重算结果
        # Portfolio_Delta = 2 * 0.52 * 100 = 104.0
        # Portfolio_Gamma = 2 * 0.02 * 100 = 4.0
        self.mock_ws.broadcast.assert_called_once()
        broadcast_arg = self.mock_ws.broadcast.call_args[0][0]
        
        self.assertEqual(broadcast_arg["type"], "POSITION_SYNC")
        self.assertEqual(broadcast_arg["acc_id"], "test_acc_greeks")
        self.assertAlmostEqual(broadcast_arg["portfolio_delta"], 104.0)
        self.assertAlmostEqual(broadcast_arg["portfolio_gamma"], 4.0)
        self.assertEqual(len(broadcast_arg["positions"]), 1)
        self.assertEqual(broadcast_arg["positions"][0]["code"], "US.QQQ260626C450000")
        self.assertEqual(broadcast_arg["positions"][0]["qty"], 2)
        
        logger.info("[TEST_TRADE] Option Portfolio Greeks recalculation & WebSocket broadcast verified successfully.")

    def test_trade_order_broadcasting(self):
        """
        验证 TradeOrderHandler 底层 DataFrame 推送自动转换为标准 JSON 字符串并进行广播
        """
        df_order = pd.DataFrame([{
            "order_id": "ORD_100201",
            "code": "US.QQQ",
            "qty": 500,
            "price": 452.10,
            "order_type": "NORMAL",
            "trd_side": "BUY",
            "status": "FILLED",
            "updated_time": pd.Timestamp("2026-06-26 16:15:32") # DateTime 类型对象，防 JSON 序列化崩溃
        }])

        self.mock_ws.broadcast.reset_mock()
        ret, data = self.order_handler.on_recv_rsp(df_order)

        self.assertEqual(ret, RET_OK)
        self.mock_ws.broadcast.assert_called_once()
        broadcast_arg = self.mock_ws.broadcast.call_args[0][0]

        # 应该正常包含订单信息且 updated_time 已经被成功转为 String (防止 dumps 崩溃)
        self.assertEqual(broadcast_arg["type"], "ORDER_STATUS_UPDATE")
        self.assertEqual(len(broadcast_arg["data"]), 1)
        self.assertEqual(broadcast_arg["data"][0]["order_id"], "ORD_100201")
        self.assertEqual(broadcast_arg["data"][0]["status"], "FILLED")
        self.assertEqual(broadcast_arg["data"][0]["updated_time"], "2026-06-26 16:15:32")

        logger.info("[TEST_TRADE] Order status broadcasting & datetime conversion checked successfully.")


if __name__ == "__main__":
    unittest.main()
