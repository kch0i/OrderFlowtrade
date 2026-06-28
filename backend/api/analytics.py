# -*- coding: utf-8 -*-
"""
交易绩效分析 REST API — P&L 汇总、时间序列、成交记录、订单质量
挂载于 /api/analytics
"""
import logging
from datetime import datetime, date, timedelta
from typing import Optional, List

from fastapi import APIRouter, Query, HTTPException

from backend.db.connection import db_provider
from backend.math_engines.trade_pairer import pair_trades

logger = logging.getLogger("backend.api.analytics")

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


# ═══════════════════════════════════════════════════════════════
# P&L 计算工具函数
# ═══════════════════════════════════════════════════════════════

def _fetch_deals(start: Optional[str] = None, end: Optional[str] = None,
                 code: Optional[str] = None, acc_id: Optional[str] = None) -> list:
    """从 deal_history 查询成交记录"""
    conditions = []
    params = []

    if start:
        conditions.append("time >= ?")
        params.append(start)
    if end:
        conditions.append("time <= ?")
        params.append(end)
    if code:
        conditions.append("code = ?")
        params.append(code)
    if acc_id:
        conditions.append("acc_id = ?")
        params.append(acc_id)

    where = "WHERE " + " AND ".join(conditions) if conditions else ""
    query = f"""
        SELECT deal_id, time, code, direction, qty, price, acc_id
        FROM deal_history
        {where}
        ORDER BY time ASC
    """

    with db_provider.get_lock():
        conn = db_provider.get_connection()
        rows = conn.execute(query, params).fetchall()
    return rows


def _compute_pnl_stats(pairs: list) -> dict:
    """从已配对交易计算统计指标"""
    if not pairs:
        return {
            "totalPnl": 0.0,
            "winRate": 0.0,
            "profitFactor": 0.0,
            "maxDrawdown": 0.0,
            "sharpeRatio": 0.0,
            "totalTrades": 0,
            "winningTrades": 0,
            "losingTrades": 0,
            "avgWin": 0.0,
            "avgLoss": 0.0,
        }

    pnls = [p["pnl"] for p in pairs if p["pnl"] is not None]
    if not pnls:
        return {
            "totalPnl": 0.0, "winRate": 0.0, "profitFactor": 0.0,
            "maxDrawdown": 0.0, "sharpeRatio": 0.0,
            "totalTrades": len(pairs), "winningTrades": 0,
            "losingTrades": 0, "avgWin": 0.0, "avgLoss": 0.0,
        }

    total_pnl = sum(pnls)
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    win_count = len(wins)
    loss_count = len(losses)
    win_rate = win_count / len(pnls) if pnls else 0.0

    avg_win = sum(wins) / win_count if wins else 0.0
    avg_loss = sum(losses) / loss_count if losses else 0.0

    gross_profit = sum(wins) if wins else 0.0
    gross_loss = abs(sum(losses)) if losses else 0.0
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0.0

    # 最大回撤（基于累计 P&L）
    cumulative = 0.0
    peak = 0.0
    max_drawdown = 0.0
    for pnl in pnls:
        cumulative += pnl
        if cumulative > peak:
            peak = cumulative
        drawdown = cumulative - peak
        if drawdown < max_drawdown:
            max_drawdown = drawdown

    # 简化夏普比率（基于单笔 P&L 序列）
    if len(pnls) > 1:
        mean_pnl = total_pnl / len(pnls)
        variance = sum((p - mean_pnl) ** 2 for p in pnls) / (len(pnls) - 1)
        std_pnl = variance ** 0.5
        sharpe = (mean_pnl / std_pnl) if std_pnl > 0 else 0.0
    else:
        sharpe = 0.0

    return {
        "totalPnl": round(total_pnl, 2),
        "winRate": round(win_rate, 4),
        "profitFactor": round(profit_factor, 2),
        "maxDrawdown": round(max_drawdown, 2),
        "sharpeRatio": round(sharpe, 2),
        "totalTrades": len(pairs),
        "winningTrades": win_count,
        "losingTrades": loss_count,
        "avgWin": round(avg_win, 2),
        "avgLoss": round(avg_loss, 2),
    }


def _build_pnl_timeseries(pairs: list, granularity: str = "daily") -> list:
    """从配对交易生成 P&L 时间序列"""
    if not pairs:
        return []

    # 按时间排序
    sorted_pairs = sorted(pairs, key=lambda p: p["close_time"] if p["close_time"] else p["open_time"])

    if granularity == "hourly":
        fmt = "%Y-%m-%dT%H:00:00"
        key_fn = lambda p: p["close_time"][:13] + ":00:00" if p["close_time"] else p["open_time"][:13] + ":00:00"
    else:  # daily
        fmt = "%Y-%m-%d"
        key_fn = lambda p: p["close_time"][:10] if p["close_time"] else p["open_time"][:10]

    from collections import defaultdict
    buckets = defaultdict(lambda: {"pnl": 0.0, "trades": 0})

    for pair in sorted_pairs:
        if pair["pnl"] is not None:
            key = key_fn(pair)
            buckets[key]["pnl"] += pair["pnl"]
            buckets[key]["trades"] += 1

    points = []
    cumulative = 0.0
    for key in sorted(buckets.keys()):
        cumulative += buckets[key]["pnl"]
        points.append({
            "date": key,
            "dailyPnl": round(buckets[key]["pnl"], 2),
            "cumulativePnl": round(cumulative, 2),
            "tradeCount": buckets[key]["trades"],
        })

    return points


def _filter_pairs(pairs: list, code: Optional[str] = None,
                  direction: Optional[str] = None) -> list:
    """按标的和方向筛选配对交易"""
    result = pairs
    if code:
        result = [p for p in result if p["code"] == code]
    if direction:
        d = direction.upper()
        if d == "LONG":
            result = [p for p in result if p.get("is_long")]
        elif d == "SHORT":
            result = [p for p in result if not p.get("is_long")]
    return result


# ═══════════════════════════════════════════════════════════════
# REST 端点
# ═══════════════════════════════════════════════════════════════

@router.get("/pnl/summary")
async def get_pnl_summary(
    start: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
    code: Optional[str] = Query(None, description="标的筛选"),
):
    """
    P&L 汇总统计：总盈亏、胜率、盈亏比、最大回撤、夏普比率。
    基于 deal_history 成交记录做 FIFO 配对后计算。
    """
    try:
        deals = _fetch_deals(start=start, end=end, code=code)
        if not deals:
            return _compute_pnl_stats([])

        result = pair_trades(deals)
        pairs = result["pairs"]
        return _compute_pnl_stats(pairs)

    except Exception as e:
        logger.error(f"P&L summary failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/pnl/timeseries")
async def get_pnl_timeseries(
    start: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
    code: Optional[str] = Query(None, description="标的筛选"),
    granularity: str = Query("daily", description="粒度: daily 或 hourly"),
):
    """
    P&L 时间序列：每日/每小时累计盈亏曲线数据。
    """
    try:
        deals = _fetch_deals(start=start, end=end, code=code)
        if not deals:
            return {"points": []}

        result = pair_trades(deals)
        pairs = result["pairs"]
        points = _build_pnl_timeseries(pairs, granularity=granularity)
        return {"points": points}

    except Exception as e:
        logger.error(f"P&L timeseries failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/trades")
async def get_trades(
    start: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
    code: Optional[str] = Query(None, description="标的筛选"),
    direction: Optional[str] = Query(None, description="方向: LONG / SHORT"),
    limit: int = Query(50, ge=1, le=200, description="每页条数"),
    offset: int = Query(0, ge=0, description="偏移量"),
):
    """
    已配对成交记录列表（分页），每行为一个完整的开→平回合。
    """
    try:
        deals = _fetch_deals(start=start, end=end, code=code)
        if not deals:
            return {"trades": [], "totalCount": 0, "limit": limit, "offset": offset}

        result = pair_trades(deals)
        all_pairs = result["pairs"]
        filtered = _filter_pairs(all_pairs, code=None, direction=direction)

        # 按平仓时间降序
        filtered.sort(key=lambda p: p["close_time"] or "", reverse=True)

        total_count = len(filtered)
        page = filtered[offset:offset + limit]

        trades = []
        for p in page:
            open_t = p.get("open_time", "")
            close_t = p.get("close_time", "")
            holding_minutes = None
            if open_t and close_t:
                try:
                    ot = datetime.fromisoformat(open_t)
                    ct = datetime.fromisoformat(close_t)
                    holding_minutes = round((ct - ot).total_seconds() / 60, 1)
                except (ValueError, TypeError):
                    pass

            trades.append({
                "code": p.get("code", ""),
                "direction": "LONG" if p.get("is_long") else "SHORT",
                "openTime": open_t,
                "closeTime": close_t,
                "openPrice": p.get("open_price"),
                "closePrice": p.get("close_price"),
                "pnl": p.get("pnl"),
                "pnlPct": p.get("pnl_pct"),
                "holdingMinutes": holding_minutes,
            })

        return {
            "trades": trades,
            "totalCount": total_count,
            "limit": limit,
            "offset": offset,
        }

    except Exception as e:
        logger.error(f"Trade list failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/orders/quality")
async def get_order_quality(
    start: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
):
    """
    订单质量分析：总订单数、成交率、部分成交率、撤单率。
    基于 order_history 表。
    """
    try:
        conditions = []
        params = []

        if start:
            conditions.append("time >= ?")
            params.append(start)
        if end:
            conditions.append("time <= ?")
            params.append(end)

        where = "WHERE " + " AND ".join(conditions) if conditions else ""

        with db_provider.get_lock():
            conn = db_provider.get_connection()

            # 总订单数
            total_q = f"SELECT COUNT(*) FROM order_history {where}"
            total_orders = conn.execute(total_q, params).fetchone()[0]

            # 按状态统计
            status_q = f"""
                SELECT order_status, COUNT(*) as cnt
                FROM order_history {where}
                GROUP BY order_status
            """
            status_rows = conn.execute(status_q, params).fetchall()

        status_counts = {row[0]: row[1] for row in status_rows}

        filled = status_counts.get("FILLED_ALL", status_counts.get("FILLED", 0))
        partial = status_counts.get("PARTIALLY_FILLED", 0)
        cancelled = status_counts.get("CANCELLED_ALL", status_counts.get("CANCELLED", 0))
        submitted = status_counts.get("SUBMITTED", 0)

        fill_rate = filled / total_orders if total_orders > 0 else 0.0

        # 平均成交比例
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            avg_q = f"""
                SELECT AVG(CAST(dealt_qty AS DOUBLE) / NULLIF(CAST(qty AS DOUBLE), 0))
                FROM order_history {where}
                WHERE qty > 0
            """
            avg_row = conn.execute(avg_q, params).fetchone()
            avg_fill_pct = avg_row[0] if avg_row[0] is not None else 0.0

        return {
            "totalOrders": total_orders,
            "filledOrders": filled,
            "partialOrders": partial,
            "cancelledOrders": cancelled,
            "submittedOrders": submitted,
            "fillRate": round(fill_rate, 4),
            "avgFillPct": round(avg_fill_pct, 4) if avg_fill_pct else 0.0,
        }

    except Exception as e:
        logger.error(f"Order quality failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/pnl/by-ticker")
async def get_pnl_by_ticker(
    start: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
):
    """
    按标的盈亏分布（用于饼图）。
    """
    try:
        deals = _fetch_deals(start=start, end=end)
        if not deals:
            return {"breakdown": []}

        result = pair_trades(deals)
        pairs = result["pairs"]

        # 按 code 汇总
        from collections import defaultdict
        by_code = defaultdict(lambda: {"pnl": 0.0, "trades": 0})

        for p in pairs:
            if p["pnl"] is not None:
                code = p["code"]
                by_code[code]["pnl"] += p["pnl"]
                by_code[code]["trades"] += 1

        breakdown = sorted(
            [{"code": k, "pnl": round(v["pnl"], 2), "trades": v["trades"]}
             for k, v in by_code.items()],
            key=lambda x: x["pnl"], reverse=True
        )

        return {"breakdown": breakdown}

    except Exception as e:
        logger.error(f"P&L by ticker failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
