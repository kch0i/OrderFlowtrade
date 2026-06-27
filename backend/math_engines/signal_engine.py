# -*- coding: utf-8 -*-
"""
多因子交叉信号引擎 — 融合 GEX（对冲能级）、OFI/OBI/VPIN（微观结构）和持仓数据，
实时输出可执行的交易信号。

设计原则：纯内存计算，无 I/O，每个 evaluate() 调用 < 1ms。
"""

import time
from datetime import datetime
from typing import List, Dict, Optional, Any


# 去重窗口：相同 id 的信号在 COOLDOWN_SEC 秒内不重复输出
COOLDOWN_SEC = 30.0


class SignalEngine:
    """
    多因子交易信号评估器。
    每轮 evaluate() 消费最新市场快照，输出活跃信号列表。
    """

    def __init__(self):
        # 信号去重：记录上一次发送某信号的时间戳
        self._last_emitted: Dict[str, float] = {}
        # 记录上一轮 Gamma 区间，用于检测翻转
        self._prev_flip: Optional[float] = None
        self._prev_spot: Optional[float] = None

    def evaluate(
        self,
        spot_price: float,
        flip_point: float,
        ofi: float,
        obi: float,
        vpin: float,
        positions: Optional[List[dict]] = None
    ) -> List[dict]:
        """
        评估当前市场状态，返回活跃信号列表。

        :param spot_price: QQQ 现货最新价
        :param flip_point: Gamma Flip 零线价格
        :param ofi: 订单流不平衡绝对数值
        :param obi: 盘口挂单不平衡度 (-1.0 ~ +1.0)
        :param vpin: 成交量毒性概率 (0.0 ~ 1.0)
        :param positions: 当前持仓列表，每项含 {code, strike, is_call, qty}
        :return: 信号列表，按级别排序 (red → orange → yellow → green)
        """
        signals: List[dict] = []

        flip_dist_pct = abs(spot_price - flip_point) / spot_price if spot_price > 0 else 1.0
        gamma_regime = "positive" if spot_price > flip_point else "negative"

        # ── Gamma Flip 信号 ──
        if flip_dist_pct < 0.003:
            self._emit(signals, "gamma_flip_imminent", "red",
                "⚠️ Gamma Flip 逼近",
                f"现货 ${spot_price:.2f} 距 Gamma Flip ${flip_point:.2f} 仅 {flip_dist_pct*100:.2f}%，"
                f"做市商对冲方向即将切换。当前处于{'正' if gamma_regime == 'positive' else '负'}Gamma 区。")
        elif flip_dist_pct < 0.01:
            self._emit(signals, "gamma_flip_near", "orange",
                "Gamma Flip 接近",
                f"现货距 Flip ${flip_point:.2f} {flip_dist_pct*100:.1f}%，关注方向选择。")

        # 检测 Gamma Flip 穿越
        if self._prev_spot is not None and self._prev_flip is not None:
            prev_regime = "positive" if self._prev_spot > self._prev_flip else "negative"
            if prev_regime == "positive" and gamma_regime == "negative":
                self._emit(signals, "gamma_flip_cross_down", "red",
                    "🔻 Gamma 翻转为负",
                    f"现货从 ${self._prev_spot:.2f} 跌破 Flip ${flip_point:.2f}，"
                    f"做市商由减震器变为追涨杀跌助推器，波动可能放大。")
            elif prev_regime == "negative" and gamma_regime == "positive":
                self._emit(signals, "gamma_flip_cross_up", "green",
                    "🔺 Gamma 翻转为正",
                    f"现货升穿 Flip ${flip_point:.2f}，"
                    f"做市商变为高抛低吸减震器，波动有望收敛。")

        self._prev_flip = flip_point
        self._prev_spot = spot_price

        # ── VPIN 毒性 ──
        if vpin > 0.85:
            self._emit(signals, "vpin_extreme", "red",
                "☠️ 极端成交量毒性",
                f"VPIN={vpin:.3f}，极大概率存在知情机构抢跑。建议暂停开新仓，仅做风控平仓。")
        elif vpin > 0.65:
            self._emit(signals, "vpin_elevated", "orange",
                "成交量毒性升高",
                f"VPIN={vpin:.3f}，警惕单边知情交易挤压流动性。")

        # ── OFI/OBI 合力/背离 ──
        if ofi > 30000 and obi > 0.3:
            self._emit(signals, "flow_bullish_confluence", "green",
                "📈 多头合力",
                f"主动买盘 OFI={ofi:.0f} + 挂单偏买 OBI={obi:.2f}，买方主导市场，顺势做多窗口。")
        elif ofi < -30000 and obi < -0.3:
            self._emit(signals, "flow_bearish_confluence", "red",
                "📉 空头合力",
                f"主动卖盘 OFI={ofi:.0f} + 挂单偏卖 OBI={obi:.2f}，卖方主导，注意下行风险。")
        elif ofi > 20000 and obi < -0.2:
            self._emit(signals, "flow_bull_divergence", "orange",
                "成交与挂单背离（偏空）",
                f"OFI={ofi:.0f}(偏买)但 OBI={obi:.2f}(偏卖)，成交偏买但挂单偏卖，可能冲高回落。")
        elif ofi < -20000 and obi > 0.2:
            self._emit(signals, "flow_bear_divergence", "orange",
                "成交与挂单背离（偏多）",
                f"OFI={ofi:.0f}(偏卖)但 OBI={obi:.2f}(偏买)，成交偏卖但挂单偏买，可能探底回升。")

        # ── 组合信号 ──
        if gamma_regime == "negative" and vpin > 0.65:
            self._emit(signals, "combo_neg_gamma_toxic", "red",
                "⚡ 负Gamma + 高毒性",
                "做市商追涨杀跌叠加知情交易毒性，可能出现加速暴跌。严格止损，不宜抄底。")
        elif gamma_regime == "positive" and ofi > 20000:
            self._emit(signals, "combo_pos_gamma_inflow", "green",
                "做市商减震 + 买盘流入",
                "正Gamma环境下做市商高抛低吸 + 主动买盘持续，顺势做多条件较优。")
        elif gamma_regime == "negative" and ofi < -20000:
            self._emit(signals, "combo_neg_gamma_outflow", "red",
                "做市商追空 + 卖盘流出",
                "负Gamma环境下做市商放大下跌 + 主动卖盘，空头趋势可能强化。不宜逆势做多。")

        # ── 持仓风险（如有） ──
        if positions:
            for pos in positions:
                strike = pos.get("strike", 0)
                is_call = pos.get("is_call", True)
                pos_code = pos.get("code", "?")
                strike_dist = abs(spot_price - strike) / spot_price if spot_price > 0 else 1.0

                if is_call and gamma_regime == "negative":
                    self._emit(signals, f"pos_risk_{pos_code}", "orange",
                        f"持仓风险: {pos_code}",
                        f"持有 CALL 但市场处于负Gamma区，做市商追跌可能拖累多头仓位。")
                elif not is_call and gamma_regime == "positive":
                    self._emit(signals, f"pos_risk_{pos_code}", "orange",
                        f"持仓风险: {pos_code}",
                        f"持有 PUT 但市场处于正Gamma区，做市商减震可能压缩空头利润。")

                if strike_dist < 0.01:
                    self._emit(signals, f"pos_pin_{pos_code}", "red",
                        f"持仓临界: {pos_code}",
                        f"{pos_code} 行权价 ${strike:.1f} 贴近现货 ${spot_price:.2f}，Gamma 风险剧增。")

        # 按级别排序: red → orange → yellow → green
        level_order = {"red": 0, "orange": 1, "yellow": 2, "green": 3}
        signals.sort(key=lambda s: level_order.get(s["level"], 99))

        return signals

    # ── 内部方法 ──

    def _emit(self, signals: list, signal_id: str, level: str, title: str, desc: str) -> None:
        """去重后发射信号"""
        now = time.time()
        last = self._last_emitted.get(signal_id, 0.0)
        if now - last < COOLDOWN_SEC:
            return
        self._last_emitted[signal_id] = now
        signals.append({
            "id": signal_id,
            "level": level,
            "title": title,
            "desc": desc,
            "timestamp": datetime.now().strftime("%H:%M:%S")
        })


# 全局单例
signal_engine = SignalEngine()
