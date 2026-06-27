# -*- coding: utf-8 -*-
"""
特征矩阵提取器 — 将分散的实时数据整合为结构化 JSON，供策略规则引擎和 LLM 消费。

设计原则：纯内存状态跟踪，无 I/O。每轮 extract() < 1ms。
"""

from collections import deque
from datetime import datetime
from typing import List, Dict, Optional


class FeatureMatrix:
    """
    从多源实时数据中提取结构化特征矩阵。
    内部维护 OFI/VPIN/CVD 的滑动窗口，用于判断趋势方向。
    """

    def __init__(self, window_size: int = 10):
        self.window_size = window_size
        self._ofi_history: deque = deque(maxlen=window_size)
        self._vpin_history: deque = deque(maxlen=window_size)
        self._cvd_history: deque = deque(maxlen=window_size)

    def extract(
        self,
        spot_price: float,
        flip_point: float,
        gex_profile: List[dict],
        ofi: float,
        ofi_percentile: float,
        obi: float,
        obi_percentile: float,
        vpin: float,
        vpin_percentile: float,
        cvd: float
    ) -> dict:
        """
        从最新市场数据中提取特征矩阵。

        :param spot_price: QQQ 现货最新价
        :param flip_point: Gamma Flip 零线价格
        :param gex_profile: GEX 剖面列表 [{"strike": float, "totalGex": float}, ...]
        :param ofi: 订单流不平衡绝对值
        :param ofi_percentile: OFI 30 天历史分位数 (0~1)
        :param obi: 盘口挂单不平衡度 (-1~1)
        :param obi_percentile: OBI 分位数
        :param vpin: 成交量毒性概率 (0~1)
        :param vpin_percentile: VPIN 分位数
        :param cvd: 累计成交量偏差
        :return: 结构化特征矩阵 dict
        """

        # ── 趋势跟踪 ──
        self._ofi_history.append(ofi)
        self._vpin_history.append(vpin)
        self._cvd_history.append(cvd)

        ofi_trend = self._classify_trend(self._ofi_history)
        vpin_trend = self._classify_trend(self._vpin_history)
        cvd_trend_raw = self._classify_trend(self._cvd_history)

        # CVD 语义映射
        if cvd_trend_raw == "rising":
            cvd_trend = "accumulating_long"
        elif cvd_trend_raw == "falling":
            cvd_trend = "distributing"
        else:
            cvd_trend = "neutral"

        # ── GEX 分析 ──
        regime = "positive" if spot_price > flip_point else "negative"
        flip_distance_pct = abs(spot_price - flip_point) / spot_price if spot_price > 0 else 1.0

        # Net GEX (百万美元)
        net_gex_m = sum(item.get("totalGex", 0.0) for item in gex_profile) / 1_000_000.0 if gex_profile else 0.0

        # 支撑/阻力墙：取 totalGex 的正/负极值对应的 strike
        strongest_support = 0.0
        strongest_resistance = 0.0
        max_pos = 0.0
        max_neg = 0.0

        for item in gex_profile:
            tg = item.get("totalGex", 0.0)
            strike = item.get("strike", 0.0)
            if tg > max_pos:
                max_pos = tg
                strongest_support = strike
            if tg < max_neg:
                max_neg = tg
                strongest_resistance = strike

        # 判断现货是否贴近 GEX 墙
        spot_near_wall = False
        wall_type = None

        if strongest_support > 0 and spot_price > 0:
            support_dist = abs(spot_price - strongest_support) / spot_price
            if support_dist < 0.005:
                spot_near_wall = True
                wall_type = "support"

        if not spot_near_wall and strongest_resistance > 0 and spot_price > 0:
            resist_dist = abs(spot_price - strongest_resistance) / spot_price
            if resist_dist < 0.005:
                spot_near_wall = True
                wall_type = "resistance"

        # ── 组装特征矩阵 ──
        return {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "spot": {
                "price": round(spot_price, 2)
            },
            "gex": {
                "regime": regime,
                "flip_level": round(flip_point, 2),
                "flip_distance_pct": round(flip_distance_pct, 4),
                "net_gex_m": round(net_gex_m, 1),
                "strongest_support": round(strongest_support, 1),
                "strongest_resistance": round(strongest_resistance, 1),
                "spot_near_wall": spot_near_wall,
                "wall_type": wall_type
            },
            "microstructure": {
                "ofi": round(ofi, 0),
                "ofi_percentile": round(ofi_percentile, 3),
                "ofi_trend": ofi_trend,
                "obi": round(obi, 3),
                "obi_percentile": round(obi_percentile, 3),
                "vpin": round(vpin, 4),
                "vpin_percentile": round(vpin_percentile, 3),
                "vpin_trend": vpin_trend,
                "cvd": round(cvd, 0),
                "cvd_trend": cvd_trend
            }
        }

    # ── 内部方法 ──

    @staticmethod
    def _classify_trend(window: deque) -> str:
        """判断滑动窗口趋势：最后 3 个值连续上升/下降/稳定"""
        if len(window) < 3:
            return "stable"

        recent = list(window)[-3:]
        if recent[0] < recent[1] < recent[2]:
            return "rising"
        elif recent[0] > recent[1] > recent[2]:
            return "falling"
        return "stable"


# 全局单例
feature_matrix_engine = FeatureMatrix()
