# -*- coding: utf-8 -*-
"""
FIFO 交易配对器 — 将当日同一合约的成交按时间顺序匹配为开→平回合。

输入: deal_history 查询结果列表 [(deal_id, time, code, direction, qty, price, acc_id), ...]
输出: {"pairs": [...], "unmatched": [...]}

策略组合单（strategy_type 非空）原样保留不拆分。
"""

from typing import List, Tuple, Dict, Any, Optional
from datetime import datetime
from collections import deque


def pair_trades(
    deals: List[Tuple],
    strategy_deals: Optional[List[Tuple]] = None
) -> Dict[str, Any]:
    """
    对当日成交执行 FIFO 配对，将同一合约的 BUY/SELL 匹配为完整回合。

    :param deals: 非策略单成交列表，每项为 (deal_id, time, code, direction, qty, price, acc_id)
    :param strategy_deals: 策略组合单列表（strangle/iron_condor 等），原样保留
    :return: {"pairs": [...], "unmatched": [...], "strategies": [...]}
    """
    strategy_deals = strategy_deals or []

    # 1. 按合约分组，组内按时间排序
    groups: Dict[str, List[dict]] = {}
    for deal in deals:
        deal_id, deal_time, code, direction, qty, price, acc_id = deal
        qty = int(qty)
        price = float(price)

        if code not in groups:
            groups[code] = []
        groups[code].append({
            "deal_id": deal_id,
            "time": _ensure_datetime(deal_time),
            "direction": direction.upper(),
            "qty": qty,
            "price": price,
            "acc_id": acc_id
        })

    pairs = []
    unmatched = []

    for code, trades in groups.items():
        trades.sort(key=lambda t: t["time"])

        # 分离为单张队列（每张合约 = 1 qty），保持 FIFO
        long_queue: deque[dict] = deque()   # BUY 开的多头仓
        short_queue: deque[dict] = deque()  # SELL 开的空头仓

        for trade in trades:
            direction = trade["direction"]
            qty = trade["qty"]

            for _ in range(qty):  # 若 qty > 1，拆分为多个独立仓位
                if direction in ("BUY", "BUY_BACK"):
                    if short_queue:
                        open_trade = short_queue.popleft()
                        pairs.append(_make_pair(code, open_trade, trade, is_long=False))
                    else:
                        long_queue.append(trade)

                elif direction == "SELL":
                    if long_queue:
                        open_trade = long_queue.popleft()
                        pairs.append(_make_pair(code, open_trade, trade, is_long=True))
                    else:
                        short_queue.append(trade)

        # 剩余未平仓
        for t in long_queue:
            unmatched.append(_make_unmatched(code, t, is_long=True))
        for t in short_queue:
            unmatched.append(_make_unmatched(code, t, is_long=False))

    # 按开仓时间排序 pairs
    pairs.sort(key=lambda p: p["open_time"])

    # 策略单原样附加
    strategies = []
    for s in strategy_deals:
        deal_id, deal_time, code, direction, qty, price, acc_id = s
        strategies.append({
            "code": code,
            "direction": direction.upper(),
            "qty": int(qty),
            "price": float(price),
            "time": _ensure_datetime(deal_time).isoformat() if deal_time else None,
            "deal_id": deal_id
        })

    return {
        "pairs": pairs,
        "unmatched": unmatched,
        "strategies": strategies
    }


def _ensure_datetime(val) -> datetime:
    """将各类时间输入统一转为 datetime"""
    if isinstance(val, datetime):
        return val
    if hasattr(val, "to_pydatetime"):
        return val.to_pydatetime()
    if hasattr(val, "strftime"):
        return val
    return datetime.fromisoformat(str(val))


def _make_pair(code: str, open_trade: dict, close_trade: dict, is_long: bool) -> dict:
    open_time = _ensure_datetime(open_trade["time"])
    close_time = _ensure_datetime(close_trade["time"])
    pnl = _calc_pnl(open_trade["price"], close_trade["price"], is_long)

    return {
        "code": code,
        "is_long": is_long,
        "open_deal_id": open_trade["deal_id"],
        "close_deal_id": close_trade["deal_id"],
        "open_time": open_time.isoformat(),
        "close_time": close_time.isoformat(),
        "open_price": open_trade["price"],
        "close_price": close_trade["price"],
        "pnl": round(pnl, 2),
        "pnl_pct": round(pnl / abs(open_trade["price"]) * 100, 1) if open_trade["price"] else 0.0,
        "acc_id": open_trade.get("acc_id", "")
    }


def _make_unmatched(code: str, trade: dict, is_long: bool) -> dict:
    t = _ensure_datetime(trade["time"])
    return {
        "code": code,
        "is_long": is_long,
        "open_deal_id": trade["deal_id"],
        "close_deal_id": None,
        "open_time": t.isoformat(),
        "close_time": None,
        "open_price": trade["price"],
        "close_price": None,
        "pnl": None,
        "pnl_pct": None,
        "acc_id": trade.get("acc_id", "")
    }


def _calc_pnl(open_price: float, close_price: float, is_long: bool) -> float:
    """
    单张期权盈亏。is_long=True 表示做多（BUY开→SELL平），is_long=False 表示做空（SELL开→BUY平）。
    每张合约乘数 100 股。
    """
    if is_long:
        return (close_price - open_price) * 100.0
    else:
        return (open_price - close_price) * 100.0
