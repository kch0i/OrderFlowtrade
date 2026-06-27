"""
[Math B-S] Black-Scholes 期权定价与希腊字母计算引擎
100% 内存无状态计算，无 I/O，支持高精度单档 Greeks 求解及隐含波动率 (IV) 逆向算子。

学术来源:
1. Black, F., & Scholes, M. (1973). The Pricing of Options and Corporate Liabilities. Journal of Political Economy, 81(3), 637-654.
2. Merton, R. C. (1973). Theory of Rational Option Pricing. Bell Journal of Economics and Management Science, 4(1), 141-183. (连续红利支付调整)
"""

import math
import logging
from datetime import datetime
from typing import Dict, Union, Tuple, Optional

# --- 统一日志标准 ---
class CorporateFormatter(logging.Formatter):
    """
    符合企业级标准的日志格式化器
    格式: [YYYY-MM-DD HH:mm:ss.SSS] [LEVEL] [MODULE] message
    """
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created)
        return dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def format(self, record):
        record.asctime = self.formatTime(record)
        module_name = record.name
        return f"[{record.asctime}] [{record.levelname}] [{module_name}] {record.getMessage()}"

def get_logger(name: str) -> logging.Logger:
    """获取配置好的 Logger"""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(CorporateFormatter())
        logger.addHandler(handler)
        logger.propagate = False
    return logger

logger = get_logger("Math B-S")

SQRT_TWO_PI = math.sqrt(2.0 * math.pi)

def _nd_pdf(x: float) -> float:
    """
    标准正态分布概率密度函数 (Probability Density Function, PDF)
    公式: n(x) = (1 / sqrt(2*pi)) * e^(-x^2 / 2)
    """
    return math.exp(-0.5 * x * x) / SQRT_TWO_PI

def _nd_cdf(x: float) -> float:
    """
    标准正态分布累积分布函数 (Cumulative Distribution Function, CDF)
    公式: N(x) = 0.5 * (1 + erf(x / sqrt(2)))
    """
    try:
        return 0.5 * (1.0 + math.erf(x / 1.4142135623730951))
    except Exception as e:
        logger.error(f"Error in _nd_cdf with x={x}: {str(e)}")
        return 0.0

def bs_d1(S: float, K: float, T: float, r: float, q: float, sigma: float) -> float:
    """
    计算 Black-Scholes 模型的 d1 参量。
    
    公式: d1 = [ln(S / K) + (r - q + sigma^2 / 2) * T] / (sigma * sqrt(T))
    
    :param S: 标的资产现货价格 (Spot Price, 单位: 美元)
    :param K: 期权行权价 (Strike Price, 单位: 美元)
    :param T: 年化到期时间 (Time to Expiration, 单位: 年)
    :param r: 年化无风险利率 (Risk-free Rate, e.g. 0.05 代表 5%)
    :param q: 标的年化股息率 (Dividend Yield, e.g. 0.006 代表 0.6%)
    :param sigma: 隐含波动率 (Implied Volatility, e.g. 0.20 代表 20%)
    :return: d1 参量
    """
    # 极小隐含波动率防除零保护
    sig = max(sigma, 1e-4)
    # T 保护
    t_sqrt = math.sqrt(max(T, 1e-10))
    numerator = math.log(S / K) + (r - q + 0.5 * sig * sig) * T
    denominator = sig * t_sqrt
    return numerator / denominator

def bs_d2(d1: float, T: float, sigma: float) -> float:
    """
    根据 d1 计算 d2 参量。
    
    公式: d2 = d1 - sigma * sqrt(T)
    """
    sig = max(sigma, 1e-4)
    t_sqrt = math.sqrt(max(T, 1e-10))
    return d1 - sig * t_sqrt

def bs_price(S: float, K: float, T: float, r: float, q: float, sigma: float, option_type: str) -> float:
    """
    计算 Black-Scholes 模型下的期权理论权利金价格。
    
    公式:
    Call Price = S * e^(-q*T) * N(d1) - K * e^(-r*T) * N(d2)
    Put Price = K * e^(-r*T) * N(-d2) - S * e^(-q*T) * N(-d1)
    
    :param S: 标的现货价格 (Spot Price)
    :param K: 行权价 (Strike Price)
    :param T: 到期时间 (Time to Expiration in years)
    :param r: 无风险利率 (Risk-free Rate)
    :param q: 年化红利支付率 (Dividend Yield)
    :param sigma: 隐含波动率 (Implied Volatility)
    :param option_type: 期权类型 'CALL' 或 'PUT' (不区分大小写)
    :return: 期权权利金 (Option Price)
    """
    opt_type = option_type.upper()
    if opt_type not in ("CALL", "PUT"):
        logger.error(f"Invalid option_type: {option_type}. Must be 'CALL' or 'PUT'.")
        return 0.0

    # 边界条件
    if S <= 0.0 or K <= 0.0:
        logger.warning(f"Non-positive spot price or strike price: S={S}, K={K}. Returning 0.0.")
        return 0.0

    # 到期极限 T -> 0 时的期权内在价值
    if T <= 1e-6:
        discount_q = math.exp(-q * T)
        discount_r = math.exp(-r * T)
        if opt_type == "CALL":
            return max(S * discount_q - K * discount_r, 0.0)
        else:
            return max(K * discount_r - S * discount_q, 0.0)

    # 极小隐含波动率保护
    sig = max(sigma, 1e-4)

    d1_val = bs_d1(S, K, T, r, q, sig)
    d2_val = bs_d2(d1_val, T, sig)

    discount_q = math.exp(-q * T)
    discount_r = math.exp(-r * T)

    if opt_type == "CALL":
        return S * discount_q * _nd_cdf(d1_val) - K * discount_r * _nd_cdf(d2_val)
    else:
        return K * discount_r * _nd_cdf(-d2_val) - S * discount_q * _nd_cdf(-d1_val)

def bs_greeks(
    S: float, 
    K: float, 
    T: float, 
    r: float, 
    q: float, 
    sigma: float, 
    option_type: str
) -> Dict[str, float]:
    """
    一键求解单档期权的所有核心希腊字母。
    
    :param S: 标的现货价格 (Spot Price)
    :param K: 行权价 (Strike Price)
    :param T: 到期时间 (Time to Expiration in years)
    :param r: 无风险利率 (Risk-free Rate)
    :param q: 年化红利支付率 (Dividend Yield)
    :param sigma: 隐含波动率 (Implied Volatility)
    :param option_type: 'CALL' 或 'PUT' (不区分大小写)
    :return: 包含 {'delta', 'gamma', 'vega', 'theta'} 的字典
    """
    opt_type = option_type.upper()
    if opt_type not in ("CALL", "PUT"):
        logger.error(f"bs_greeks -> Invalid option_type: {option_type}. Must be 'CALL' or 'PUT'.")
        return {'delta': 0.0, 'gamma': 0.0, 'vega': 0.0, 'theta': 0.0}

    # 1. 零现价或零行权价限制
    if S <= 0.0 or K <= 0.0:
        logger.warning(f"bs_greeks -> Non-positive spot price or strike price: S={S}, K={K}. Returning all zeros.")
        return {'delta': 0.0, 'gamma': 0.0, 'vega': 0.0, 'theta': 0.0}

    # 2. 极小到期时间限制 T <= 1e-6 (约 30 秒)
    if T <= 1e-6:
        # Delta 临界收敛值
        discount_q = math.exp(-q * T)
        if S > K:
            delta_val = discount_q if opt_type == "CALL" else 0.0
        elif S < K:
            delta_val = 0.0 if opt_type == "CALL" else -discount_q
        else: # S == K 精确平值
            delta_val = 0.5 * discount_q if opt_type == "CALL" else -0.5 * discount_q
        
        # Gamma, Vega, Theta 临界收敛值归零
        return {
            'delta': delta_val,
            'gamma': 0.0,
            'vega': 0.0,
            'theta': 0.0
        }

    # 3. 极小隐含波动率限制
    sig = max(sigma, 1e-4)

    # 计算 d1, d2
    d1_val = bs_d1(S, K, T, r, q, sig)
    d2_val = bs_d2(d1_val, T, sig)

    # 因子缓存
    discount_q = math.exp(-q * T)
    discount_r = math.exp(-r * T)
    pdf_d1 = _nd_pdf(d1_val)
    t_sqrt = math.sqrt(T)

    # 计算 Delta
    if opt_type == "CALL":
        delta_val = discount_q * _nd_cdf(d1_val)
    else:
        delta_val = -discount_q * _nd_cdf(-d1_val)

    # 计算 Gamma
    # Gamma = (e^(-q * T) * n(d1)) / (S * sigma * sqrt(T))
    gamma_val = (discount_q * pdf_d1) / (S * sig * t_sqrt)

    # 计算 Vega
    # Vega = S * e^(-q * T) * sqrt(T) * n(d1) * 0.01 (1% 变动绝对值)
    vega_val = S * discount_q * t_sqrt * pdf_d1 * 0.01

    # 计算 Theta (日化 Theta，年化公式除以 365)
    # Theta_Call = (1/365) * [ -S * e^(-q*T) * n(d1) * sigma / (2*sqrt(T)) + q * S * e^(-q*T) * N(d1) - r * K * e^(-r*T) * N(d2) ]
    # Theta_Put = (1/365) * [ -S * e^(-q*T) * n(d1) * sigma / (2*sqrt(T)) - q * S * e^(-q*T) * N(-d1) + r * K * e^(-r*T) * N(-d2) ]
    theta_term1 = - (S * discount_q * pdf_d1 * sig) / (2.0 * t_sqrt)
    if opt_type == "CALL":
        theta_term2 = q * S * discount_q * _nd_cdf(d1_val)
        theta_term3 = r * K * discount_r * _nd_cdf(d2_val)
        theta_val = (theta_term1 + theta_term2 - theta_term3) / 365.0
    else:
        theta_term2 = q * S * discount_q * _nd_cdf(-d1_val)
        theta_term3 = r * K * discount_r * _nd_cdf(-d2_val)
        theta_val = (theta_term1 - theta_term2 + theta_term3) / 365.0

    return {
        'delta': delta_val,
        'gamma': gamma_val,
        'vega': vega_val,
        'theta': theta_val
    }

def solve_implied_volatility(
    market_price: float,
    S: float,
    K: float,
    T: float,
    r: float,
    q: float,
    option_type: str,
    max_iterations: int = 100,
    tolerance: float = 1e-6
) -> float:
    """
    使用 Newton-Raphson 求解隐含波动率 (IV)，如果 Newton-Raphson 失败或 Vega 过小，则自动退避采用 Bisection 二分法。
    
    :param market_price: 市场期权权利金真实价格 (Market Option Price)
    :param S: 标的现货价格 (Spot Price)
    :param K: 行权价 (Strike Price)
    :param T: 到期时间 (Time to Expiration in years)
    :param r: 无风险利率 (Risk-free Rate)
    :param q: 年化红利支付率 (Dividend Yield)
    :param option_type: 'CALL' 或 'PUT' (不区分大小写)
    :param max_iterations: 最大迭代次数
    :param tolerance: 精度容差
    :return: 求解出的隐含波动率 (Implied Volatility, e.g. 0.20 代表 20%)
    """
    opt_type = option_type.upper()
    if opt_type not in ("CALL", "PUT"):
        logger.error(f"solve_implied_volatility -> Invalid option_type: {option_type}")
        return 0.0

    # 边界安全保护
    if S <= 0.0 or K <= 0.0 or market_price <= 0.0 or T <= 1e-6:
        return 0.0

    discount_q = math.exp(-q * T)
    discount_r = math.exp(-r * T)

    # 检查套利下限与价格上限
    # 极低波动率下的价格 (内在价值)
    intrinsic_val = bs_price(S, K, T, r, q, 0.0001, opt_type)
    if market_price < intrinsic_val - 1e-4:
        # 低于内在价值，理论上 IV 不存在或为 0
        return 0.0001

    max_val = S * discount_q if opt_type == "CALL" else K * discount_r
    if market_price > max_val + 1e-4:
        # 高于最高可能价格，IV 无穷大，返回极限值 5.0 (500%)
        return 5.0

    # 1. 尝试 Newton-Raphson 算法
    # 初始猜测值
    sigma = 0.30
    for i in range(max_iterations):
        price = bs_price(S, K, T, r, q, sigma, opt_type)
        diff = price - market_price
        if abs(diff) < tolerance:
            return float(sigma)
        
        # 计算标准 Vega (对 sigma 的偏导数，不是 bs_greeks 里的除以 100 后的 Vega)
        d1_val = bs_d1(S, K, T, r, q, sigma)
        pdf_d1 = _nd_pdf(d1_val)
        vega_pure = S * discount_q * math.sqrt(T) * pdf_d1

        # 若 Vega 过小，Newton-Raphson 会发散或除零，跳出并退避到二分法
        if vega_pure < 1e-5:
            break
        
        step = diff / vega_pure
        sigma -= step

        # 如果 sigma 跑出合理区间，跳出并二分
        if sigma <= 0.0001 or sigma >= 10.0:
            break
    else:
        # 如果 Newton-Raphson 收敛，直接返回
        if 0.0001 < sigma < 10.0:
            return float(sigma)

    # 2. Bisection 退避防御二分求解器
    # 搜索区间为 [0.0001, 10.0] (0.01% 到 1000%)
    low = 0.0001
    high = 10.0
    for i in range(max_iterations):
        mid = 0.5 * (low + high)
        price_mid = bs_price(S, K, T, r, q, mid, opt_type)
        diff = price_mid - market_price
        
        if abs(diff) < tolerance or (high - low) < 1e-6:
            return float(mid)
        
        if diff > 0:
            high = mid
        else:
            low = mid

    return float(0.5 * (low + high))

def calculate_greeks(S: float, K: float, T: float, sigma: float, r: float, q: float, option_type: str) -> Dict[str, float]:
    """
    符合 tests/test_gex.py 顺序的希腊字母计算包装器。
    
    :param S: 标的现货价格 (Spot Price)
    :param K: 行权价 (Strike Price)
    :param T: 到期时间 (Time to Expiration in years)
    :param sigma: 隐含波动率 (Implied Volatility)
    :param r: 无风险利率 (Risk-free Rate)
    :param q: 年化红利支付率 (Dividend Yield)
    :param option_type: 'CALL' 或 'PUT' (不区分大小写)
    :return: 包含 {'delta', 'gamma', 'vega', 'theta'} 的字典
    """
    return bs_greeks(S=S, K=K, T=T, r=r, q=q, sigma=sigma, option_type=option_type)
