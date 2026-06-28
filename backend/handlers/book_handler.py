# -*- coding: utf-8 -*-
"""
[2026-06-26 18:00:00.000] [INFO] [BOOK] 建立 QQQ 十档/四十档买卖盘不平衡度(OBI)回调处理器
"""

import logging
import json
import pandas as pd
from datetime import datetime
from typing import Tuple, Dict, Any
from futu import OrderBookHandlerBase, RET_OK, RET_ERROR
from backend.db.connection import db_provider
from backend.math_engines.micro_calculators import OBICalculator

# 配置局部日志
logger = logging.getLogger("BOOK")

class BookHandler(OrderBookHandlerBase):
    """
    实时买卖盘(Order Book)推送回调处理类
    继承自富途 OpenAPI 的 OrderBookHandlerBase
    """
    def __init__(self, db_conn=None, ws_broadcaster=None) -> None:
        """
        初始化 Book 处理器
        输入:
            db_conn: DuckDB 连接单例 (若为 None 则使用全局单例 db_provider)
            ws_broadcaster: WebSocket 广播服务句柄
        """
        super().__init__()
        self.db = db_conn if db_conn is not None else db_provider
        self.ws = ws_broadcaster
        self.logger = logger
        from backend.math_engines.micro_calculators import OFICalculator
        self.ofi_calc = OFICalculator()

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, Any]:
        """
        重写摆盘推送回调
        注意：富途 Order Book 推送返回的 data 为 Python 字典结构，而非 DataFrame
        输入:
            rsp_pb: 原始 protobuf 报文
        输出:
            (RET_OK/RET_ERROR, processed_metrics)
        """
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code != RET_OK:
            self.logger.error(
                f"[BOOK] OrderBook callback failed.\n"
                f"Where: backend/handlers/book_handler.py -> BookHandler.on_recv_rsp()\n"
                f"Why: OpenD returned error code {ret_code}. Data: {data}\n"
                f"Actionable Advice: Please verify if the market is open and level 2/3 subscriptions are valid."
            )
            return RET_ERROR, data
        
        try:
            processed_metrics = self.process_orderbook(data)
            return RET_OK, processed_metrics
        except Exception as e:
            self.logger.error(
                f"[BOOK] Exception in processing order book.\n"
                f"Where: backend/handlers/book_handler.py -> BookHandler.on_recv_rsp()\n"
                f"Why: {str(e)}\n"
                f"Actionable Advice: Verify if incoming order book lists are structured as expected and check for DuckDB lock status."
            )
            return RET_ERROR, str(e)

    def process_orderbook(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        核心盘口清洗、自检与 OBI 计算逻辑
        输入:
            data: 包含 'Ask', 'Bid', 'code' 等盘口字段的字典
        输出:
            metrics: 计算得出的 OBI 不平衡度指标，空字典代表本帧被丢弃
        """
        if not data:
            return {}

        code = data.get("code", "US.QQQ")
        ask_list = data.get("Ask", [])
        bid_list = data.get("Bid", [])

        # 1. 报价真空判定：若 Ask 或者是 Bid 列表为空，直接舍弃
        if not ask_list or not bid_list:
            self.logger.warning(f"[BOOK] OrderBook empty list for {code}. Ask count: {len(ask_list)}, Bid count: {len(bid_list)}. Dropping this frame.")
            return {}

        # 2. 提取首档价格与挂单量
        try:
            ask_1_price, ask_1_vol, *discard = ask_list[0]
            bid_1_price, bid_1_vol, *discard = bid_list[0]
        except Exception as e:
            self.logger.warning(f"[BOOK] Error unpacking Level 1 quote for {code}: {e}. Dropping this frame.")
            return {}

        # 3. 盘口交叉与锁单物理自检算法 (Crossed-Locks Check)
        if ask_1_price <= bid_1_price:
            self.logger.warning(
                f"[BOOK] [CROSSED_BOOK] Outlier detected for {code}: Ask1({ask_1_price}) <= Bid1({bid_1_price}). "
                f"This is a crossed/locked market state. Dropping this frame to prevent negative spread."
            )
            return {}

        # 4. 计算多档 OBI (Order Book Imbalance) 深度不平衡度指标 (支持 1档, 5档, 20档, 40档)
        try:
            obi_l1 = OBICalculator.calculate_l1(bid_1_vol, ask_1_vol)
            obi_5 = OBICalculator.calculate_depth(bid_list, ask_list, levels=5)
            obi_20 = OBICalculator.calculate_depth(bid_list, ask_list, levels=20)
            obi_40 = OBICalculator.calculate_depth(bid_list, ask_list, levels=40)
        except Exception as e:
            self.logger.error(
                f"[BOOK] OBI calculation logic crashed.\n"
                f"Where: backend/handlers/book_handler.py -> BookHandler.process_orderbook()\n"
                f"Why: {str(e)}\n"
                f"Actionable Advice: Please verify if list elements are tuples/lists containing numeric types."
            )
            return {}

        # 5. 时间戳转换与对齐
        svr_recv_time = data.get("svr_recv_time_bid") or data.get("svr_recv_time_ask")
        if svr_recv_time and not pd.isna(svr_recv_time):
            try:
                timestamp = pd.to_datetime(svr_recv_time)
            except Exception:
                timestamp = pd.to_datetime(datetime.now())
        else:
            timestamp = pd.to_datetime(datetime.now())

        # 计算增量 OFI (Order Flow Imbalance) 指标
        ofi_val = self.ofi_calc.update(bid_1_price, bid_1_vol, ask_1_price, ask_1_vol)

        metrics = {
            "timestamp": timestamp,
            "ticker": code,
            "obi_l1": float(obi_l1),
            "obi_5": float(obi_5),
            "obi_20": float(obi_20),
            "obi_40": float(obi_40),
            "ofi": float(ofi_val)
        }

        # 6. 极速线程安全写入 DuckDB (写入 OBI 和 OFI，防冲突采用 UPSERT 设计)
        try:
            with self.db.get_lock():
                conn = self.db.get_connection()
                # 写入 micro_metrics_history，若 timestamp 冲突则执行更新
                # 强制时间戳对齐整秒，与 TickerHandler VPIN 写入合并于同一行
                ts_aligned = timestamp.replace(microsecond=0) if hasattr(timestamp, 'replace') else timestamp
                conn.execute("""
                    INSERT INTO micro_metrics_history (timestamp, ticker, obi, obi_l5, obi_l20, obi_l40, ofi, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'live')
                    ON CONFLICT (timestamp, ticker) DO UPDATE SET
                        obi = excluded.obi,
                        obi_l5 = excluded.obi_l5,
                        obi_l20 = excluded.obi_l20,
                        obi_l40 = excluded.obi_l40,
                        ofi = excluded.ofi
                """, (ts_aligned, code, obi_l1, obi_5, obi_20, obi_40, ofi_val))
                self.logger.info(f"[BOOK] Saved OBI_L1 ({obi_l1:.4f}), OBI_L5 ({obi_5:.4f}), OBI_L20 ({obi_20:.4f}), OBI_L40 ({obi_40:.4f}) & OFI ({ofi_val:.4f}) to micro_metrics_history at {timestamp}.")

                # 6.1 摆盘快照持久化（供回测复盘使用，仅取 top 5 档以节省空间）
                try:
                    bid_slice = bid_list[:5]
                    ask_slice = ask_list[:5]
                    b_prices = [float(b[0]) for b in bid_slice] + [0.0] * (5 - len(bid_slice))
                    b_vols   = [int(b[1]) for b in bid_slice] + [0] * (5 - len(bid_slice))
                    a_prices = [float(a[0]) for a in ask_slice] + [0.0] * (5 - len(ask_slice))
                    a_vols   = [int(a[1]) for a in ask_slice] + [0] * (5 - len(ask_slice))
                    conn.execute("""
                        INSERT INTO orderbook_snapshots (
                            timestamp, code,
                            bid_price_1, bid_vol_1, bid_price_2, bid_vol_2,
                            bid_price_3, bid_vol_3, bid_price_4, bid_vol_4,
                            bid_price_5, bid_vol_5,
                            ask_price_1, ask_vol_1, ask_price_2, ask_vol_2,
                            ask_price_3, ask_vol_3, ask_price_4, ask_vol_4,
                            ask_price_5, ask_vol_5
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        ON CONFLICT (timestamp, code) DO UPDATE SET
                            bid_price_1=excluded.bid_price_1, bid_vol_1=excluded.bid_vol_1,
                            bid_price_2=excluded.bid_price_2, bid_vol_2=excluded.bid_vol_2,
                            bid_price_3=excluded.bid_price_3, bid_vol_3=excluded.bid_vol_3,
                            bid_price_4=excluded.bid_price_4, bid_vol_4=excluded.bid_vol_4,
                            bid_price_5=excluded.bid_price_5, bid_vol_5=excluded.bid_vol_5,
                            ask_price_1=excluded.ask_price_1, ask_vol_1=excluded.ask_vol_1,
                            ask_price_2=excluded.ask_price_2, ask_vol_2=excluded.ask_vol_2,
                            ask_price_3=excluded.ask_price_3, ask_vol_3=excluded.ask_vol_3,
                            ask_price_4=excluded.ask_price_4, ask_vol_4=excluded.ask_vol_4,
                            ask_price_5=excluded.ask_price_5, ask_vol_5=excluded.ask_vol_5
                    """, (ts_aligned, code,
                          b_prices[0], b_vols[0], b_prices[1], b_vols[1],
                          b_prices[2], b_vols[2], b_prices[3], b_vols[3],
                          b_prices[4], b_vols[4],
                          a_prices[0], a_vols[0], a_prices[1], a_vols[1],
                          a_prices[2], a_vols[2], a_prices[3], a_vols[3],
                          a_prices[4], a_vols[4]))
                except Exception:
                    pass  # 快照写入失败不影响核心指标记录
        except Exception as db_err:
            self.logger.error(
                f"[BOOK] DuckDB insert failed.\n"
                f"Where: backend/handlers/book_handler.py -> BookHandler.process_orderbook()\n"
                f"Why: {str(db_err)}\n"
                f"Actionable Advice: Check if timestamp has correct format and look for writing lock conflicts."
            )
            raise db_err

        # 7. 安全更新共享内存状态（按标的分桶），交付主事件循环统筹广播
        from backend.futu_manager import futu_manager
        state = futu_manager.get_ticker_state(code)
        state["obi"] = float(obi_l1)
        state["ofi"] = float(ofi_val)
        state["timestamp"] = timestamp

        # 8. 广播原始盘口数据到前端（订单流分析核心数据）
        if self.ws:
            self.ws.broadcast({
                "type": "ORDERBOOK_BROADCAST",
                "timestamp": datetime.now().isoformat(),
                "payload": {
                    "code": code,
                    "bids": [{"price": float(b[0]), "volume": int(b[1]), "orderCount": int(b[2]) if len(b) > 2 else 0}
                             for b in bid_list[:20]],
                    "asks": [{"price": float(a[0]), "volume": int(a[1]), "orderCount": int(a[2]) if len(a) > 2 else 0}
                             for a in ask_list[:20]],
                    "obi": obi_l1,
                    "ofi": ofi_val
                }
            })

        return metrics
