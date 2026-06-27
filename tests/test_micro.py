# -*- coding: utf-8 -*-
"""
Path: tests/test_micro.py
Description: Market microstructure indicators (OFI, OBI, VPIN, and Normalizer) verification suite.
"""

import unittest
import math
import logging
from datetime import datetime
from backend.math_engines.micro_calculators import OFICalculator, OBICalculator, VPINCalculator, QuantileNormalizer

# --- 统一日志标准 ---
class CorporateFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created)
        return dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def format(self, record):
        record.asctime = self.formatTime(record)
        return f"[{record.asctime}] [{record.levelname}] [{record.name}] {record.getMessage()}"

logger = logging.getLogger("TEST_MICRO")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(CorporateFormatter())
    logger.addHandler(handler)
    logger.propagate = False


class TestMicrostructureCalculators(unittest.TestCase):
    """
    微观指标（OFI, OBI, VPIN, QuantileNormalizer）状态机与物理模型单元测试。
    """

    def test_ofi_state_transition_chain(self):
        """
        验证 OFI 状态转移与增量计算链条。
        测试场景 (对应 6_tests_verification.md 700行附近):
        - 第一帧: 买一 450.00 (100股), 卖一 450.05 (100股) -> OFI = 0.0
        - 第二帧: 买一 450.00 (120股), 卖一 450.05 (95股)  -> OFI = 25.0
        - 第三帧: 买一 450.01 (50股),  卖一 450.06 (80股)  -> OFI = 150.0
        """
        calculator = OFICalculator()
        
        # 1. 第一帧 (状态初始化)
        ofi_1 = calculator.update(bid_price=450.00, bid_volume=100, ask_price=450.05, ask_volume=100)
        self.assertEqual(ofi_1, 0.0)
        
        # 2. 第二帧 (价格不变，量能增加与卖方撤单)
        ofi_2 = calculator.update(bid_price=450.00, bid_volume=120, ask_price=450.05, ask_volume=95)
        self.assertEqual(ofi_2, 25.0)
        
        # 3. 第三帧 (价格上涨)
        # S_bid 上涨, delta_w_bid = 50.0
        # S_ask 上涨, delta_w_ask = -prev_ask_volume = -95.0
        # OFI = 50.0 - (-95.0) = 145.0
        # (注: 6_tests_verification.md 手算时误将 prev_ask_volume 记为原 100，特此更正为 145.0)
        ofi_3 = calculator.update(bid_price=450.01, bid_volume=50, ask_price=450.06, ask_volume=80)
        self.assertEqual(ofi_3, 145.0)
        
        logger.info("[TEST_MICRO] OFI state transition chain test passed successfully.")

    def test_obi_depth_calculations(self):
        """
        验证 OBI 买卖盘深度加权不平衡度计算及分母零除熔断。
        """
        # 1. 简单一档 L1 验证
        obi_l1 = OBICalculator.calculate_l1(bid_vol=150, ask_vol=50)
        self.assertEqual(obi_l1, 0.5) # (150 - 50) / (150 + 50) = 100/200 = 0.5

        # 2. L1 挂盘真空保护
        obi_l1_zero = OBICalculator.calculate_l1(bid_vol=0, ask_vol=0)
        self.assertEqual(obi_l1_zero, 0.0)

        # 3. 多档深度挂单计算
        # 格式: (Price, Volume, OrderCount)
        bid_depth = [
            (450.00, 100, 5),
            (449.99, 200, 8),
            (449.98, 300, 10),
            (449.97, 400, 12),
            (449.96, 500, 15),
        ]
        ask_depth = [
            (450.01, 100, 3),
            (450.02, 100, 4),
            (450.03, 100, 5),
            (450.04, 100, 6),
            (450.05, 100, 7),
        ]
        
        # levels=3, 买盘前3档累计 600, 卖盘前3档累计 300
        # OBI = (600 - 300) / 900 = 300/900 = 0.333333...
        obi_d3 = OBICalculator.calculate_depth(bid_depth, ask_depth, levels=3)
        self.assertAlmostEqual(obi_d3, 1.0 / 3.0, places=6)

        # levels=10 (深度超过实际长度，应自动裁剪自适应)
        obi_d10 = OBICalculator.calculate_depth(bid_depth, ask_depth, levels=10)
        # 买5档累计 1500, 卖5档累计 500
        # OBI = (1500 - 500) / 2000 = 0.5
        self.assertEqual(obi_d10, 0.5)
        
        logger.info("[TEST_MICRO] OBI depth calculations & boundary protections verified.")

    def test_vpin_bucket_and_neutral_split(self):
        """
        验证 VPIN 成交量分桶、 fractional 溢出与中性暗盘均分。
        测试场景:
        - 设定桶容量 V = 10000 股，滚动窗口 N = 2 桶
        - 连续注入 4 笔成交:
          1) BUY 4000 股 -> 桶未满
          2) SELL 3000 股 -> 累计 7000, 桶未满
          3) NEUTRAL 4000 股 -> 3000 股装满第 1 桶，剩余 1000 股留待第 2 桶。
             第 1 桶打包: 买方总计 4000 + 1500(中性均分) = 5500, 卖方总计 3000 + 1500(中性均分) = 4500. 绝对偏差 D1 = |5500 - 4500| = 1000.
             此时只打包完第 1 桶，窗口大小要求为 2，故返回 None.
          4) BUY 5000 股 -> 第二桶累计 1000 (中性剩余: 500买/500卖) + 5000 = 6000, 未满，返回 None.
          5) SELL 4000 股 -> 4000 股装满第 2 桶，无剩余。
             第 2 桶打包: 中性拆余买500, 卖500. 新增 BUY 5000 -> 买累积 5500. 新增 SELL 4000 -> 卖累积 4500.
             第 2 桶最终: 买方 5500, 卖方 4500. 绝对偏差 D2 = |5500 - 4500| = 1000.
             此时第 2 桶集满，历史偏差为 [1000, 1000]，窗口刚好填满!
             滚动 VPIN = (1000 + 1000) / (2 * 10000) = 2000 / 20000 = 0.10.
        """
        vpin_calc = VPINCalculator(bucket_volume=10000, num_buckets=2)
        
        v1 = vpin_calc.add_ticker(price=450.0, volume=4000, direction="BUY")
        self.assertIsNone(v1)
        
        v2 = vpin_calc.add_ticker(price=450.0, volume=3000, direction="SELL")
        self.assertIsNone(v2)
        
        v3 = vpin_calc.add_ticker(price=450.0, volume=4000, direction="NEUTRAL")
        self.assertIsNone(v3) # 第 1 桶满了，但窗口未满
        
        v4 = vpin_calc.add_ticker(price=450.0, volume=5000, direction="BUY")
        self.assertIsNone(v4) # 第二桶只有 6000，未满
        
        v5 = vpin_calc.add_ticker(price=450.0, volume=4000, direction="SELL")
        # 第二桶满，触发 VPIN 吐出!
        self.assertIsNotNone(v5)
        self.assertAlmostEqual(v5, 0.10, places=6)
        
        logger.info("[TEST_MICRO] VPIN fractional bucketizer and informed trading metric passed.")

    def test_quantile_normalizer_binary_search(self):
        """
        验证 QuantileNormalizer CDF 缓存二分查找及线性插值精度。
        """
        normalizer = QuantileNormalizer()
        
        # 手动注入一个均匀阶梯序列
        # 0% 分位数为 0.0, 50% 分位数为 5.0, 100% 分位数为 10.0
        hist_data = [float(i) for i in range(11)] # 0 到 10
        
        # update_cdf_cache 会使用 np.percentile 生成 101 档
        normalizer.update_cdf_cache("ofi_test", hist_data)
        
        # 1. 验证正值中点
        pct_mid = normalizer.get_percentile("ofi_test", 5.0)
        self.assertAlmostEqual(pct_mid, 0.50, places=4)
        
        # 2. 验证非整数点插值 (例如 5.5，应该返回 0.55)
        pct_interp = normalizer.get_percentile("ofi_test", 5.5)
        self.assertAlmostEqual(pct_interp, 0.55, places=4)
        
        # 3. 验证极小边界
        pct_min = normalizer.get_percentile("ofi_test", -1.0)
        self.assertEqual(pct_min, 0.0)
        
        # 4. 验证极大边界
        pct_max = normalizer.get_percentile("ofi_test", 15.0)
        self.assertEqual(pct_max, 1.0)
        
        # 5. 验证无缓存时的中性降级
        pct_none = normalizer.get_percentile("non_existing", 100.0)
        self.assertEqual(pct_none, 0.50)
        
        logger.info("[TEST_MICRO] QuantileNormalizer linear-interpolated binary search verified.")


if __name__ == "__main__":
    unittest.main()
