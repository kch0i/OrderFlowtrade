# -*- coding: utf-8 -*-
"""
AI 复盘数据 REST API — 复盘列表、详情、心理偏差趋势
挂载于 /api/reviews
"""
import json
import logging
from typing import Optional

from fastapi import APIRouter, Query, HTTPException

from backend.db.connection import db_provider

logger = logging.getLogger("backend.api.reviews")

router = APIRouter(prefix="/api/reviews", tags=["reviews"])


def _parse_psych_biases(raw: Optional[str]) -> dict:
    """将 psych_biases JSON 字符串解析为 dict，失败时返回空 dict"""
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}


@router.get("/list")
async def list_reviews(
    grade: Optional[str] = Query(None, description="按评级筛选, 如 A+, B-, C"),
    start: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
):
    """
    返回复盘列表，按日期降序排列。
    支持按评级和日期范围筛选。
    """
    try:
        conditions = []
        params = []

        if grade:
            conditions.append("grade = ?")
            params.append(grade)
        if start:
            conditions.append("date >= ?")
            params.append(start)
        if end:
            conditions.append("date <= ?")
            params.append(end)

        where = "WHERE " + " AND ".join(conditions) if conditions else ""
        query = f"""
            SELECT date, acc_id, grade, raw_review_md
            FROM trade_reviews
            {where}
            ORDER BY date DESC
        """

        with db_provider.get_lock():
            conn = db_provider.get_connection()
            rows = conn.execute(query, params).fetchall()

        reviews = []
        for row in rows:
            raw_md = row[3] or ""
            # 取 raw_review_md 前 80 个字符作为预览
            preview = raw_md[:80].replace("\n", " ") if raw_md else ""
            reviews.append({
                "date": str(row[0]),
                "accId": str(row[1]) if row[1] else "",
                "grade": str(row[2]) if row[2] else "",
                "preview": preview,
            })

        return {"reviews": reviews}

    except Exception as e:
        logger.error(f"list_reviews failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{date}")
async def get_review(date: str):
    """
    返回指定日期的完整复盘详情，包括原始 Markdown 和解析后的心理偏差。
    """
    try:
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            row = conn.execute(
                "SELECT date, acc_id, grade, raw_review_md, psych_biases "
                "FROM trade_reviews WHERE date = ?",
                (date,)
            ).fetchone()

        if not row:
            raise HTTPException(status_code=404, detail=f"复盘记录不存在: {date}")

        return {
            "date": str(row[0]),
            "accId": str(row[1]) if row[1] else "",
            "grade": str(row[2]) if row[2] else "",
            "rawReviewMd": str(row[3]) if row[3] else "",
            "psychBiases": _parse_psych_biases(row[4]),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"get_review({date}) failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/psych-trends")
async def get_psych_trends():
    """
    返回所有复盘的心理偏差趋势数据，用于趋势图。
    按日期升序排列。
    """
    try:
        with db_provider.get_lock():
            conn = db_provider.get_connection()
            rows = conn.execute(
                "SELECT date, grade, psych_biases FROM trade_reviews ORDER BY date ASC"
            ).fetchall()

        trends = []
        for row in rows:
            trends.append({
                "date": str(row[0]),
                "grade": str(row[1]) if row[1] else "",
                "biases": _parse_psych_biases(row[2]),
            })

        return {"trends": trends}

    except Exception as e:
        logger.error(f"psych_trends failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
