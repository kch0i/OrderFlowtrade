# -*- coding: utf-8 -*-
"""
[2026-06-26 18:00:00.000] [INFO] [TRADE] 建立实盘/模拟盘成交(Trade Deal)与订单(Trade Order)强幂等回调处理器
"""

import logging
import json
import re
import pandas as pd
from datetime import datetime
from typing import Tuple, Dict, Any, List, Optional
from futu import TradeDealHandlerBase, TradeOrderHandlerBase, RET_OK, RET_ERROR
from backend.db.connection import db_provider
from backend.config import settings
from backend.math_engines.bs_greeks import calculate_greeks
from backend.math_engines.gex_model import GexModel

# 配置局部日志
logger_deal = logging.getLogger("TRADE_DEAL")
logger_order = logging.getLogger("TRADE_ORDER")

class TradeDealHandler(TradeDealHandlerBase):
    """
    实盘/模拟盘成交推送(Trade Deal)回调处理类
    继承自富途 OpenAPI 的 TradeDealHandlerBase
    """
    def __init__(self, db_conn=None, ws_broadcaster=None, scheduler_handler=None) -> None:
        """
        初始化 TradeDeal 处理器
        输入:
            db_conn: DuckDB 的线程安全连接句柄/包装器 (若为 None 则使用全局单例 db_provider)
            ws_broadcaster: WebSocket 广播服务句柄，用于向前端实时推送
            scheduler_handler: 动态感知调度器，用于盘中高频轮询频率控制
        """
        super().__init__()
        self.db = db_conn if db_conn is not None else db_provider
        self.ws = ws_broadcaster
        self.scheduler = scheduler_handler
        self.logger = logger_deal
        
        # 自举：创建/检验成流流水去重表 (deal_history)
        self._ensure_deal_history_table()

    def _ensure_deal_history_table(self) -> None:
        """确保在 DuckDB 中建立 cleaned deal_history 物理表格，用于强幂等防重"""
        try:
            with self.db.get_lock():
                conn = self.db.get_connection()
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS deal_history (
                        deal_id VARCHAR(64) PRIMARY KEY,
                        time TIMESTAMP,
                        code VARCHAR(32),
                        direction VARCHAR(16),
                        qty INTEGER,
                        price DOUBLE,
                        acc_id VARCHAR(32)
                    );
                """)
                self.logger.info("[TRADE_DEAL] 🟢 DuckDB deal_history table verified/created.")
        except Exception as e:
            self.logger.error(
                f"[TRADE_DEAL] Failed to bootstrap deal_history table.\n"
                f"Where: backend/handlers/trade_handler.py -> TradeDealHandler._ensure_deal_history_table()\n"
                f"Why: {str(e)}\n"
                f"Actionable Advice: Check DuckDB connection permissions or file lock state."
            )

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, Any]:
        """
        成交推送回调接口
        输入:
            rsp_pb: 原始 protobuf 报文，或者是单元测试中直接传入的 pd.DataFrame
        输出:
            (RET_OK/RET_ERROR, processed_df_or_err_msg)
        """
        if isinstance(rsp_pb, pd.DataFrame):
            ret_code = RET_OK
            data = rsp_pb
        else:
            ret_code, data = super().on_recv_rsp(rsp_pb)

        if ret_code != RET_OK:
            self.logger.error(
                f"[TRADE_DEAL] Callback failed.\n"
                f"Where: backend/handlers/trade_handler.py -> TradeDealHandler.on_recv_rsp()\n"
                f"Why: OpenD returned error code {ret_code}. Data: {data}\n"
                f"Actionable Advice: Please verify if the trade connection or OpenD session is active."
            )
            return RET_ERROR, data
            
        try:
            processed_data = self.process_deal(data)
            return RET_OK, processed_data
        except Exception as e:
            self.logger.error(
                f"[TRADE_DEAL] Exception in process_deal.\n"
                f"Where: backend/handlers/trade_handler.py -> TradeDealHandler.on_recv_rsp()\n"
                f"Why: {str(e)}\n"
                f"Actionable Advice: Check if trade data format or DuckDB table structure is valid."
            )
            return RET_ERROR, str(e)

    def process_deal(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        处理成交单：幂等过滤、持仓 UPSERT 重构、整体 Greeks 重算触发
        输入:
            df: 富途推送的原始成交 DataFrame
        输出:
            df: 处理后的成交 DataFrame
        """
        if df is None or df.empty:
            return pd.DataFrame()

        # 遍历每笔成交数据进行强幂等和账本簿记更新
        for _, row in df.iterrows():
            deal_id = str(row.get("deal_id", ""))
            if not deal_id or pd.isna(deal_id):
                continue
                
            code = str(row.get("code", ""))
            qty = int(row.get("qty", 0))
            price = float(row.get("price", 0.0))
            trd_side = str(row.get("trd_side", "BUY")).upper()
            
            # 获取账户ID，如缺省则采用 settings 配置中的账户
            acc_id = str(row.get("acc_id", "")) if "acc_id" in row and not pd.isna(row.get("acc_id")) else settings.FUTU_ACC_ID
            if not acc_id:
                acc_id = "default_acc"

            # 1. 强幂等去重过滤：校验该成交单是否已经在今日成交流水表中存在
            try:
                with self.db.get_lock():
                    conn = self.db.get_connection()
                    count_res = conn.execute("SELECT COUNT(1) FROM deal_history WHERE deal_id = ?", (deal_id,)).fetchone()
                    exists = count_res[0] >= 1 if count_res else False
            except Exception as e:
                self.logger.error(
                    f"[TRADE_DEAL] Idempotency check database query failed.\n"
                    f"Where: backend/handlers/trade_handler.py -> TradeDealHandler.process_deal()\n"
                    f"Why: {str(e)}\n"
                    f"Actionable Advice: Verify if deal_history is accessible and DuckDB is healthy."
                )
                raise e

            if exists:
                self.logger.info(f"[TRADE_DEAL] [IDEMPOTENT] Duplicate deal detected. deal_id: {deal_id}. Skipping processing to maintain ledger consistency.")
                continue

            # 2. 持仓物理增量 UPSERT 算法
            # 2.1 查询当前 (acc_id, code) 对应的持仓 Qty_old 与 Cost_old
            qty_old = 0
            cost_old = 0.0
            try:
                with self.db.get_lock():
                    conn = self.db.get_connection()
                    pos_res = conn.execute(
                        "SELECT qty, cost_price FROM position_inventory WHERE acc_id = ? AND code = ?",
                        (acc_id, code)
                    ).fetchone()
                    if pos_res:
                        qty_old = int(pos_res[0])
                        cost_old = float(pos_res[1])
            except Exception as e:
                self.logger.error(
                    f"[TRADE_DEAL] Querying current position failed.\n"
                    f"Where: backend/handlers/trade_handler.py -> TradeDealHandler.process_deal()\n"
                    f"Why: {str(e)}\n"
                    f"Actionable Advice: Verify if position_inventory table is initialized and accessible."
                )
                raise e

            # 2.2 账本计算
            qty_new = 0
            cost_new = 0.0

            if trd_side == "BUY":
                # 情况 A：交易方向 BUY (多头加仓 或 空头平仓)
                qty_new = qty_old + qty
                if qty_old >= 0:
                    # 加多头仓
                    if qty_new > 0:
                        cost_new = (qty_old * cost_old + qty * price) / float(qty_new)
                    else:
                        cost_new = 0.0
                else:
                    # 空头持仓 (qty_old < 0)
                    if qty_new <= 0:
                        # 平空头仓，成本价不发生变化
                        cost_new = cost_old
                    else:
                        # 平完空头并反向开多
                        cost_new = price
            else:
                # 情况 B：交易方向 SELL (多头平仓 或 空头开仓/加空)
                qty_new = qty_old - qty
                if qty_old > 0:
                    # 多头持仓 (qty_old > 0)
                    if qty_new >= 0:
                        # 平多头仓，成本价不变
                        cost_new = cost_old
                    else:
                        # 平完多头并反向开空
                        cost_new = price
                else:
                    # 空头持仓或无持仓 (qty_old <= 0)
                    abs_qty_old = abs(qty_old)
                    abs_qty_new = abs(qty_new)
                    if abs_qty_new > 0:
                        # 加空头仓
                        cost_new = (abs_qty_old * cost_old + qty * price) / float(abs_qty_new)
                    else:
                        cost_new = 0.0

            # 2.3 物理写盘更新 (对 position_inventory 进行 UPSERT / DELETE)
            try:
                create_time_val = str(row.get("create_time", ""))
                try:
                    deal_time = pd.to_datetime(create_time_val)
                except Exception:
                    deal_time = datetime.now()

                with self.db.get_lock():
                    conn = self.db.get_connection()
                    
                    # 首先将 deal_id 存入成流水去重表，确保强幂等性（INSERT OR IGNORE 双重防重）
                    conn.execute("""
                        INSERT OR IGNORE INTO deal_history (deal_id, time, code, direction, qty, price, acc_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (deal_id, deal_time, code, trd_side, qty, price, acc_id))

                    if qty_new == 0:
                        # 物理清除：若持仓归零，强行物理 DELETE，彻底释放算力
                        conn.execute(
                            "DELETE FROM position_inventory WHERE acc_id = ? AND code = ?",
                            (acc_id, code)
                        )
                        self.logger.info(f"[TRADE_DEAL] Position fully closed for {code}. Physically deleted from inventory.")
                    else:
                        # 存在持仓，安全执行 UPSERT 更新
                        conn.execute("""
                            INSERT INTO position_inventory (acc_id, code, qty, cost_price, updated_time)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT (acc_id, code) DO UPDATE SET 
                                qty = excluded.qty,
                                cost_price = excluded.cost_price,
                                updated_time = excluded.updated_time
                        """, (acc_id, code, qty_new, cost_new, datetime.now()))
                        self.logger.info(
                            f"[TRADE_DEAL] Position updated for {code}. Qty: {qty_old} -> {qty_new}, "
                            f"Cost: {cost_old:.4f} -> {cost_new:.4f}."
                        )
            except Exception as e:
                self.logger.error(
                    f"[TRADE_DEAL] Ledger database update failed.\n"
                    f"Where: backend/handlers/trade_handler.py -> TradeDealHandler.process_deal()\n"
                    f"Why: {str(e)}\n"
                    f"Actionable Advice: Verify database constraints and look for write transaction conflicts."
                )
                raise e

            # 3. 持仓感知状态转变与风险 Greeks 重算
            try:
                self.recalculate_and_broadcast_portfolio(acc_id)
            except Exception as g_err:
                self.logger.error(
                    f"[TRADE_DEAL] Greeks recalculation and broadcast failed.\n"
                    f"Where: backend/handlers/trade_handler.py -> TradeDealHandler.process_deal()\n"
                    f"Why: {str(g_err)}\n"
                    f"Actionable Advice: Check if option codes in inventory have valid Greeks and quotes in DuckDB."
                )

        return df

    def recalculate_and_broadcast_portfolio(self, acc_id: str) -> None:
        """
        读取当前账户的所有持仓，加载 B-S 希腊字母算子重算 Portfolio Greeks
        """
        portfolio_delta = 0.0
        portfolio_gamma = 0.0
        positions_list = []

        try:
            with self.db.get_lock():
                conn = self.db.get_connection()
                positions = conn.execute(
                    "SELECT code, qty, cost_price FROM position_inventory WHERE acc_id = ?",
                    (acc_id,)
                ).fetchall()
        except Exception as e:
            self.logger.error(
                f"[TRADE_DEAL] Failed to read positions for Greeks recalculation.\n"
                f"Where: backend/handlers/trade_handler.py -> TradeDealHandler.recalculate_and_broadcast_portfolio()\n"
                f"Why: {str(e)}\n"
                f"Actionable Advice: Verify connection and structure of position_inventory."
            )
            return

        # 遍历所有持仓，分别计算 Delta 与 Gamma 风险敞口
        for row in positions:
            p_code, p_qty, p_cost = row[0], int(row[1]), float(row[2])
            delta = 0.0
            gamma = 0.0

            if p_code == "US.QQQ":
                # 正股 QQQ：Delta 恒为 1.0 (多头) / -1.0 (空头)，Gamma 恒为 0.0
                delta = 1.0
                gamma = 0.0
                portfolio_delta += float(p_qty) * 1.0
            else:
                # 尝试解析期权代码行权价与类型
                parsed = GexModel.parse_strike_and_type(p_code)
                if parsed:
                    strike, opt_type = parsed
                    
                    # 1. 尝试从报价时序表获取正股 QQQ 最新市场价格 S
                    spot_price = 450.0 # 极佳兜底价
                    try:
                        with self.db.get_lock():
                            conn = self.db.get_connection()
                            spot_res = conn.execute(
                                "SELECT last_price FROM market_quotes_history WHERE code = 'US.QQQ' ORDER BY timestamp DESC LIMIT 1"
                            ).fetchone()
                            if spot_res and spot_res[0] > 0:
                                spot_price = float(spot_res[0])
                    except Exception:
                        pass

                    # 2. 算年化到期时间 T
                    # 匹配日期段 e.g. US.QQQ260626C450000 ➔ 260626
                    match = re.match(r"^US\.QQQ(\d{6})([CP])\d+$", p_code)
                    if match:
                        date_str = match.group(1)
                        try:
                            exp_date = datetime.strptime(date_str, "%y%m%d")
                            # 计算距离到期的时间 (年化)
                            delta_days = (exp_date - datetime.now()).total_seconds() / (365.0 * 24.0 * 3600.0)
                            T = max(delta_days, 0.00001)  # 至少 0.00001 避免 T=0 除零
                        except Exception:
                            T = 1.0 / 365.0 # 默认 1天
                    else:
                        T = 1.0 / 365.0

                    # 3. 获取隐含波动率 IV (优先从最新行情表读)
                    iv = 0.20 # 默认 fallback IV 20%
                    db_delta = None
                    db_gamma = None
                    try:
                        with self.db.get_lock():
                            conn = self.db.get_connection()
                            quote_res = conn.execute(
                                "SELECT iv, delta, gamma FROM market_quotes_history WHERE code = ? ORDER BY timestamp DESC LIMIT 1",
                                (p_code,)
                            ).fetchone()
                            if quote_res:
                                if quote_res[0] > 0.0:
                                    iv = float(quote_res[0])
                                db_delta = quote_res[1]
                                db_gamma = quote_res[2]
                    except Exception:
                        pass

                    # 4. 执行 Greeks 计算 (如果数据库中含有已存值且有效，直接利用；否则使用内置 BS 计算)
                    if db_delta is not None and db_gamma is not None and abs(db_delta) > 0.0:
                        delta = float(db_delta)
                        gamma = float(db_gamma)
                    else:
                        try:
                            g_dict = calculate_greeks(
                                S=spot_price, K=strike, T=T, sigma=iv, r=0.05, q=0.01, option_type=opt_type
                            )
                            delta = float(g_dict.get("delta", 0.0))
                            gamma = float(g_dict.get("gamma", 0.0))
                        except Exception as calc_err:
                            self.logger.warning(f"[TRADE_DEAL] Built-in BS calculate_greeks failed for {p_code}: {calc_err}. Using 0.0.")
                            delta = 0.0
                            gamma = 0.0

                    # 5. 累加敞口：1张期权对应 100 股
                    # Portfolio_Delta = Sum(Qty * Delta * 100)
                    portfolio_delta += float(p_qty) * delta * 100.0
                    portfolio_gamma += float(p_qty) * gamma * 100.0
                else:
                    # 无法解析的非法/其它正股代码：按 Delta = 1.0 处理
                    delta = 1.0
                    gamma = 0.0
                    portfolio_delta += float(p_qty) * 1.0

            positions_list.append({
                "code": p_code,
                "qty": p_qty,
                "cost_price": p_cost,
                "delta": float(delta),
                "gamma": float(gamma)
            })

        # 4. 动态调度器提频控制：检测到持仓资产发生实质变动，提速至盯市高频状态
        if self.scheduler is not None:
            try:
                if hasattr(self.scheduler, "accelerate_polling"):
                    self.scheduler.accelerate_polling()
                    self.logger.info("[TRADE_DEAL] ⚡ Polling frequency accelerated successfully via dynamic scheduler.")
                else:
                    self.logger.warning("[TRADE_DEAL] scheduler_handler object found but missing 'accelerate_polling' method.")
            except Exception as sch_err:
                self.logger.warning(f"[TRADE_DEAL] Failed to accelerate polling frequency: {sch_err}")

        # 5. WebSocket 实时持仓与风险敞口广播
        if self.ws is not None:
            try:
                payload = {
                    "type": "POSITION_SYNC",
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                    "acc_id": acc_id,
                    "portfolio_delta": float(portfolio_delta),
                    "portfolio_gamma": float(portfolio_gamma),
                    "positions": positions_list
                }
                self.ws.broadcast(payload)
                self.logger.info(
                    f"[TRADE_DEAL] Successfully broadcasted POSITION_SYNC over WebSockets. "
                    f"Portfolio Delta: {portfolio_delta:.2f}, Portfolio Gamma: {portfolio_gamma:.2f}."
                )
            except Exception as ws_err:
                self.logger.warning(f"[TRADE_DEAL] WebSocket broadcast failed: {ws_err}")


class TradeOrderHandler(TradeOrderHandlerBase):
    """
    实盘/模拟盘订单状态变动(Trade Order)回调处理类
    继承自富途 OpenAPI 的 TradeOrderHandlerBase
    """
    def __init__(self, ws_broadcaster=None) -> None:
        """
        初始化 TradeOrder 处理器
        输入:
            ws_broadcaster: WebSocket 广播服务句柄
        """
        super().__init__()
        self.ws = ws_broadcaster
        self.logger = logger_order

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, Any]:
        """
        订单状态变化通知
        """
        if isinstance(rsp_pb, pd.DataFrame):
            ret_code = RET_OK
            data = rsp_pb
        else:
            ret_code, data = super().on_recv_rsp(rsp_pb)

        if ret_code != RET_OK:
            self.logger.error(
                f"[TRADE_ORDER] Callback failed.\n"
                f"Where: backend/handlers/trade_handler.py -> TradeOrderHandler.on_recv_rsp()\n"
                f"Why: OpenD returned error code {ret_code}. Data: {data}\n"
                f"Actionable Advice: Please verify if OpenD is running and if the trade subscription is healthy."
            )
            return RET_ERROR, data
        
        # 将最新的订单状态(如 FILLED, PARTIALLY_FILLED, CANCELLED)直接广播至 Web 控制台控制面板
        try:
            if self.ws is not None and data is not None and not data.empty:
                # 转换任何 Timestamps 字段为字符串，防 json.dumps 崩溃
                df_to_send = data.copy()
                for col in df_to_send.columns:
                    # 统一将时间类型转为 String 以兼容 JSON 序列化
                    if pd.api.types.is_datetime64_any_dtype(df_to_send[col]):
                        df_to_send[col] = df_to_send[col].astype(str)
                    elif len(df_to_send) > 0 and isinstance(df_to_send[col].iloc[0], (datetime, pd.Timestamp)):
                        df_to_send[col] = df_to_send[col].astype(str)
                
                records = df_to_send.to_dict(orient="records")
                self.ws.broadcast({
                    "type": "ORDER_STATUS_UPDATE",
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                    "data": records
                })
                self.logger.info(f"[TRADE_ORDER] Successfully broadcasted {len(records)} order status records.")

                # 订单状态变更持久化到 DuckDB order_history（供审计订单生命周期）
                try:
                    with db_provider.get_lock():
                        conn = db_provider.get_connection()
                        for _, row in data.iterrows():
                            oid = str(row.get("order_id", ""))
                            if not oid or pd.isna(oid):
                                continue
                            otime = pd.to_datetime(str(row.get("create_time", datetime.now())))
                            conn.execute("""
                                INSERT OR REPLACE INTO order_history
                                (order_id, time, code, order_status, trd_side, qty, dealt_qty,
                                 price, dealt_avg_price, acc_id, status_desc)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (
                                oid, otime,
                                str(row.get("code", "")),
                                str(row.get("order_status", "")),
                                str(row.get("trd_side", "")),
                                int(row.get("qty", 0)),
                                int(row.get("dealt_qty", 0)),
                                float(row.get("price", 0.0)),
                                float(row.get("dealt_avg_price", 0.0)),
                                str(row.get("acc_id", settings.FUTU_ACC_ID)),
                                str(row.get("status_desc", ""))
                            ))
                except Exception as db_err:
                    self.logger.warning(f"[TRADE_ORDER] order_history write skipped: {db_err}")
        except Exception as ws_err:
            self.logger.warning(f"[TRADE_ORDER] WebSocket broadcast failed: {ws_err}")

        return RET_OK, data
