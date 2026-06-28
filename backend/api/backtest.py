# -*- coding: utf-8 -*-
"""
信号与策略回测 REST API — 信号准确率验证、策略绩效评估
挂载于 /api/backtest
"""
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Query, HTTPException

from backend.db.connection import db_provider

logger = logging.getLogger("backend.api.backtest")

router = APIRouter(prefix="/api/backtest", tags=["backtest"])


# ═══════════════════════════════════════════════════════════════
# 前向价格查找工具函数
# ═══════════════════════════════════════════════════════════════

def _lookup_forward_price(conn, ticker: str, signal_time: datetime, offset_minutes: int = 5) -> Optional[float]:
    """
    查找信号触发后 offset_minutes 分钟的 K_1M 收盘价。
    取 time_key 最接近 signal_time + offset_minutes 的那根 K 线 close 价格。
    返回 None 表示无可用价格数据。
    """
    target_time = signal_time + timedelta(minutes=offset_minutes)

    # 查找 >= target_time 的最早一根 1 分钟 K 线
    row = conn.execute("""
        SELECT time_key, close
        FROM kline_history
        WHERE code = ?
          AND ktype = 'K_1M'
          AND time_key >= ?
          AND time_key <= ?
        ORDER BY time_key ASC
        LIMIT 1
    """, (ticker, target_time, target_time + timedelta(minutes=10))).fetchone()

    if row:
        return row[1]

    # 宽松查找：在 target_time 前后各 2 分钟窗口内找最近的一根 K 线
    row = conn.execute("""
        SELECT time_key, close
        FROM kline_history
        WHERE code = ?
          AND ktype = 'K_1M'
          AND time_key >= ?
          AND time_key <= ?
        ORDER BY ABS(EPOCH(time_key - ?::TIMESTAMP))
        LIMIT 1
    """, (ticker, target_time - timedelta(minutes=2), target_time + timedelta(minutes=2), target_time)).fetchone()

    return row[1] if row else None


def _infer_signal_direction(signal_name: str, details_text: Optional[str]) -> Optional[str]:
    """
    从信号名称和 details JSON 推断信号的预测方向。
    返回 'UP' / 'DOWN' / None（无法推断）。
    """
    signal_upper = (signal_name or "").upper()

    # 通过信号名称推断
    up_signals = {"BULLISH", "BUY", "LONG", "CALL", "BREAKOUT", "MOMENTUM_UP",
                  "OFI_HIGH_BUY", "GAMMA_FLIP_UP", "GEX_POSITIVE", "TREND_UP"}
    down_signals = {"BEARISH", "SELL", "SHORT", "PUT", "BREAKDOWN", "MOMENTUM_DOWN",
                    "OFI_HIGH_SELL", "GAMMA_FLIP_DOWN", "GEX_NEGATIVE", "TREND_DOWN"}

    for kw in up_signals:
        if kw in signal_upper:
            return "UP"
    for kw in down_signals:
        if kw in signal_upper:
            return "DOWN"

    # 通过 VPIN 推断
    if "VPIN" in signal_upper:
        if "HIGH" in signal_upper or "WARN" in signal_upper or "DANGER" in signal_upper:
            return "DOWN"  # 高 VPIN 通常预示卖压
        if "LOW" in signal_upper:
            return "UP"

    # 通过 details JSON 推断
    if details_text:
        try:
            details = json.loads(details_text)
            direction = details.get("direction") or details.get("signal_direction")
            if direction:
                d = str(direction).upper()
                if d in ("UP", "BUY", "BULLISH", "LONG"):
                    return "UP"
                if d in ("DOWN", "SELL", "BEARISH", "SHORT"):
                    return "DOWN"
        except (json.JSONDecodeError, TypeError):
            pass

    return None


# ═══════════════════════════════════════════════════════════════
# REST 端点
# ═══════════════════════════════════════════════════════════════

@router.get("/signals")
async def get_signals(
    ticker: Optional[str] = Query("US.QQQ", description="标的代码"),
    signal_name: Optional[str] = Query(None, description="按信号名筛选"),
    start: Optional[str] = Query(None, description="开始时间 YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="结束时间 YYYY-MM-DD"),
):
    """
    返回信号历史记录，附带 5 分钟后前向价格验证。
    每条信号包含：timestamp、signalName、level、spotPrice、
    forwardPrice、correct（布尔）、priceChange。
    """
    try:
        conditions = []
        params = []

        conditions.append("ticker = ?")
        params.append(ticker or "US.QQQ")

        if signal_name:
            conditions.append("signal_name = ?")
            params.append(signal_name)

        if start:
            conditions.append("timestamp >= ?")
            params.append(start)
        if end:
            conditions.append("timestamp <= ?")
            params.append(end)

        where = "WHERE " + " AND ".join(conditions)

        with db_provider.get_lock():
            conn = db_provider.get_connection()
            rows = conn.execute(f"""
                SELECT timestamp, ticker, signal_name, signal_level,
                       spot_price, flip_point, ofi, obi, vpin, details
                FROM signal_history
                {where}
                ORDER BY timestamp DESC
                LIMIT 500
            """, params).fetchall()

        signals = []
        for row in rows:
            ts = row[0]
            ticker_val = row[1]
            sig_name = row[2]
            sig_level = row[3]
            spot = row[4]
            details_text = row[9]

            # 将 timestamp 转为 datetime（可能已是 datetime 对象或字符串）
            if isinstance(ts, str):
                try:
                    signal_time = datetime.fromisoformat(ts)
                except (ValueError, TypeError):
                    signal_time = datetime.now()
            else:
                signal_time = ts

            forward_price = _lookup_forward_price(conn, ticker_val, signal_time)

            direction = _infer_signal_direction(sig_name, details_text)

            correct = None
            price_change = None
            if forward_price is not None and spot and spot > 0:
                price_change = round(forward_price - spot, 4)
                if direction == "UP":
                    correct = forward_price > spot
                elif direction == "DOWN":
                    correct = forward_price < spot

            signals.append({
                "timestamp": ts.isoformat() if hasattr(ts, 'isoformat') else str(ts),
                "signalName": sig_name,
                "level": sig_level,
                "spotPrice": round(spot, 2) if spot else None,
                "forwardPrice": round(forward_price, 2) if forward_price else None,
                "correct": correct,
                "priceChange": price_change,
            })

        return {"signals": signals}

    except Exception as e:
        logger.error(f"Signals backtest failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/signal-accuracy")
async def get_signal_accuracy(
    ticker: Optional[str] = Query("US.QQQ", description="标的代码"),
    start: Optional[str] = Query(None, description="开始时间 YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="结束时间 YYYY-MM-DD"),
):
    """
    按信号类型汇总准确率。
    返回每种信号的：signalName、total、correct、accuracy。
    """
    try:
        conditions = ["ticker = ?"]
        params = [ticker or "US.QQQ"]

        if start:
            conditions.append("timestamp >= ?")
            params.append(start)
        if end:
            conditions.append("timestamp <= ?")
            params.append(end)

        where = "WHERE " + " AND ".join(conditions)

        with db_provider.get_lock():
            conn = db_provider.get_connection()
            rows = conn.execute(f"""
                SELECT signal_name, signal_level, spot_price, details, timestamp
                FROM signal_history
                {where}
                ORDER BY timestamp DESC
                LIMIT 1000
            """, params).fetchall()

        # 按 signal_name 分组统计
        from collections import defaultdict
        stats = defaultdict(lambda: {"total": 0, "correct": 0})

        for row in rows:
            sig_name = row[0]
            sig_level = row[1]
            spot = row[2]
            details_text = row[3]
            ts = row[4]

            if isinstance(ts, str):
                try:
                    signal_time = datetime.fromisoformat(ts)
                except (ValueError, TypeError):
                    signal_time = datetime.now()
            else:
                signal_time = ts

            direction = _infer_signal_direction(sig_name, details_text)
            if direction is None:
                # 尝试从 level 推断
                if sig_level and "WARN" in str(sig_level).upper():
                    direction = "DOWN"

            if direction is None:
                continue

            ticker_val = ticker or "US.QQQ"
            forward_price = _lookup_forward_price(conn, ticker_val, signal_time)

            stats[sig_name]["total"] += 1
            if forward_price is not None and spot and spot > 0:
                is_correct = (direction == "UP" and forward_price > spot) or \
                             (direction == "DOWN" and forward_price < spot)
                if is_correct:
                    stats[sig_name]["correct"] += 1

        accuracy_data = []
        for sig_name, data in sorted(stats.items()):
            total = data["total"]
            correct = data["correct"]
            acc = round(correct / total, 4) if total > 0 else 0.0
            accuracy_data.append({
                "signalName": sig_name,
                "total": total,
                "correct": correct,
                "accuracy": acc,
            })

        # 按准确率降序
        accuracy_data.sort(key=lambda x: x["accuracy"], reverse=True)

        return {"accuracy": accuracy_data}

    except Exception as e:
        logger.error(f"Signal accuracy failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/strategies")
async def get_strategies(
    ticker: Optional[str] = Query("US.QQQ", description="标的代码"),
    start: Optional[str] = Query(None, description="开始时间 YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="结束时间 YYYY-MM-DD"),
):
    """
    返回策略推荐历史，附带前向价格验证。
    对于 BUY 动作：正确 = 价格上涨；对于 SELL：正确 = 价格下跌。
    """
    try:
        conditions = ["ticker = ?"]
        params = [ticker or "US.QQQ"]

        if start:
            conditions.append("timestamp >= ?")
            params.append(start)
        if end:
            conditions.append("timestamp <= ?")
            params.append(end)

        where = "WHERE " + " AND ".join(conditions)

        with db_provider.get_lock():
            conn = db_provider.get_connection()
            rows = conn.execute(f"""
                SELECT timestamp, ticker, strategy_name, action,
                       confidence, spot_price, details
                FROM strategy_history
                {where}
                ORDER BY timestamp DESC
                LIMIT 500
            """, params).fetchall()

        strategies = []
        for row in rows:
            ts = row[0]
            ticker_val = row[1]
            strat_name = row[2]
            action = (row[3] or "").upper()
            confidence = row[4]
            spot = row[5]

            if isinstance(ts, str):
                try:
                    sig_time = datetime.fromisoformat(ts)
                except (ValueError, TypeError):
                    sig_time = datetime.now()
            else:
                sig_time = ts

            forward_price = _lookup_forward_price(conn, ticker_val, sig_time)

            correct = None
            price_change = None
            if forward_price is not None and spot and spot > 0:
                price_change = round(forward_price - spot, 4)
                if action == "BUY":
                    correct = forward_price > spot
                elif action == "SELL":
                    correct = forward_price < spot
                # HOLD 不判断方向正确性

            strategies.append({
                "timestamp": ts.isoformat() if hasattr(ts, 'isoformat') else str(ts),
                "strategyName": strat_name,
                "action": action,
                "confidence": round(confidence, 4) if confidence else None,
                "spotPrice": round(spot, 2) if spot else None,
                "forwardPrice": round(forward_price, 2) if forward_price else None,
                "correct": correct,
                "priceChange": price_change,
            })

        return {"strategies": strategies}

    except Exception as e:
        logger.error(f"Strategies backtest failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
