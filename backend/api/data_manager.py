# -*- coding: utf-8 -*-
"""
Data Manager REST API — DB 管理、数据浏览、历史 K线/期权链拉取
挂载于 /api/db 和 /api/futu
"""
import asyncio
import json
import logging
import uuid
from datetime import datetime, date
from typing import Optional

from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel, Field

from backend.db.connection import db_provider
from backend.config import settings

logger = logging.getLogger("backend.api.data_manager")

router = APIRouter(prefix="/api", tags=["data-manager"])

# ── 允许查询的表名白名单，防止 SQL 注入 ──
ALLOWED_TABLES = {
    "market_quotes_history", "micro_metrics_history", "gex_profiles",
    "position_inventory", "trade_reviews", "ticker_history",
    "deal_history", "order_history", "orderbook_snapshots",
    "signal_history", "strategy_history", "kline_history",
}

# ── 每张表的保留天数，用于前端展示 ──
RETENTION_DAYS = {
    "ticker_history": getattr(settings, 'DATA_RETENTION_TICKER_DAYS', 90),
    "market_quotes_history": getattr(settings, 'DATA_RETENTION_QUOTES_DAYS', 365),
    "micro_metrics_history": getattr(settings, 'DATA_RETENTION_METRICS_DAYS', 365),
    "gex_profiles": getattr(settings, 'DATA_RETENTION_GEX_DAYS', 365),
    "orderbook_snapshots": getattr(settings, 'DATA_RETENTION_ORDERBOOK_DAYS', 90),
    "signal_history": getattr(settings, 'DATA_RETENTION_SIGNALS_DAYS', 365),
    "strategy_history": getattr(settings, 'DATA_RETENTION_STRATEGY_DAYS', 365),
}


# ═══════════════════════════════════════════════════════════════════
# Request / Response Models
# ═══════════════════════════════════════════════════════════════════

class FetchKlineRequest(BaseModel):
    code: str = Field(default="US.QQQ", description="标的代码")
    start: str = Field(default="", description="开始日期 YYYY-MM-DD")
    end: str = Field(default="", description="结束日期 YYYY-MM-DD")
    ktype: str = Field(default="K_1M", description="K线周期: K_1M/K_5M/K_15M/K_30M/K_60M/K_DAY")
    session: str = Field(default="RTH", description="交易时段: RTH/ETH/ALL")
    max_count: int = Field(default=1000, ge=100, le=1000, description="单页最大条数")


class FetchOptionChainRequest(BaseModel):
    code: str = Field(default="US.QQQ", description="正股标的代码")


# ── 异步任务存储（简单内存字典） ──
_kline_tasks: dict = {}


# ═══════════════════════════════════════════════════════════════════
# DB 管理 API
# ═══════════════════════════════════════════════════════════════════

@router.get("/db/tables")
async def get_table_stats():
    """返回所有表的统计信息"""
    result = []
    with db_provider.get_lock():
        conn = db_provider.get_connection()
        for table_name in sorted(ALLOWED_TABLES):
            try:
                # 行数
                cnt_row = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
                row_count = cnt_row[0] if cnt_row else 0

                # 列清单
                cols = conn.execute(
                    "SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_name = ? ORDER BY ordinal_position",
                    (table_name,)
                ).fetchall()
                columns = [{"name": c[0], "type": c[1]} for c in cols]

                # 时间范围（查找 timestamp/time 列）
                ts_col = _guess_timestamp_col(columns)
                earliest_ts = None
                latest_ts = None
                if ts_col and row_count > 0:
                    ts_row = conn.execute(
                        f"SELECT MIN({ts_col}), MAX({ts_col}) FROM {table_name}"
                    ).fetchone()
                    if ts_row:
                        earliest_ts = str(ts_row[0]) if ts_row[0] else None
                        latest_ts = str(ts_row[1]) if ts_row[1] else None

                result.append({
                    "name": table_name,
                    "rowCount": row_count,
                    "earliestTs": earliest_ts,
                    "latestTs": latest_ts,
                    "retentionDays": RETENTION_DAYS.get(table_name, None),
                    "columns": columns,
                })
            except Exception as e:
                logger.warning(f"[API] 读取表 {table_name} 统计失败: {e}")
                result.append({
                    "name": table_name, "rowCount": 0,
                    "earliestTs": None, "latestTs": None,
                    "retentionDays": RETENTION_DAYS.get(table_name, None),
                    "columns": [], "error": str(e),
                })
    return {"tables": result}


@router.get("/db/tables/{table_name}")
async def get_table_schema(table_name: str):
    """返回指定表的 schema"""
    if table_name not in ALLOWED_TABLES:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found or not allowed.")
    with db_provider.get_lock():
        conn = db_provider.get_connection()
        cols = conn.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = ? ORDER BY ordinal_position",
            (table_name,)
        ).fetchall()
        return {
            "name": table_name,
            "columns": [{"name": c[0], "type": c[1]} for c in cols],
        }


@router.get("/db/tables/{table_name}/data")
async def get_table_data(
    table_name: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    code: Optional[str] = Query(default=None),
    ticker: Optional[str] = Query(default=None),
    start: Optional[str] = Query(default=None),
    end: Optional[str] = Query(default=None),
    order: str = Query(default="desc"),
):
    """分页查询表数据"""
    if table_name not in ALLOWED_TABLES:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found or not allowed.")

    columns = _get_table_columns(table_name)
    ts_col = _guess_timestamp_col(columns)

    # 构建 WHERE 条件
    conditions = []
    params = []

    if code and _has_column(columns, "code"):
        conditions.append("code = ?")
        params.append(code)

    if ticker and _has_column(columns, "ticker"):
        conditions.append("ticker = ?")
        params.append(ticker)

    if start and ts_col:
        conditions.append(f"{ts_col} >= ?")
        params.append(start)
    if end and ts_col:
        conditions.append(f"{ts_col} <= ?")
        params.append(end)

    where_clause = ""
    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)

    order_dir = "DESC" if order.lower() == "desc" else "ASC"
    order_clause = f"ORDER BY {ts_col} {order_dir}" if ts_col else ""

    with db_provider.get_lock():
        conn = db_provider.get_connection()

        # 总数
        total_row = conn.execute(f"SELECT COUNT(*) FROM {table_name} {where_clause}", params).fetchone()
        total_count = total_row[0] if total_row else 0

        # 数据页
        sql = f"SELECT * FROM {table_name} {where_clause} {order_clause} LIMIT ? OFFSET ?"
        rows = conn.execute(sql, params + [limit, offset]).fetchall()
        col_names = [c["name"] for c in columns]

        result_rows = []
        for row in rows:
            d = {}
            for i, col_name in enumerate(col_names):
                val = row[i]
                # 将 datetime / date 转为字符串，确保 JSON 可序列化
                if isinstance(val, (datetime, date)):
                    val = str(val)
                d[col_name] = val
            result_rows.append(d)

    return {
        "table": table_name,
        "rows": result_rows,
        "totalCount": total_count,
        "limit": limit,
        "offset": offset,
        "columns": col_names,
    }


@router.get("/db/stats")
async def get_db_stats():
    """数据库整体统计"""
    total_rows = 0
    table_counts = {}
    with db_provider.get_lock():
        conn = db_provider.get_connection()
        for t in sorted(ALLOWED_TABLES):
            try:
                cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                table_counts[t] = cnt
                total_rows += cnt
            except Exception:
                table_counts[t] = 0

    import os
    db_path = os.path.join(os.path.dirname(__file__), "..", "db", "storage.db")
    db_size_mb = round(os.path.getsize(os.path.abspath(db_path)) / (1024 * 1024), 2) if os.path.exists(db_path) else 0

    return {
        "totalRows": total_rows,
        "totalTables": len(ALLOWED_TABLES),
        "dbSizeMb": db_size_mb,
        "tableCounts": table_counts,
    }


# ═══════════════════════════════════════════════════════════════════
# Futu 历史数据拉取 API
#
# 注意：Futu 查询类 API (request_history_kline, get_option_chain,
# get_market_snapshot, get_history_kl_quota) 无需依赖 futu_manager
# 的长连接。每次请求独立创建 OpenQuoteContext，用完即关闭——
# 这与 test3.py 的模式一致。
# ═══════════════════════════════════════════════════════════════════

FUTU_HOST = getattr(settings, 'FUTU_HOST', '127.0.0.1')
FUTU_PORT = getattr(settings, 'FUTU_PORT', 11111)


def _with_quote_ctx(func):
    """
    同步包装器：创建独立的 OpenQuoteContext，执行查询，关闭连接。
    用于单次查询类 API（不需要长连接订阅）。
    """
    from futu import OpenQuoteContext
    ctx = OpenQuoteContext(host=FUTU_HOST, port=FUTU_PORT)
    try:
        return func(ctx)
    finally:
        ctx.close()


@router.get("/futu/kl_quota")
async def get_kline_quota():
    """查询当前 K 线 API 剩余配额（独立连接，不依赖 futu_manager）"""
    def _do(ctx):
        ret, data = ctx.get_history_kl_quota(get_detail=True)
        if ret == 0 and data is not None:
            return {
                "connected": True,
                "quota": {
                    "used": int(data.get("used", 0)) if hasattr(data, 'get') else 0,
                    "total": int(data.get("total", 0)) if hasattr(data, 'get') else 0,
                    "remain": int(data.get("remain", 0)) if hasattr(data, 'get') else 0,
                }
            }
        return {"connected": True, "quota": None, "message": str(data)}

    try:
        return await asyncio.to_thread(_with_quote_ctx, _do)
    except Exception as e:
        return {"connected": False, "quota": None, "error": str(e)}


@router.post("/futu/fetch_kline")
async def fetch_kline(req: FetchKlineRequest):
    """触发异步拉取历史 K 线并入库（独立连接）"""
    from futu import KLType, AuType, RET_OK

    ktype_map = {
        "K_1M": KLType.K_1M, "K_5M": KLType.K_5M, "K_15M": KLType.K_15M,
        "K_30M": KLType.K_30M, "K_60M": KLType.K_60M, "K_DAY": KLType.K_DAY,
    }
    ktype = ktype_map.get(req.ktype, KLType.K_1M)

    session_map = {
        "RTH": 0,   # Session.NONE / regular only
        "ETH": 1,   # extended hours
        "ALL": 2,
    }
    session_val = session_map.get(req.session, 0)

    task_id = f"kline-{uuid.uuid4().hex[:8]}"
    _kline_tasks[task_id] = {
        "taskId": task_id,
        "status": "PENDING",
        "code": req.code,
        "start": req.start,
        "end": req.end,
        "ktype": req.ktype,
        "totalFetched": 0,
        "message": "任务已创建，等待执行...",
    }

    async def _do_fetch():
        task = _kline_tasks[task_id]
        ctx = None
        try:
            task["status"] = "RUNNING"
            task["message"] = "正在连接 Futu OpenD 并拉取历史K线..."

            from futu import OpenQuoteContext
            ctx = OpenQuoteContext(host=FUTU_HOST, port=FUTU_PORT)

            total_fetched = 0
            page_req_key = None

            while True:
                ret, data, page_key = await asyncio.to_thread(
                    ctx.request_history_kline,
                    code=req.code,
                    start=req.start if req.start else None,
                    end=req.end if req.end else None,
                    ktype=ktype,
                    autype=AuType.QFQ,
                    max_count=req.max_count,
                    page_req_key=page_req_key,
                )

                if ret != RET_OK:
                    task["status"] = "FAILED"
                    task["message"] = f"Futu API 返回错误: {data}"
                    return

                if data is None or data.empty:
                    break

                # 将 K 线数据写入 DuckDB（存入专用的 kline 表而非 market_quotes_history）
                batch_count = 0
                with db_provider.get_lock():
                    conn = db_provider.get_connection()
                    # 自建 kline_history 表（如不存在）
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS kline_history (
                            time_key TIMESTAMP,
                            code VARCHAR(32),
                            ktype VARCHAR(8),
                            open DOUBLE,
                            high DOUBLE,
                            low DOUBLE,
                            close DOUBLE,
                            volume BIGINT,
                            turnover DOUBLE,
                            PRIMARY KEY (time_key, code, ktype)
                        );
                    """)
                    for _, row in data.iterrows():
                        try:
                            conn.execute("""
                                INSERT OR REPLACE INTO kline_history
                                (time_key, code, ktype, open, high, low, close, volume, turnover)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (
                                str(row.get("time_key", "")),
                                str(row.get("code", req.code)),
                                req.ktype,
                                float(row.get("open", 0.0)),
                                float(row.get("high", 0.0)),
                                float(row.get("low", 0.0)),
                                float(row.get("close", 0.0)),
                                int(row.get("volume", 0)),
                                float(row.get("turnover", 0.0)),
                            ))
                            batch_count += 1
                        except Exception:
                            pass

                total_fetched += batch_count
                task["totalFetched"] = total_fetched
                task["message"] = f"拉取中...已入库 {total_fetched} 条"

                page_req_key = page_key
                if not page_req_key or len(data) < req.max_count:
                    break

            task["status"] = "SUCCESS"
            task["message"] = f"完成！共拉取并入库 {total_fetched} 条 {req.ktype} K 线数据。"

        except Exception as e:
            task["status"] = "FAILED"
            task["message"] = f"拉取异常: {str(e)}"
            logger.error(f"[API] K线拉取任务 {task_id} 失败: {e}")
        finally:
            if ctx is not None:
                try:
                    ctx.close()
                except Exception:
                    pass

    asyncio.create_task(_do_fetch())
    return _kline_tasks[task_id]


@router.get("/futu/fetch_kline/status/{task_id}")
async def get_kline_fetch_status(task_id: str):
    """查询 K 线拉取任务进度"""
    task = _kline_tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"任务 {task_id} 未找到")
    return task


@router.post("/futu/fetch_option_chain")
async def fetch_option_chain(req: FetchOptionChainRequest):
    """拉取期权链 + 市场快照并入库（独立连接）"""
    from futu import RET_OK

    def _do(ctx):
        # Step 1: 获取期权链
        ret_chain, chain_df = ctx.get_option_chain(
            code=req.code,
            start=datetime.now().strftime("%Y-%m-%d"),
            end=datetime.now().strftime("%Y-%m-%d"),
        )

        if ret_chain != RET_OK or chain_df is None or chain_df.empty:
            return {"success": False, "message": f"期权链拉取失败或无数据: {chain_df}", "contracts": 0}

        contracts = chain_df["code"].tolist()[:400]

        # Step 2: 获取市场快照（OI, IV, Greeks）
        inserted = 0
        for i in range(0, len(contracts), 400):
            batch = contracts[i:i + 400]
            ret_snap, snap_df = ctx.get_market_snapshot(batch)
            if ret_snap != RET_OK or snap_df is None or snap_df.empty:
                continue

            with db_provider.get_lock():
                conn = db_provider.get_connection()
                for _, row in snap_df.iterrows():
                    try:
                        conn.execute("""
                            INSERT OR REPLACE INTO market_quotes_history
                            (timestamp, code, last_price, volume, open_interest,
                             iv, delta, gamma, vega, theta)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            str(row.get("update_time", datetime.now())),
                            str(row.get("code", "")),
                            float(row.get("last_price", 0.0)),
                            int(row.get("volume", 0)),
                            int(row.get("open_interest", 0)),
                            float(row.get("implied_volatility", 0.0)),
                            float(row.get("delta", 0.0)),
                            float(row.get("gamma", 0.0)),
                            float(row.get("vega", 0.0)),
                            float(row.get("theta", 0.0)),
                        ))
                        inserted += 1
                    except Exception:
                        pass

        return {"success": True, "message": "期权链快照完成", "contracts": len(contracts), "inserted": inserted}

    try:
        result = await asyncio.to_thread(_with_quote_ctx, _do)
        return result
    except Exception as e:
        logger.error(f"[API] 期权链快照拉取失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/db/cleanup")
async def trigger_cleanup():
    """手动触发数据保留清理"""
    try:
        deleted = db_provider.run_data_retention_cleanup()
        return {"success": True, "deletedRows": deleted}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ═══════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════

def _guess_timestamp_col(columns: list) -> Optional[str]:
    """从列清单中猜测时间戳列名"""
    for c in columns:
        name = c["name"].lower()
        if name in ("timestamp", "time", "updated_time", "create_time"):
            return c["name"]
    return None


def _has_column(columns: list, target: str) -> bool:
    return any(c["name"].lower() == target.lower() for c in columns)


def _get_table_columns(table_name: str) -> list:
    """获取表的列清单（带缓存效果，每次查询）"""
    try:
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            cols = conn.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_name = ? ORDER BY ordinal_position",
                (table_name,)
            ).fetchall()
            return [{"name": c[0], "type": c[1]} for c in cols]
    except Exception:
        return []
