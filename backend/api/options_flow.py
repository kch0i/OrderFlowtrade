# -*- coding: utf-8 -*-
"""
期权异动监控 REST API — 异常 IV/OI 变更检测、IV Rank 热度图
挂载于 /api/options-flow
"""
import logging
from datetime import date as date_type, timedelta
from typing import Optional

from fastapi import APIRouter, Query, HTTPException

from backend.db.connection import db_provider

logger = logging.getLogger("backend.api.options_flow")

router = APIRouter(prefix="/api/options-flow", tags=["options-flow"])


# ═══════════════════════════════════════════════════════════════
# 工具函数：解析期权代码
# ═══════════════════════════════════════════════════════════════

def parse_option_code(code: str) -> Optional[dict]:
    """
    解析期权代码，提取行权价、类型(CALL/PUT)、到期日。
    格式: US.QQQ{YYMMDD}{C/P}{strike*1000}
    示例: US.QQQ260626C450000 → CALL, strike=450.00, expiry=2026-06-26
    """
    if not code.startswith("US.QQQ") or len(code) < 18:
        return None
    try:
        suffix = code[6:]  # 去掉 "US.QQQ"
        date_part = suffix[:6]   # YYMMDD
        type_char = suffix[6]     # C or P
        strike_part = suffix[7:]  # strike*1000

        # 解析日期
        yy = int(date_part[:2])
        mm = int(date_part[2:4])
        dd = int(date_part[4:6])
        expiry = f"20{yy:02d}-{mm:02d}-{dd:02d}"

        # 解析行权价
        strike = int(strike_part.lstrip('0') or '0') / 1000.0

        opt_type = "CALL" if type_char.upper() == "C" else "PUT"
        return {"strike": strike, "type": opt_type, "expiry": expiry, "code": code}
    except (ValueError, IndexError):
        return None


# ═══════════════════════════════════════════════════════════════
# REST 端点
# ═══════════════════════════════════════════════════════════════

@router.get("/unusual")
async def get_unusual_activity(
    date: Optional[str] = Query(None, description="分析日期 YYYY-MM-DD，默认最新交易日"),
    min_iv_change: float = Query(0.1, ge=0.0, description="IV 绝对变化最小阈值（如 0.1 = 10个百分点）"),
    min_oi_change: float = Query(0.2, ge=0.0, description="OI 变化率最小阈值（0.2 = 20%）"),
    limit: int = Query(50, ge=1, le=200, description="返回条数上限"),
):
    """
    检测期权异常活动：
    - 对比每个期权合约当日最新 IV 与前一日 IV
    - 对比当日最新 OI 与前一日 OI
    - 过滤满足 min_iv_change 或 min_oi_change 的异常项
    """
    try:
        # 确定分析日期：若未指定，取 market_quotes_history 中的最新日期
        with db_provider.get_lock():
            conn = db_provider.get_connection()

            if date is None:
                latest_row = conn.execute(
                    "SELECT DATE(MAX(timestamp)) FROM market_quotes_history WHERE code != 'US.QQQ'"
                ).fetchone()
                if latest_row is None or latest_row[0] is None:
                    return {"unusual": [], "date": None, "message": "数据库中尚无期权行情数据"}
                analysis_date = str(latest_row[0])
            else:
                analysis_date = date

            # 前一日（简单用 DATE - 1）
            prev_date_q = conn.execute(
                "SELECT DATE(?) - INTERVAL 1 DAY", (analysis_date,)
            ).fetchone()
            prev_date = str(prev_date_q[0]) if prev_date_q and prev_date_q[0] else None

            if prev_date is None:
                return {"unusual": [], "date": analysis_date, "message": "无法确定前一交易日"}

        # 获取分析日所有期权合约的最新快照（当天最后一条记录）
        with db_provider.get_lock():
            conn = db_provider.get_connection()

            # 当日每合约最新记录
            current_rows = conn.execute("""
                WITH latest AS (
                    SELECT code, MAX(timestamp) AS max_ts
                    FROM market_quotes_history
                    WHERE code != 'US.QQQ'
                      AND DATE(timestamp) = ?
                    GROUP BY code
                )
                SELECT m.code, m.last_price, m.volume, m.open_interest, m.iv
                FROM market_quotes_history m
                JOIN latest l ON m.code = l.code AND m.timestamp = l.max_ts
            """, (analysis_date,)).fetchall()

            # 前一日每合约最新记录
            prev_rows = conn.execute("""
                WITH latest AS (
                    SELECT code, MAX(timestamp) AS max_ts
                    FROM market_quotes_history
                    WHERE code != 'US.QQQ'
                      AND DATE(timestamp) = ?
                    GROUP BY code
                )
                SELECT m.code, m.open_interest, m.iv
                FROM market_quotes_history m
                JOIN latest l ON m.code = l.code AND m.timestamp = l.max_ts
            """, (prev_date,)).fetchall()

        # 构建前日数据索引
        prev_map: dict = {}
        for row in prev_rows:
            prev_map[row[0]] = {"open_interest": row[1], "iv": row[2]}

        results = []
        for row in current_rows:
            code = row[0]
            last_price = row[1] or 0.0
            cur_oi = row[3] or 0
            cur_iv = row[4] or 0.0

            prev = prev_map.get(code)
            prev_oi = prev["open_interest"] if prev else cur_oi
            prev_iv = prev["iv"] if prev else cur_iv

            # 计算变化
            iv_change = cur_iv - prev_iv
            iv_change_pct = iv_change / prev_iv if prev_iv and prev_iv != 0 else 0.0

            oi_change_pct = (cur_oi - prev_oi) / prev_oi if prev_oi and prev_oi != 0 else 0.0

            # 判断是否异常
            is_unusual_iv = abs(iv_change) >= min_iv_change
            is_unusual_oi = abs(oi_change_pct) >= min_oi_change

            if is_unusual_iv or is_unusual_oi:
                parsed = parse_option_code(code)
                if parsed is None:
                    continue
                results.append({
                    "code": code,
                    "strike": parsed["strike"],
                    "type": parsed["type"],
                    "expiry": parsed["expiry"],
                    "currentIv": round(cur_iv, 4),
                    "prevIv": round(prev_iv, 4),
                    "ivChange": round(iv_change, 4),
                    "ivChangePct": round(iv_change_pct, 4),
                    "currentOi": cur_oi,
                    "prevOi": prev_oi,
                    "oiChangePct": round(oi_change_pct, 4),
                    "lastPrice": round(last_price, 4),
                    "ivUnusual": is_unusual_iv,
                    "oiUnusual": is_unusual_oi,
                })

        # 按 IV 变化绝对值降序排序，取 top N
        results.sort(key=lambda x: abs(x["ivChange"]), reverse=True)
        results = results[:limit]

        return {"unusual": results, "date": analysis_date}

    except Exception as e:
        logger.error(f"Unusual activity query failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/iv-rank")
async def get_iv_rank(
    ticker_prefix: Optional[str] = Query(None, description="标的筛选，如 'US.QQQ' 只返回 QQQ 期权"),
    days: int = Query(30, ge=1, le=90, description="回顾天数"),
):
    """
    计算每个期权合约的 IV Rank（当前 IV 在过去 N 天中的位置）。
    IV Rank = (current_iv - min_iv) / (max_iv - min_iv) * 100

    返回可用于热力图展示的 points 列表。
    """
    try:
        # 确定时间窗口
        end_date = date_type.today()
        start_date = end_date - timedelta(days=days)

        where_clause = "WHERE code != 'US.QQQ'"
        params = [str(start_date), str(end_date)]

        if ticker_prefix:
            where_clause += " AND code LIKE ?"
            params.append(f"{ticker_prefix}%")

        params_where = params.copy()

        # 窗口期每个合约的 IV min/max
        range_query = f"""
            SELECT code, MIN(iv) AS min_iv, MAX(iv) AS max_iv
            FROM market_quotes_history
            {where_clause}
              AND DATE(timestamp) >= ? AND DATE(timestamp) <= ?
            GROUP BY code
        """

        # 最新 IV（窗口内最后一条记录）
        latest_query = f"""
            WITH latest AS (
                SELECT code, MAX(timestamp) AS max_ts
                FROM market_quotes_history
                {where_clause}
                  AND DATE(timestamp) >= ? AND DATE(timestamp) <= ?
                GROUP BY code
            )
            SELECT m.code, m.iv
            FROM market_quotes_history m
            JOIN latest l ON m.code = l.code AND m.timestamp = l.max_ts
        """

        with db_provider.get_lock():
            conn = db_provider.get_connection()

            range_rows = conn.execute(range_query, params_where).fetchall()
            latest_rows = conn.execute(latest_query, params_where).fetchall()

        # 构建映射
        range_map: dict = {}
        for row in range_rows:
            range_map[row[0]] = {"min_iv": row[1] or 0.0, "max_iv": row[2] or 0.0}

        latest_map: dict = {}
        for row in latest_rows:
            latest_map[row[0]] = row[1] or 0.0

        points = []
        for code, current_iv in latest_map.items():
            rng = range_map.get(code, {"min_iv": current_iv, "max_iv": current_iv})
            min_iv = rng["min_iv"]
            max_iv = rng["max_iv"]

            iv_range = max_iv - min_iv
            if iv_range > 0:
                iv_rank = round((current_iv - min_iv) / iv_range * 100.0, 2)
            else:
                iv_rank = 50.0  # 无变化时默认中位

            parsed = parse_option_code(code)
            if parsed is None:
                continue

            points.append({
                "code": code,
                "strike": parsed["strike"],
                "expiry": parsed["expiry"],
                "type": parsed["type"],
                "ivRank": iv_rank,
                "currentIv": round(current_iv, 4),
            })

        return {"points": points}

    except Exception as e:
        logger.error(f"IV Rank query failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/volume-spike")
async def get_volume_spike(
    date: Optional[str] = Query(None, description="分析日期 YYYY-MM-DD"),
    min_volume_ratio: float = Query(2.0, ge=1.0, description="成交量/均量最小比值"),
    limit: int = Query(50, ge=1, le=200, description="返回条数上限"),
):
    """
    检测成交量异动：对比当日成交量与过去 N 日平均成交量的比值。
    """
    try:
        lookback_days = 5  # 用前 5 天作为均量参照

        with db_provider.get_lock():
            conn = db_provider.get_connection()

            if date is None:
                latest_row = conn.execute(
                    "SELECT DATE(MAX(timestamp)) FROM market_quotes_history WHERE code != 'US.QQQ'"
                ).fetchone()
                if latest_row is None or latest_row[0] is None:
                    return {"spikes": [], "date": None, "message": "数据库中尚无期权行情数据"}
                analysis_date = str(latest_row[0])
            else:
                analysis_date = date

        # 当日每合约总成交量
        with db_provider.get_lock():
            conn = db_provider.get_connection()

            current_rows = conn.execute("""
                WITH latest AS (
                    SELECT code, MAX(timestamp) AS max_ts
                    FROM market_quotes_history
                    WHERE code != 'US.QQQ' AND DATE(timestamp) = ?
                    GROUP BY code
                )
                SELECT m.code, m.last_price, m.volume, m.open_interest, m.iv
                FROM market_quotes_history m
                JOIN latest l ON m.code = l.code AND m.timestamp = l.max_ts
            """, (analysis_date,)).fetchall()

        # 过去 N 日每合约日成交量均值（使用每天最新快照的 volume 作为快照量近似）
        # 因为没有逐笔合成成交量，我们用每天内 volume 最大值作为日成交量近似
        with db_provider.get_lock():
            conn = db_provider.get_connection()

            # 计算每个合约在前 N 天的日均 volume
            avg_rows = conn.execute("""
                WITH daily_max AS (
                    SELECT code, DATE(timestamp) AS d, MAX(volume) AS day_vol
                    FROM market_quotes_history
                    WHERE code != 'US.QQQ'
                      AND DATE(timestamp) >= DATE(?) - INTERVAL 5 DAY
                      AND DATE(timestamp) < ?
                    GROUP BY code, DATE(timestamp)
                )
                SELECT code, AVG(day_vol) AS avg_vol, COUNT(*) AS day_count
                FROM daily_max
                GROUP BY code
            """, (analysis_date, analysis_date)).fetchall()

        avg_map: dict = {}
        for row in avg_rows:
            avg_map[row[0]] = row[1] or 1  # 避免除零

        results = []
        for row in current_rows:
            code = row[0]
            last_price = row[1] or 0.0
            cur_volume = row[2] or 0
            cur_oi = row[3] or 0
            cur_iv = row[4] or 0.0

            avg_vol = avg_map.get(code, 1.0)
            vol_ratio = cur_volume / avg_vol if avg_vol > 0 else 0.0

            if vol_ratio >= min_volume_ratio:
                parsed = parse_option_code(code)
                if parsed is None:
                    continue
                results.append({
                    "code": code,
                    "strike": parsed["strike"],
                    "type": parsed["type"],
                    "expiry": parsed["expiry"],
                    "currentVolume": cur_volume,
                    "avgVolume": round(avg_vol, 1),
                    "volumeRatio": round(vol_ratio, 2),
                    "lastPrice": round(last_price, 4),
                    "openInterest": cur_oi,
                    "iv": round(cur_iv, 4),
                })

        results.sort(key=lambda x: x["volumeRatio"], reverse=True)
        results = results[:limit]

        return {"spikes": results, "date": analysis_date}

    except Exception as e:
        logger.error(f"Volume spike query failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
