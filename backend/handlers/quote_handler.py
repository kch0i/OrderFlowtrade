# -*- coding: utf-8 -*-
"""
[2026-06-26 18:00:00.000] [INFO] [QUOTE] 建立 QQQ 期权与正股实时报价清洗处理器
"""

import pandas as pd
import json
import logging
from typing import Tuple, Dict, Any
from datetime import datetime
from futu import StockQuoteHandlerBase, RET_OK, RET_ERROR
from backend.db.connection import db_provider

# 配置局部日志
logger = logging.getLogger("QUOTE")

def safe_int(val, default=0) -> int:
    """
    安全的整数转换，容忍 "N/A", "NA", None 等值
    """
    if pd.isna(val):
        return default
    if isinstance(val, str):
        val_clean = val.strip()
        if val_clean in ("N/A", "NA", "", "nan", "NaN", "None"):
            return default
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default

def safe_float(val, default=0.0) -> float:
    """
    安全的浮点数转换，容忍 "N/A", "NA", None 等值
    """
    if pd.isna(val):
        return default
    if isinstance(val, str):
        val_clean = val.strip()
        if val_clean in ("N/A", "NA", "", "nan", "NaN", "None"):
            return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default

class QuoteHandler(StockQuoteHandlerBase):
    """
    实时报价推送回调处理类
    继承自富途 OpenAPI 的 StockQuoteHandlerBase
    """
    def __init__(self, db_conn=None, ws_broadcaster=None) -> None:
        """
        初始化 Quote 处理器
        输入:
            db_conn: DuckDB 的线程安全连接句柄/包装器 (若为 None 则使用全局单例 db_provider)
            ws_broadcaster: WebSocket 广播服务句柄，用于向前端实时推送
        """
        super().__init__()
        self.db = db_conn if db_conn is not None else db_provider
        self.ws = ws_broadcaster
        self.logger = logger
        
        # 内存缓存：记录每个标的代码最新一帧的累计成交量，用于计算区间增量
        # 格式: { "US.QQQ": 14500200, "US.QQQ260626C450000": 340 }
        self._last_accumulated_volumes: Dict[str, int] = {}

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, Any]:
        """
        富途 OpenD 底层工作线程异步触发的回调接口
        输入:
            rsp_pb: Protobuf 原始报文体
        输出:
            (RET_OK/RET_ERROR, processed_df_or_err_msg)
        """
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code != RET_OK:
            self.logger.error(
                f"[QUOTE] Callback receive failed.\n"
                f"Where: backend/handlers/quote_handler.py -> QuoteHandler.on_recv_rsp()\n"
                f"Why: OpenD returned error code {ret_code}. Data: {data}\n"
                f"Actionable Advice: Please verify if OpenD is running and connection remains healthy, or check if quote subscription is active."
            )
            return RET_ERROR, data
        
        try:
            cleaned_df = self.process_quote(data)
            return RET_OK, cleaned_df
        except Exception as e:
            self.logger.error(
                f"[QUOTE] Exception in processing quote.\n"
                f"Where: backend/handlers/quote_handler.py -> QuoteHandler.on_recv_rsp()\n"
                f"Why: {str(e)}\n"
                f"Actionable Advice: Check if input DataFrame format changed in Futu API or look for write conflicts in DuckDB."
            )
            return RET_ERROR, str(e)

    def process_quote(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        核心处理与清洗流程 (纯计算与写库，不产生阻塞)
        输入:
            df: 富途推送的原始报价 DataFrame
        输出:
            cleaned_df: Data Shaving 剃刀清洗后的 DataFrame
        """
        if df is None or df.empty:
            return pd.DataFrame()

        cleaned_rows = []

        for _, row in df.iterrows():
            code = row.get("code", "")
            if not code or pd.isna(code):
                continue
            
            # 1. 提取或融合时间戳对齐 (优先读取 data_date 和 data_time, 其次采用服务器时间或本地高精度时间)
            data_date = row.get("data_date", "")
            data_time = row.get("data_time", "")
            
            # 若 data_date 为 nan 或者是空，用本地当前日期
            if pd.isna(data_date) or not data_date:
                data_date = datetime.now().strftime("%Y-%m-%d")
            if pd.isna(data_time) or not data_time:
                data_time = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                
            try:
                # 拼接并转换
                ts_str = f"{data_date} {data_time}"
                timestamp = pd.to_datetime(ts_str)
            except Exception:
                timestamp = pd.to_datetime(datetime.now())

            # 2. 提取最新累计成交量，并进行区间增量成交量 (Interval Volume) 作差计算
            accumulated_volume = safe_int(row.get("volume", 0))
            
            if code not in self._last_accumulated_volumes:
                # 首次启动初始化缓存，区间增量记为 0
                interval_volume = 0
            else:
                last_vol = self._last_accumulated_volumes[code]
                if accumulated_volume < last_vol:
                    # 跨日或数据重置
                    interval_volume = accumulated_volume
                else:
                    interval_volume = accumulated_volume - last_vol
            
            # 覆写内存缓存
            self._last_accumulated_volumes[code] = accumulated_volume

            # 3. 核心字段清洗与 Data Shaving (只保留 10 个高计算价值的核心物理字段)
            last_price = safe_float(row.get("last_price", 0.0))
            open_interest = safe_int(row.get("open_interest", 0))
            iv = safe_float(row.get("implied_volatility", 0.0))
            delta = safe_float(row.get("delta", 0.0))
            gamma = safe_float(row.get("gamma", 0.0))
            vega = safe_float(row.get("vega", 0.0))
            theta = safe_float(row.get("theta", 0.0))

            # 隐波与希腊字母合理性约束与裁剪
            # 若 IV <= 0.01% (0.0001) 或 IV >= 500% (5.0)，则裁剪或舍弃
            if iv <= 0.0001 or iv >= 5.0:
                iv = 0.0
                delta = 0.0
                gamma = 0.0
                vega = 0.0
                theta = 0.0

            cleaned_row = {
                "timestamp": timestamp,
                "code": code,
                "last_price": last_price,
                "volume": interval_volume,  # 物理上保存 Interval Volume 增量
                "open_interest": open_interest,
                "iv": iv,
                "delta": delta,
                "gamma": gamma,
                "vega": vega,
                "theta": theta
            }
            cleaned_rows.append(cleaned_row)

            # 4. 安全更新共享内存状态，交付主事件循环统筹广播
            if code == "US.QQQ":
                from backend.futu_manager import futu_manager
                futu_manager.market_state["spot_price"] = float(last_price)
                futu_manager.market_state["timestamp"] = timestamp

        if not cleaned_rows:
            return pd.DataFrame()

        cleaned_df = pd.DataFrame(cleaned_rows)

        # 5. 极速线程安全写入 DuckDB (通过 Connection Lock 保护)
        try:
            with self.db.get_lock():
                conn = self.db.get_connection()
                conn.register("temp_quote_df", cleaned_df)
                # 使用 INSERT OR REPLACE 保持物理唯一性，杜绝多线程写冲突
                conn.execute("""
                    INSERT OR REPLACE INTO market_quotes_history (
                        timestamp, code, last_price, volume, open_interest, iv, delta, gamma, vega, theta
                    ) SELECT 
                        timestamp, code, last_price, volume, open_interest, iv, delta, gamma, vega, theta 
                    FROM temp_quote_df
                """)
                conn.unregister("temp_quote_df")
                self.logger.info(f"[QUOTE] Successfully saved {len(cleaned_df)} shaved quote records to market_quotes_history.")
        except Exception as db_err:
            self.logger.error(
                f"[QUOTE] DuckDB write transaction failed.\n"
                f"Where: backend/handlers/quote_handler.py -> QuoteHandler.process_quote()\n"
                f"Why: {str(db_err)}\n"
                f"Actionable Advice: Check for concurrent write locks or DuckDB thread-safety contention, and verify market_quotes_history structure."
            )
            raise db_err

        return cleaned_df
