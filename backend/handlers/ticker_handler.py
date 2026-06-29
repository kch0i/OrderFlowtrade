# -*- coding: utf-8 -*-
"""
[2026-06-26 18:00:00.000] [INFO] [TICKER] 建立 QQQ 高频逐笔成交(Ticker)清洗与 CVD/VPIN 计算回调处理器
"""

import logging
import json
from collections import deque
from datetime import datetime
from typing import Tuple, Dict, Any, List, Optional
import pandas as pd
from futu import TickerHandlerBase, RET_OK, RET_ERROR
from backend.db.connection import db_provider

# 配置局部日志
logger = logging.getLogger("TICKER")

class TickerHandler(TickerHandlerBase):
    """
    实时高频逐笔成交推送回调处理类
    继承自富途 OpenAPI 的 TickerHandlerBase
    """
    def __init__(self, db_conn=None, ws_broadcaster=None, bucket_size: int = 50000, num_buckets: int = 50) -> None:
        """
        初始化 Ticker 处理器
        输入:
            db_conn: DuckDB 连接单例 (若为 None 则使用全局单例 db_provider)
            ws_broadcaster: WebSocket 广播服务句柄
            bucket_size: VPIN 单个量桶的股数容量 V (默认 50,000 股)
            num_buckets: VPIN 计算滑动窗口中包含的量桶数 N (默认 50 个)
        """
        super().__init__()
        self.db = db_conn if db_conn is not None else db_provider
        self.ws = ws_broadcaster
        self.logger = logger
        
        # 1. 累计成交量偏差 (CVD) 内存状态 - 按标的独立维护
        self._cvd: Dict[str, float] = {}  # keyed by ticker code

        # 2. VPIN 内存分桶状态机
        self.bucket_size: int = bucket_size
        self.num_buckets: int = num_buckets

        # 当前进行中(未填满)的 VPIN 桶状态 - 按标的独立维护
        self._bucket_vol: Dict[str, float] = {}  # keyed by ticker code
        self._bucket_buy: Dict[str, float] = {}  # keyed by ticker code
        self._bucket_sell: Dict[str, float] = {}  # keyed by ticker code

        # 已封好、固定容量 V 的历史桶 - 按标的独立维护 (保存 (V_buy, V_sell) 元组，最长为 N)
        self._sealed_buckets: Dict[str, deque] = {}  # keyed by ticker code

        # 最新 VPIN 值 - 按标的独立维护
        self._vpin: Dict[str, float] = {}  # keyed by ticker code

        # 在数据库中确保物理 Ticker 历史底表存在 (自愈/自建模式)
        self._ensure_ticker_history_table()

    def reset_vpin_state(self, ticker_code: Optional[str] = None) -> None:
        """
        重置 VPIN 内存分桶状态。
        当 bucket_size 被动态变更时调用，防止新/旧桶容量混合导致 VPIN 计算畸变。
        输入:
            ticker_code: 可选，标的代码。若提供则仅重置该标的的状态；若为 None 则重置所有标的。
        """
        if ticker_code is not None:
            self._bucket_vol.pop(ticker_code, None)
            self._bucket_buy.pop(ticker_code, None)
            self._bucket_sell.pop(ticker_code, None)
            self._sealed_buckets.pop(ticker_code, None)
            self._vpin.pop(ticker_code, None)
            self._cvd.pop(ticker_code, None)
            self.logger.info(
                f"[TICKER] VPIN state reset for {ticker_code}. "
                f"bucket_size={self.bucket_size}, num_buckets={self.num_buckets}."
            )
        else:
            self._bucket_vol.clear()
            self._bucket_buy.clear()
            self._bucket_sell.clear()
            self._sealed_buckets.clear()
            self._vpin.clear()
            self._cvd.clear()
            self.logger.info(
                f"[TICKER] VPIN state reset for all tickers. "
                f"bucket_size={self.bucket_size}, num_buckets={self.num_buckets}."
            )

    def _ensure_ticker_history_table(self) -> None:
        """确保在 DuckDB 中建立 cleaned ticker_history 物理表格"""
        try:
            with self.db.get_lock():
                conn = self.db.get_connection()
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS ticker_history (
                        sequence BIGINT PRIMARY KEY,
                        time TIMESTAMP,
                        code VARCHAR(32),
                        price DOUBLE,
                        volume BIGINT,
                        ticker_direction VARCHAR(16),
                        type VARCHAR(32)
                    );
                """)
                self.logger.info("[TICKER] 🟢 DuckDB ticker_history table verified/created.")
        except Exception as e:
            self.logger.error(
                f"[TICKER] Failed to bootstrap ticker_history table.\n"
                f"Where: backend/handlers/ticker_handler.py -> TickerHandler._ensure_ticker_history_table()\n"
                f"Why: {str(e)}\n"
                f"Actionable Advice: Check DuckDB connection permissions or file lock state."
            )

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, Any]:
        """
        重写逐笔明细推送回调
        输入:
            rsp_pb: 原始 protobuf 报文
        输出:
            (RET_OK/RET_ERROR, processed_df)
        """
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code != RET_OK:
            self.logger.error(
                f"[TICKER] Ticker callback failed.\n"
                f"Where: backend/handlers/ticker_handler.py -> TickerHandler.on_recv_rsp()\n"
                f"Why: OpenD returned error code {ret_code}. Data: {data}\n"
                f"Actionable Advice: Please verify if OpenD is running and if the ticker subscription remains active."
            )
            return RET_ERROR, data
        
        try:
            processed_data = self.process_ticker(data)
            return RET_OK, processed_data
        except Exception as e:
            self.logger.error(
                f"[TICKER] Exception in processing ticker.\n"
                f"Where: backend/handlers/ticker_handler.py -> TickerHandler.on_recv_rsp()\n"
                f"Why: {str(e)}\n"
                f"Actionable Advice: Check if ticker columns changed or look for concurrent DB locking."
            )
            return RET_ERROR, str(e)

    def update_vpin_state(self, ticker_code: str, direction: str, vol: int) -> Optional[float]:
        """
        VPIN 内存分桶状态机更新 (量能同步 Carry-over 精准截断分桶算法)
        输入:
            ticker_code: 标的代码 (如 "US.QQQ")，用于区分不同标的的独立桶状态
            direction: 交易方向 ('BUY', 'SELL', 'NEUTRAL')
            vol: 交易股数
        输出:
            vpin_val: 当刚好封满一档新桶时，返回滚动的 VPIN 算子值；若未封满则返回 None
        """
        # 1. 判定当前 Tick 的 buy/sell 成交量分配比例
        if direction == "BUY":
            tick_buy, tick_sell = float(vol), 0.0
        elif direction == "SELL":
            tick_buy, tick_sell = 0.0, float(vol)
        else:  # NEUTRAL: 采用中性平分剃刀
            tick_buy, tick_sell = float(vol) / 2.0, float(vol) / 2.0

        # 2. 读取当前标的的独立桶状态，若不存在则初始化
        b_vol = self._bucket_vol.get(ticker_code, 0.0)
        b_buy = self._bucket_buy.get(ticker_code, 0.0)
        b_sell = self._bucket_sell.get(ticker_code, 0.0)
        if ticker_code not in self._sealed_buckets:
            self._sealed_buckets[ticker_code] = deque(maxlen=self.num_buckets)
        sealed = self._sealed_buckets[ticker_code]

        remaining_tick_vol = float(vol)

        while remaining_tick_vol > 0.0:
            # 计算当前量桶距离被填满还差多少额度
            space_left = self.bucket_size - b_vol

            # 安全防线：若 space_left <= 0，物理强制封桶重置 (防溢出)
            if space_left <= 0:
                sealed.append((b_buy, b_sell))
                b_vol = 0.0
                b_buy = 0.0
                b_sell = 0.0
                space_left = self.bucket_size

            if remaining_tick_vol < space_left:
                # A. 当前 Ticker 未突破桶界限：直接塞入并累加
                b_vol += remaining_tick_vol
                # 按比例分配买卖量
                ratio = remaining_tick_vol / vol
                b_buy += ratio * tick_buy
                b_sell += ratio * tick_sell
                remaining_tick_vol = 0.0
            else:
                # B. 当前 Ticker 将当前桶彻底撑爆：进行精确分割与 Carry-over 溢出携带
                ratio = space_left / vol
                b_buy += ratio * tick_buy
                b_sell += ratio * tick_sell

                # 封桶写入历史双端队列
                sealed.append((b_buy, b_sell))

                # 计算溢出携带部分
                remaining_tick_vol -= space_left
                tick_buy_left = (remaining_tick_vol / vol) * tick_buy
                tick_sell_left = (remaining_tick_vol / vol) * tick_sell

                # 初始化开启全新 VPIN 桶
                b_vol = 0.0
                b_buy = 0.0
                b_sell = 0.0

                # 扣减后的溢出部分作为下一次循环的基础
                tick_buy, tick_sell = tick_buy_left, tick_sell_left
                vol = remaining_tick_vol if remaining_tick_vol > 0 else 1.0

        # 3. 写回当前标的的独立桶状态
        self._bucket_vol[ticker_code] = b_vol
        self._bucket_buy[ticker_code] = b_buy
        self._bucket_sell[ticker_code] = b_sell

        # 4. 当已封好的历史量桶队列长度达到 N 时，计算最新的 VPIN
        if len(sealed) == self.num_buckets:
            # VPIN = Sum(|V_buy_k - V_sell_k|) / (N * V)
            v_sum = sum(abs(b - s) for b, s in sealed)
            vpin_val = v_sum / (self.num_buckets * self.bucket_size)
            self._vpin[ticker_code] = float(vpin_val)
            return float(vpin_val)

        return None

    def process_ticker(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        处理逐笔明细数据：噪声清洗、CVD 累加、VPIN 内存分桶及 Data Shaving 写入
        输入:
            df: 富途推送的原始逐笔明细 DataFrame
        输出:
            cleaned_df: 剃刀过滤后入库的 DataFrame
        """
        if df is None or df.empty:
            return pd.DataFrame()

        cleaned_rows = []
        latest_vpin = None
        latest_ts = None
        ticker_code = "US.QQQ"

        # 按照物理发生时间戳升序排序 (防乱序推送)
        df_sorted = df.copy()
        if "time" in df_sorted.columns:
            df_sorted["parsed_time"] = pd.to_datetime(df_sorted["time"])
            df_sorted = df_sorted.sort_values(by="parsed_time").reset_index(drop=True)
        else:
            df_sorted["parsed_time"] = pd.to_datetime(datetime.now())

        for _, row in df_sorted.iterrows():
            code = row.get("code", "US.QQQ")
            ticker_code = code
            sequence = int(row.get("sequence", 0))
            price = float(row.get("price", 0.0))
            vol = int(row.get("volume", 0))
            direction = str(row.get("ticker_direction", "NEUTRAL")).upper()
            tick_type = str(row.get("type", "NORMAL")).upper()
            timestamp = row["parsed_time"]
            latest_ts = timestamp

            # 1. 机构级噪声清洗过滤器 (Microstructure Filter)
            # A. 碎股过滤 (Odd Lot Filtering)
            if "ODD_LOT" in tick_type:
                continue
                
            # B. 迟报交易过滤 (Late Report Filtering)
            if any(late in tick_type for late in ["LATE", "REOP"]):
                continue

            # C. 异常成交量过滤
            if vol <= 0:
                continue

            # 2. CVD (Cumulative Volume Delta) 计算与更新
            if direction == "BUY":
                cvd_inc = float(vol)
            elif direction == "SELL":
                cvd_inc = -float(vol)
            else:  # NEUTRAL
                cvd_inc = 0.0
            
            self._cvd[ticker_code] = self._cvd.get(ticker_code, 0.0) + cvd_inc

            # 3. VPIN 内存分桶状态机更新 (带中性暗盘 volume 平分)
            vpin_calc = self.update_vpin_state(ticker_code, direction, vol)
            if vpin_calc is not None:
                latest_vpin = vpin_calc

            # 4. Data Shaving 剃刀去重: 仅保留 7 个高价值物理特征列
            cleaned_row = {
                "sequence": sequence,
                "time": timestamp,
                "code": code,
                "price": price,
                "volume": int(vol),
                "ticker_direction": direction,
                "type": tick_type
            }
            cleaned_rows.append(cleaned_row)

        if not cleaned_rows:
            return pd.DataFrame()

        cleaned_df = pd.DataFrame(cleaned_rows)

        # 5. 极速线程安全写入 DuckDB (写入 ticker_history 表)
        try:
            with self.db.get_lock():
                conn = self.db.get_connection()
                conn.register("temp_ticker_df", cleaned_df)
                # 使用 INSERT OR IGNORE 保持主键 (sequence) 唯一性与绝对幂等，防网络重试重复写盘
                conn.execute("""
                    INSERT OR IGNORE INTO ticker_history (
                        sequence, time, code, price, volume, ticker_direction, type
                    ) SELECT 
                        sequence, time, code, price, volume, ticker_direction, type 
                    FROM temp_ticker_df
                """)
                conn.unregister("temp_ticker_df")
                self.logger.info(f"[TICKER] Saved {len(cleaned_df)} cleaned tickers into ticker_history.")
        except Exception as db_err:
            self.logger.error(
                f"[TICKER] DuckDB write transaction failed for ticker_history.\n"
                f"Where: backend/handlers/ticker_handler.py -> TickerHandler.process_ticker()\n"
                f"Why: {str(db_err)}\n"
                f"Actionable Advice: Please inspect for concurrent write conflicts or database locked."
            )
            raise db_err

        # 6. 若产生新滚动的 VPIN 值，则同步写入 micro_metrics_history 时序表中
        if latest_vpin is not None and latest_ts is not None:
            try:
                with self.db.get_lock():
                    conn = self.db.get_connection()
                    # 强制时间戳对齐整秒，与 BookHandler OBI/OFI 写入合并于同一行
                    ts_aligned = latest_ts.replace(microsecond=0) if hasattr(latest_ts, 'replace') else latest_ts
                    conn.execute("""
                        INSERT INTO micro_metrics_history (timestamp, ticker, vpin, cvd, source)
                        VALUES (?, ?, ?, ?, 'live')
                        ON CONFLICT (timestamp, ticker) DO UPDATE SET
                            vpin = excluded.vpin,
                            cvd = excluded.cvd
                    """, (ts_aligned, ticker_code, latest_vpin, float(self._cvd.get(ticker_code, 0.0))))
                    self.logger.info(f"[TICKER] 🎯 VPIN calculation triggered: {latest_vpin:.4f} at {latest_ts}.")
            except Exception as db_err2:
                self.logger.error(
                    f"[TICKER] DuckDB write failed for VPIN in micro_metrics_history.\n"
                    f"Where: backend/handlers/ticker_handler.py -> TickerHandler.process_ticker()\n"
                    f"Why: {str(db_err2)}\n"
                    f"Actionable Advice: Inspect table structure and lock concurrency."
                )
                raise db_err2

        # 7. 安全更新共享内存状态（按标的分桶），交付主事件循环统筹广播
        if latest_ts is not None:
            from backend.futu_manager import futu_manager
            state = futu_manager.get_ticker_state(ticker_code)
            if latest_vpin is not None:
                state["vpin"] = float(latest_vpin)
            state["cvd"] = float(self._cvd.get(ticker_code, 0.0))

        # 8. 广播逐笔成交明细 + CVD 到前端（订单流分析核心数据）
        if self.ws and not cleaned_df.empty:
            ticks_for_frontend = cleaned_df.copy()
            # 转换时间列为字符串，避免 JSON 序列化报错
            if "time" in ticks_for_frontend.columns:
                ticks_for_frontend["time"] = ticks_for_frontend["time"].astype(str)
            # 将本批次全部清洗后的逐笔成交发送给前端（前端按 sequence 去重累加）
            tick_dicts = ticks_for_frontend.tail(200).to_dict(orient="records")
            self.ws.broadcast({
                "type": "TICKER_BROADCAST",
                "timestamp": datetime.now().isoformat(),
                "payload": {
                    "code": ticker_code,
                    "ticks": tick_dicts,
                    "cvd": float(self._cvd.get(ticker_code, 0.0))
                }
            })

        return cleaned_df
