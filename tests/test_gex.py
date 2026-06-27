# -*- coding: utf-8 -*-
"""
Path: tests/test_gex.py
Description: QQQ Option GEX physical consistency and precision validation suite.
"""

import unittest
import math
import logging
from datetime import datetime
from typing import Dict, Any

# 引入 scipy 作为物理参考真值源 (Test Oracle)
from scipy.stats import norm

# 引入待测试的希腊字母计算方法
from backend.math_engines.bs_greeks import calculate_greeks, bs_greeks

# --- 统一日志标准 ---
class CorporateFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created)
        return dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def format(self, record):
        record.asctime = self.formatTime(record)
        return f"[{record.asctime}] [{record.levelname}] [{record.name}] {record.getMessage()}"

logger = logging.getLogger("TEST_GEX")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(CorporateFormatter())
    logger.addHandler(handler)
    logger.propagate = False


class TestOptionGreeksPhysicalConsistency(unittest.TestCase):
    """
    期权希腊字母物理一致性单元测试类。
    利用 SciPy 的高精度统计分布函数作为真值，对系统内置的快速解析希腊字母公式进行 1e-6 精度对齐。
    """

    def setUp(self):
        """
        初始化标准测试向量。
        """
        # 测试向量格式: (S, K, T, sigma, r, q, option_type)
        self.test_vectors = [
            # 1. 常规平值 (ATM) Call
            (450.0, 450.0, 1.0 / 365.0, 0.15, 0.05, 0.01, "CALL"),
            # 2. 常规平值 (ATM) Put
            (450.0, 450.0, 1.0 / 365.0, 0.15, 0.05, 0.01, "PUT"),
            # 3. 深度实值 (ITM) Call
            (460.0, 420.0, 5.0 / 365.0, 0.20, 0.05, 0.01, "CALL"),
            # 4. 深度虚值 (OTM) Put
            (440.0, 410.0, 2.0 / 365.0, 0.25, 0.05, 0.01, "PUT"),
            # 5. 高隐波极端情况 (Extreme IV)
            (450.0, 450.0, 1.0 / 365.0, 1.50, 0.05, 0.01, "CALL"),
            # 6. 超短期到期情况 (0DTE 临近尾盘，T = 0.5 小时)
            (450.0, 451.0, 0.5 / (24.0 * 365.0), 0.12, 0.05, 0.01, "CALL"),
        ]
        self.tolerance = 1e-6

    def compute_scipy_reference(self, S: float, K: float, T: float, sigma: float, r: float, q: float, option_type: str) -> Dict[str, float]:
        """
        使用 scipy.stats.norm 计算 100% 精确的解析 Greeks 作为对比基准。
        """
        d1 = (math.log(S / K) + (r - q + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
        d2 = d1 - sigma * math.sqrt(T)
        
        n_d1 = norm.pdf(d1)
        N_d1 = norm.cdf(d1)
        N_d2 = norm.cdf(d2)
        
        N_minus_d1 = norm.cdf(-d1)
        N_minus_d2 = norm.cdf(-d2)

        gamma = (math.exp(-q * T) * n_d1) / (S * sigma * math.sqrt(T))
        vega = S * math.exp(-q * T) * math.sqrt(T) * n_d1 * 0.01

        if option_type.upper() == "CALL":
            delta = math.exp(-q * T) * N_d1
            theta = (
                -(S * math.exp(-q * T) * n_d1 * sigma) / (2.0 * math.sqrt(T))
                - r * K * math.exp(-r * T) * N_d2
                + q * S * math.exp(-q * T) * N_d1
            ) / 365.0
        else:
            delta = -math.exp(-q * T) * N_minus_d1
            theta = (
                -(S * math.exp(-q * T) * n_d1 * sigma) / (2.0 * math.sqrt(T))
                + r * K * math.exp(-r * T) * N_minus_d2
                - q * S * math.exp(-q * T) * N_minus_d1
            ) / 365.0

        return {"delta": delta, "gamma": gamma, "vega": vega, "theta": theta}

    def test_greeks_precision_and_alignment(self):
        """
        遍历所有测试向量，比对自研 Greeks 算法与 SciPy 基准，断言误差小于 1e-6。
        """
        for i, (S, K, T, sigma, r, q, opt_type) in enumerate(self.test_vectors):
            with self.subTest(vector_index=i, S=S, K=K, T=T, sigma=sigma, opt_type=opt_type):
                # 1. 计算系统内算法值
                calc_val = calculate_greeks(S, K, T, sigma, r, q, opt_type)
                
                # 2. 计算标准物理真值
                ref_val = self.compute_scipy_reference(S, K, T, sigma, r, q, opt_type)
                
                # 3. 逐项高精度断言
                for g_name in ["delta", "gamma", "vega", "theta"]:
                    err = abs(calc_val[g_name] - ref_val[g_name])
                    self.assertLess(
                        err, 
                        self.tolerance, 
                        f"精度超限！向量 [{i}] ({opt_type}) {g_name} 误差达到 {err:.2e}，计算值: {calc_val[g_name]:.8f}, 真实值: {ref_val[g_name]:.8f}"
                    )
                logger.info(f"[TEST_GEX] Passed test vector [{i}] ({opt_type}): all Greeks match reference within {self.tolerance}")

    def test_greeks_boundary_limits(self):
        """
        边界防御测试：验证输入极端值或物理无效参数时，系统不崩溃，并能优雅降级或返回安全值。
        """
        # 1. 当到期时间 T <= 1e-6 时（到期瞬间），不应发生 Division by Zero，Greeks 应优雅处置 (Delta按标的价格收敛，其余归零)
        zero_t_res = calculate_greeks(450.0, 450.0, 0.0, 0.15, 0.05, 0.01, "CALL")
        self.assertEqual(zero_t_res["gamma"], 0.0)
        self.assertEqual(zero_t_res["vega"], 0.0)
        self.assertEqual(zero_t_res["theta"], 0.0)
        
        # 2. 当隐含波动率 sigma 趋于 0 时（极度压缩），Greeks 应安全处置，不返回 NaN
        zero_iv_res = calculate_greeks(450.0, 450.0, 1.0/365.0, 0.0, 0.05, 0.01, "CALL")
        self.assertTrue(math.isnan(zero_iv_res["delta"]) is False)
        self.assertTrue(math.isnan(zero_iv_res["gamma"]) is False)
        self.assertTrue(math.isnan(zero_iv_res["vega"]) is False)
        self.assertTrue(math.isnan(zero_iv_res["theta"]) is False)
        logger.info("[TEST_GEX] Boundary defense checks passed (T=0, sigma=0).")


if __name__ == "__main__":
    unittest.main()
