# -*- coding: utf-8 -*-
"""
历史图表 REST API — K线 / 微结构指标 / GEX 剖面回放
挂载于 /api/charts
"""
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Query, HTTPException
from backend.db.connection import db_provider

logger = logging.getLogger("backend.api.charts")

router = APIRouter(prefix="/api/charts", tags=["charts"])


# ═══════════════════════════════════════════════════════════════
# GET /kline — 查询 K 线历史数据 (OHLCV)
# ═══════════════════════════════════════════════════════════════

@router.get("/kline")
async def get_kline(
    code: str = Query("US.QQQ", description="标的代码"),
    ktype: str = Query("K_1M", description="K线类型: K_1M, K_5M, K_15M, K_30M, K_60M, K_DAY"),
    start: Optional[str] = Query(None, description="开始时间 ISO 格式"),
    end: Optional[str] = Query(None, description="结束时间 ISO 格式"),
    limit: int = Query(1000, ge=1, le=5000, description="最大返回条数"),
):
    """
    返回指定标的和类型的 K 线 OHLCV 序列，按 time_key ASC。
    """
    try:
        conditions = ["code = ?", "ktype = ?"]
        params = [code, ktype]

        if start:
            conditions.append("time_key >= ?")
            params.append(start)
        if end:
            conditions.append("time_key <= ?")
            params.append(end)

        where = "WHERE " + " AND ".join(conditions)
        query = f"""
            SELECT time_key, open, high, low, close, volume
            FROM kline_history
            {where}
            ORDER BY time_key ASC
            LIMIT ?
        """
        params.append(limit)

        with db_provider.get_lock():
            conn = db_provider.get_connection()
            rows = conn.execute(query, params).fetchall()

        bars = []
        for row in rows:
            bars.append({
                "time": row[0].isoformat() if isinstance(row[0], datetime) else str(row[0]),
                "open": float(row[1]) if row[1] is not None else 0.0,
                "high": float(row[2]) if row[2] is not None else 0.0,
                "low": float(row[3]) if row[3] is not None else 0.0,
                "close": float(row[4]) if row[4] is not None else 0.0,
                "volume": int(row[5]) if row[5] is not None else 0,
            })

        return {"bars": bars}

    except Exception as e:
        logger.error(f"Kline query failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ═══════════════════════════════════════════════════════════════
# GET /micro-metrics — 查询微观结构指标时序
# ═══════════════════════════════════════════════════════════════

@router.get("/micro-metrics")
async def get_micro_metrics(
    ticker: str = Query("US.QQQ", description="标的代码"),
    start: Optional[str] = Query(None, description="开始时间 ISO 格式"),
    end: Optional[str] = Query(None, description="结束时间 ISO 格式"),
):
    """
    返回指定标的的 OFI / OBI / VPIN / CVD 微观指标时序序列。
    """
    try:
        conditions = ["ticker = ?"]
        params = [ticker]

        if start:
            conditions.append("timestamp >= ?")
            params.append(start)
        if end:
            conditions.append("timestamp <= ?")
            params.append(end)

        where = "WHERE " + " AND ".join(conditions)
        query = f"""
            SELECT timestamp, ofi, obi, vpin, cvd
            FROM micro_metrics_history
            {where}
            ORDER BY timestamp ASC
        """

        with db_provider.get_lock():
            conn = db_provider.get_connection()
            rows = conn.execute(query, params).fetchall()

        points = []
        for row in rows:
            points.append({
                "timestamp": row[0].isoformat() if isinstance(row[0], datetime) else str(row[0]),
                "ofi": float(row[1]) if row[1] is not None else 0.0,
                "obi": float(row[2]) if row[2] is not None else 0.0,
                "vpin": float(row[3]) if row[3] is not None else 0.0,
                "cvd": float(row[4]) if row[4] is not None else 0.0,
            })

        return {"points": points}

    except Exception as e:
        logger.error(f"Micro metrics query failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ═══════════════════════════════════════════════════════════════
# GET /gex-profile — 查询 GEX 剖面历史快照
# ═══════════════════════════════════════════════════════════════

@router.get("/gex-profile")
async def get_gex_profile(
    ticker: str = Query("US.QQQ", description="标的代码"),
    start: Optional[str] = Query(None, description="开始时间 ISO 格式"),
    end: Optional[str] = Query(None, description="结束时间 ISO 格式"),
):
    """
    返回 GEX 剖面历史快照序列。每个快照含时间戳、推断现货价、和按行权价聚合的 GEX 数据。
    现货价通过各行权价 total_gex 中性点线性插值推断。
    """
    try:
        conditions = ["ticker = ?"]
        params = [ticker]

        if start:
            conditions.append("timestamp >= ?")
            params.append(start)
        if end:
            conditions.append("timestamp <= ?")
            params.append(end)

        where = "WHERE " + " AND ".join(conditions)
        query = f"""
            SELECT timestamp, strike, call_gex, put_gex, total_gex
            FROM gex_profiles
            {where}
            ORDER BY timestamp ASC, strike ASC
        """

        with db_provider.get_lock():
            conn = db_provider.get_connection()
            rows = conn.execute(query, params).fetchall()

        if not rows:
            return {"snapshots": []}

        # 按时间戳分组
        from collections import OrderedDict
        groups = OrderedDict()
        for row in rows:
            ts = row[0]
            ts_key = ts.isoformat() if isinstance(ts, datetime) else str(ts)
            if ts_key not in groups:
                groups[ts_key] = []
            groups[ts_key].append({
                "strike": float(row[1]),
                "callGex": float(row[2]) if row[2] is not None else 0.0,
                "putGex": float(row[3]) if row[3] is not None else 0.0,
                "totalGex": float(row[4]) if row[4] is not None else 0.0,
            })

        def _infer_spot_price(profile: list) -> float:
            """通过 total_gex 符号翻转点线性插值推断现货价格"""
            if len(profile) < 2:
                # 单点 fallback：取中间行权价
                return profile[0]["strike"] if profile else 450.0

            sorted_strikes = sorted(profile, key=lambda x: x["strike"])
            for i in range(len(sorted_strikes) - 1):
                a, b = sorted_strikes[i], sorted_strikes[i + 1]
                if a["totalGex"] * b["totalGex"] < 0:
                    # 线性插值 Zero-GEX 中性点
                    denom = b["totalGex"] - a["totalGex"]
                    if abs(denom) < 1e-9:
                        return (a["strike"] + b["strike"]) / 2.0
                    flip = a["strike"] - a["totalGex"] * (b["strike"] - a["strike"]) / denom
                    return round(flip, 2)
            # 未找到符号翻转：取中间行权价
            return sorted_strikes[len(sorted_strikes) // 2]["strike"]

        snapshots = []
        for ts_key, profile_items in groups.items():
            spot = _infer_spot_price(profile_items)
            snapshots.append({
                "timestamp": ts_key,
                "spotPrice": spot,
                "profile": profile_items,
            })

        return {"snapshots": snapshots}

    except Exception as e:
        logger.error(f"GEX profile query failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
