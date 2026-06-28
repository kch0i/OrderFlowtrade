# -*- coding: utf-8 -*-
"""
Path: tests/test_gex_model.py
Description: QQQ Option GEX Model and Gamma Flip search verification suite.
"""

import unittest
import math
import logging
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, Any

from backend.math_engines.gex_model import GexModel

# --- 统一日志标准 ---
class CorporateFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created)
        return dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def format(self, record):
        record.asctime = self.formatTime(record)
        return f"[{record.asctime}] [{record.levelname}] [{record.name}] {record.getMessage()}"

logger = logging.getLogger("TEST_GEX_MODEL")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(CorporateFormatter())
    logger.addHandler(handler)
    logger.propagate = False


class TestGexModelCalculations(unittest.TestCase):
    """
    期权 Gamma 风险敞口模型与做市商对冲结构单元测试。
    """

    def test_parse_strike_and_type(self):
        """
        验证 Futu 格式的期权代码强正则解析方法。
        格式: US.QQQYYMMDDC/P行权价*1000 (例如 US.QQQ260626C450000 ➔ 450.0 美元, CALL)
        """
        # 1. 正确的 CALL 解析
        res_call = GexModel.parse_strike_and_type("US.QQQ260626C450000")
        self.assertIsNotNone(res_call)
        self.assertAlmostEqual(res_call[0], 450.0)
        self.assertEqual(res_call[1], "CALL")

        # 2. 正确的 PUT 解析，带小数值
        res_put = GexModel.parse_strike_and_type("US.QQQ260626P451250")
        self.assertIsNotNone(res_put)
        self.assertAlmostEqual(res_put[0], 451.25)
        self.assertEqual(res_put[1], "PUT")

        # 3. 首尾空格容错
        res_spaces = GexModel.parse_strike_and_type("  US.QQQ260626C450000  \n")
        self.assertIsNotNone(res_spaces)
        self.assertAlmostEqual(res_spaces[0], 450.0)
        self.assertEqual(res_spaces[1], "CALL")

        # 4. SPY 标的现可正确解析（regex 已通用化支持任意美股）
        res_spy = GexModel.parse_strike_and_type("US.SPY260626C450000")
        self.assertIsNotNone(res_spy)
        self.assertAlmostEqual(res_spy[0], 450.0)
        self.assertEqual(res_spy[1], "CALL")

        # 5. 异常期权代码阻断
        self.assertIsNone(GexModel.parse_strike_and_type("US.QQQ260626X450000"))  # 类型字符错误
        self.assertIsNone(GexModel.parse_strike_and_type("invalid_code"))
        self.assertIsNone(GexModel.parse_strike_and_type(""))
        self.assertIsNone(GexModel.parse_strike_and_type("HK.00700"))  # 非美股

        logger.info("[TEST_GEX_MODEL] Regex parsing test cases passed.")

    def test_calculate_atm_iv_shift(self):
        """
        验证平值 (ATM) 周边 5 档 0DTE 合约，隐含波动率盘中实时偏离因子 (IV Shift Factor) 计算。
        """
        # 构建一个模拟的期权链
        data = {
            'option': [
                "US.QQQ260626C448000", "US.QQQ260626P448000",
                "US.QQQ260626C449000", "US.QQQ260626P449000",
                "US.QQQ260626C450000", "US.QQQ260626P450000",
                "US.QQQ260626C451000", "US.QQQ260626P451000",
                "US.QQQ260626C452000", "US.QQQ260626P452000",
                "US.QQQ260626C453000", "US.QQQ260626P453000"
            ],
            'iv': [
                0.22, 0.22,  # 448
                0.24, 0.24,  # 449
                0.26, 0.26,  # 450
                0.28, 0.28,  # 451
                0.30, 0.30,  # 452
                0.32, 0.32   # 453
            ]
        }
        df = pd.DataFrame(data)

        # 盘前基准 IV
        pre_market_base_ivs = {
            448.0: 0.11,
            449.0: 0.12,
            450.0: 0.13,
            451.0: 0.14,
            452.0: 0.15,
            453.0: 0.16
        }

        # 标的价格 spot_price = 450.1, 此时平值最近的应为 450.0 (idx_atm). 向上取 2 档 451, 452, 向下取 2 档 449, 448
        # 这 5 档 (448, 449, 450, 451, 452)
        # 实时 IV 均值为其列中的值: 0.22, 0.24, 0.26, 0.28, 0.30
        # 盘前基准 IV 分别为: 0.11, 0.12, 0.13, 0.14, 0.15
        # 实时和盘前基准的比例都是 2.0 倍
        # 所以 shift_factor 应为 2.0

        shift_factor = GexModel.calculate_atm_iv_shift(df, spot_price=450.1, pre_market_base_ivs=pre_market_base_ivs)
        self.assertAlmostEqual(shift_factor, 2.0, places=4)

        # 边界降级处理
        self.assertEqual(GexModel.calculate_atm_iv_shift(pd.DataFrame(), 450.0, pre_market_base_ivs), 1.0)
        self.assertEqual(GexModel.calculate_atm_iv_shift(df, -10.0, pre_market_base_ivs), 1.0)
        self.assertEqual(GexModel.calculate_atm_iv_shift(df, 450.0, {}), 1.0)

        logger.info("[TEST_GEX_MODEL] ATM IV Shift Factor calculation verified.")

    def test_calculate_gex_profile_and_flip(self):
        """
        验证全链 GEX 曲线汇总计算以及高精度二分翻转零点定位。
        """
        # 构建一个简单的期权链来模拟
        # 做市商 Gamma 敞口公式: GEX = OI * Gamma * S^2 * 0.5 * 100
        # 如果是 CALL，GEX 敞口为正值，如果是 PUT，为负值
        # 设标的价格 S = 450.0
        # 包含一个 450 的 Call 和一个 450 的 Put
        data = {
            'option': [
                "US.QQQ260626C450000",
                "US.QQQ260626P450000"
            ],
            'iv': [0.15, 0.15],
            'T': [10.0 / 365.0, 10.0 / 365.0],
            'open_interest': [1000, 2000] # 看跌期权持仓大于看涨期权
        }
        df = pd.DataFrame(data)

        # 标的价格
        spot_price = 450.0
        r = 0.05
        q = 0.01

        model = GexModel()

        # 1. 计算 GEX 汇总 profile
        profile = model.calculate_gex_profile(
            option_chain_df=df,
            spot_price=spot_price,
            r=r,
            q=q,
            iv_shift_factor=1.0
        )

        # 验证返回字段
        self.assertListEqual(list(profile.columns), ['strike', 'call_gex', 'put_gex', 'total_gex', 'raw_gamma'])
        self.assertEqual(len(profile), 1)
        self.assertAlmostEqual(profile.loc[0, 'strike'], 450.0)

        # 由于 PUT 的持仓 (2000) 明显大于 CALL 的持仓 (1000)，而 450 为平值期权
        # 其对应的 B-S Gamma 是相同的。因此：
        # Call GEX = 1000 * gamma * S^2 * 50
        # Put GEX = -2000 * gamma * S^2 * 50
        # Total GEX = -1000 * gamma * S^2 * 50 < 0
        self.assertGreater(profile.loc[0, 'call_gex'], 0.0)
        self.assertLess(profile.loc[0, 'put_gex'], 0.0)
        self.assertLess(profile.loc[0, 'total_gex'], 0.0)

        # 2. 寻找 Gamma 翻转点 (Gamma Flip Point)
        # 这是一个高精度二分逼近搜索
        # 为了防范边界处的 Gamma Clipping，我们使用具有高隐波 (iv=0.50) 与稍长到期时间 (T=30天) 的期权
        # 使得 Gamma 曲线在 +/-10% 搜索边界上依然平滑且非零。
        # 比如：445 的 Put (OI = 10000)，455 的 Call (OI = 10000)
        # 在 S 靠近 405.0 时，Put 的 Gamma 占优，总 GEX 变成负值；
        # 在 S 靠近 495.0 时，Call 的 Gamma 占优，总 GEX 变成正值。
        # 两端异号，二分法必能找出 exact Gamma Flip Zero Line。
        data_flip = {
            'option': [
                "US.QQQ260626P445000",
                "US.QQQ260626C455000"
            ],
            'iv': [0.50, 0.50],
            'T': [30.0 / 365.0, 30.0 / 365.0],
            'open_interest': [10000, 10000]
        }
        df_flip = pd.DataFrame(data_flip)

        # 寻找 Flip 翻转股价
        flip_price = model.find_gamma_flip_point(
            option_chain_df=df_flip,
            spot_price=450.0,
            r=r,
            q=q
        )

        # 理论上翻转点在 444.0 附近（受 B-S 飘移与 S^2 比例放大影响，比 450.0 稍偏左）
        self.assertGreater(flip_price, 435.0)
        self.assertLess(flip_price, 455.0)
        self.assertAlmostEqual(flip_price, 444.0, delta=1.0)

        logger.info(f"[TEST_GEX_MODEL] Gamma Flip search complete. Converged Zero Point Spot: {flip_price:.4f} USD.")


if __name__ == "__main__":
    unittest.main()
