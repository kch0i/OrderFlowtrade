# -*- coding: utf-8 -*-
"""
策略引擎 — 基于特征矩阵产出可执行期权策略推荐。

将 feature_matrix.py 输出的多因子特征矩阵，通过 5 条决策规则
转化为具体的交易策略建议，包括方向、工具、行权价、到期日和仓位大小。

设计原则：纯内存计算，无 I/O。每个 evaluate() 调用 < 1ms。
"""

from typing import List, Dict, Optional, Any


class StrategyEngine:

    def evaluate(self, feature_matrix: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        评估特征矩阵，返回策略推荐列表，按 confidence 降序排列。
        """
        fm = _FA(feature_matrix)
        recs: List[Dict[str, Any]] = []

        r1 = self._rule_breakout_long(fm)
        r2 = self._rule_support_bounce(fm)
        r3 = self._rule_flip_breakdown(fm)
        r4 = self._rule_exhaustion_hedge(fm)

        if r1: recs.append(r1)
        if r2: recs.append(r2)
        if r3: recs.append(r3)
        if r4: recs.append(r4)

        if not recs:  # 仅当 1-3 均未触发时考虑毒性规避
            r5 = self._rule_toxicity_avoid(fm)
            if r5: recs.append(r5)

        recs.sort(key=lambda r: r["confidence"], reverse=True)
        return recs

    # ── Rule 1: 突破做多 ──
    def _rule_breakout_long(self, fm: "_FA") -> Optional[Dict[str, Any]]:
        c1 = fm.spot_near_wall
        c2 = fm.wall_type == "resistance"
        c3 = fm.ofi_ptile > 0.7
        c4 = fm.vpin_ptile < 0.7
        met = [c1, c2, c3, c4]
        if sum(met) < 3: return None

        conf = 0.85 if sum(met) == 4 else 0.6
        labels = []
        if c1: labels.append("near_wall")
        if c2: labels.append("wall_resistance")
        if c3: labels.append("ofi_strong")
        if c4: labels.append("vpin_safe")

        return {
            "rule_id": "breakout_long", "rule_name": "突破做多",
            "direction": "long", "confidence": conf,
            "instrument": "Buy OTM Call",
            "strike_guidance": f"${fm.strongest_resistance:.0f} + 2~3",
            "strike_price": round(fm.strongest_resistance + 2.5, 1),
            "expiry": "0DTE", "size": "1张",
            "reasoning": f"OFI{pct(fm.ofi_ptile)}+阻力墙+低毒性",
            "conditions_met": labels
        }

    # ── Rule 2: 支撑反弹 ──
    def _rule_support_bounce(self, fm: "_FA") -> Optional[Dict[str, Any]]:
        if not (fm.spot_near_wall and fm.wall_type == "support"
                and fm.ofi_ptile > 0.6 and fm.gex_regime == "positive"):
            return None
        return {
            "rule_id": "support_bounce", "rule_name": "支撑反弹",
            "direction": "long", "confidence": 0.8,
            "instrument": "Buy ATM Call",
            "strike_guidance": f"${fm.strongest_support:.0f}",
            "strike_price": round(fm.strongest_support, 1),
            "expiry": "0DTE", "size": "1张",
            "reasoning": f"支撑+OFI{pct(fm.ofi_ptile)}+正Gamma",
            "conditions_met": ["near_wall", "wall_support", "ofi_recovery", "gex_positive"]
        }

    # ── Rule 3: Gamma Flip 追空 ──
    def _rule_flip_breakdown(self, fm: "_FA") -> Optional[Dict[str, Any]]:
        if not (fm.flip_dist < 0.005 and fm.gex_regime == "negative"
                and (fm.ofi_ptile < 0.3 or fm.cvd_trend == "distributing")):
            return None
        conf = 0.9 if fm.flip_dist < 0.002 else 0.7
        labels = ["flip_near", "gex_negative"]
        if fm.ofi_ptile < 0.3: labels.append("ofi_weak")
        if fm.cvd_trend == "distributing": labels.append("cvd_dist")

        return {
            "rule_id": "flip_breakdown", "rule_name": "Gamma Flip 追空",
            "direction": "short", "confidence": conf,
            "instrument": "Buy OTM Put",
            "strike_guidance": f"${fm.spot_price:.0f} - 5~8",
            "strike_price": round(fm.spot_price - 6.5, 1),
            "expiry": "0DTE", "size": "1张",
            "reasoning": f"Flip距{fm.flip_dist*100:.2f}%+负Gamma+卖压",
            "conditions_met": labels
        }

    # ── Rule 4: 动能衰竭对冲 ──
    def _rule_exhaustion_hedge(self, fm: "_FA") -> Optional[Dict[str, Any]]:
        if not fm.spot_near_wall: return None
        divergence = fm.ofi_trend == "falling" or (fm.ofi > 0 and fm.obi < 0)
        if not (divergence and fm.vpin_ptile > 0.5): return None
        return {
            "rule_id": "exhaustion_hedge", "rule_name": "动能衰竭对冲",
            "direction": "neutral", "confidence": 0.65,
            "instrument": "Iron Condor",
            "strike_guidance": f"P${fm.strongest_support:.0f}/C${fm.strongest_resistance:.0f}",
            "strike_price": round(fm.strongest_resistance, 1),
            "expiry": "0DTE", "size": "1张",
            "reasoning": f"动能衰竭+VPIN{pct(fm.vpin_ptile)}+近墙",
            "conditions_met": ["near_wall", "flow_divergence", "vpin_elevated"]
        }

    # ── Rule 5: 高毒性规避 ──
    @staticmethod
    def _rule_toxicity_avoid(fm: "_FA") -> Optional[Dict[str, Any]]:
        if not fm.vpin_ptile > 0.85: return None
        return {
            "rule_id": "toxicity_avoid", "rule_name": "高毒性规避",
            "direction": "neutral", "confidence": 0.95,
            "instrument": "观望 - 不开新仓，收紧止损",
            "strike_guidance": "", "strike_price": 0.0,
            "expiry": "", "size": "",
            "reasoning": f"VPIN{pct(fm.vpin_ptile)}知情抢跑风险",
            "conditions_met": ["vpin_extreme"]
        }


def pct(v: float) -> str:
    return f"{v*100:.0f}%"


class _FA:
    """安全特征访问器，从嵌套 dict 中提取字段并做类型转换。"""
    def __init__(self, d: dict):
        s = d.get("spot", {})
        g = d.get("gex", {})
        m = d.get("microstructure", {})
        self.spot_price = float(s.get("price", 0))
        self.spot_near_wall = bool(g.get("spot_near_wall", False))
        self.wall_type = str(g.get("wall_type") or "")
        self.strongest_resistance = float(g.get("strongest_resistance", 0))
        self.strongest_support = float(g.get("strongest_support", 0))
        self.ofi_ptile = float(m.get("ofi_percentile", 0))
        self.vpin_ptile = float(m.get("vpin_percentile", 0))
        self.gex_regime = str(g.get("regime", ""))
        self.flip_dist = float(g.get("flip_distance_pct", 1))
        self.cvd_trend = str(m.get("cvd_trend", ""))
        self.ofi_trend = str(m.get("ofi_trend", ""))
        self.ofi = float(m.get("ofi", 0))
        self.obi = float(m.get("obi", 0))


# 全局单例
strategy_engine = StrategyEngine()
