"""
[Micro Calculators] 市场微观结构不平衡度、交易毒性概率与滚动分位数归一化计算引擎
提供纯内存、高性能、有状态（Stateful）的流式计算接口。不包含任何数据库与网络 I/O。

学术来源:
1. Cont, R., Kukanov, A., & Stoikov, S. (2014). The price impact of order book events. Journal of Financial Econometrics, 12(1), 47-88. (OFI 订单流不平衡理论)
2. Cartea, J., & Jaimungal, S. (2014). Risk-neutral pricing of limit orders and market orders. (OBI 盘口挂单不平衡)
3. Easley, D., Lopez de Prado, M. M., & O’Hara, M. (2012). Flow toxicity and liquidity in a high-frequency world. The Review of Financial Studies, 25(5), 1457-1493. (VPIN 交易量同步毒性概率)
"""

import math
import bisect
import logging
from datetime import datetime
import numpy as np
from typing import List, Tuple, Optional, Dict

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

logger = get_logger("Micro Calculators")


class OFICalculator:
    """
    OFI (Order Flow Imbalance) 内存高频增量状态机计算器。
    通过跟踪一档买卖盘口（L1）的价格与订单量变化，计算订单流在供需层面的不平衡流入。
    
    物理意义: 正数代表主动买盘订单流占优（价格向上推或买盘增加/卖盘撤单），负数代表主动卖盘订单流占优。
    """
    def __init__(self):
        self.prev_bid_price: Optional[float] = None
        self.prev_bid_volume: Optional[int] = None
        self.prev_ask_price: Optional[float] = None
        self.prev_ask_volume: Optional[int] = None

    def reset(self) -> None:
        """重置内部历史状态"""
        self.prev_bid_price = None
        self.prev_bid_volume = None
        self.prev_ask_price = None
        self.prev_ask_volume = None
        logger.info("OFI state has been reset.")

    def update(
        self, 
        bid_price: float, 
        bid_volume: int, 
        ask_price: float, 
        ask_volume: int
    ) -> float:
        """
        接收最新的买一/卖一快照价格与挂单量，输出增量 OFI 变化值 (以股数为单位)。
        
        数学公式:
        Delta_W_bid = 
            - V_bid_t, if P_bid_t > P_bid_t-1
            - V_bid_t - V_bid_t-1, if P_bid_t == P_bid_t-1
            - -V_bid_t-1, if P_bid_t < P_bid_t-1
            
        Delta_W_ask = 
            - -V_ask_t, if P_ask_t > P_ask_t-1
            - V_ask_t-1 - V_ask_t, if P_ask_t == P_ask_t-1
            - V_ask_t-1, if P_ask_t < P_ask_t-1
            
        OFI = Delta_W_bid - Delta_W_ask
        """
        # 盘口异常保护: 交叉/锁盘则判定无效（此保护已在前置 Handler 实施，此处做双重防守）
        if ask_price <= bid_price:
            logger.warning(f"OFI update skipped due to crossed book: Bid={bid_price}, Ask={ask_price}")
            return 0.0

        # 若是第一帧，初始化状态并返回 0.0
        if self.prev_bid_price is None or self.prev_bid_volume is None or \
           self.prev_ask_price is None or self.prev_ask_volume is None:
            self.prev_bid_price = bid_price
            self.prev_bid_volume = bid_volume
            self.prev_ask_price = ask_price
            self.prev_ask_volume = ask_volume
            return 0.0

        # 计算买方流变化 Delta_W_bid
        if bid_price > self.prev_bid_price:
            delta_w_bid = float(bid_volume)
        elif bid_price == self.prev_bid_price:
            delta_w_bid = float(bid_volume - self.prev_bid_volume)
        else:
            delta_w_bid = -float(self.prev_bid_volume)

        # 计算卖方流变化 Delta_W_ask (标准 Cont & Stoikov 2014 形式)
        if ask_price > self.prev_ask_price:
            delta_w_ask = -float(self.prev_ask_volume)
        elif ask_price == self.prev_ask_price:
            delta_w_ask = float(ask_volume - self.prev_ask_volume)
        else:
            delta_w_ask = float(ask_volume)

        # 状态转移
        self.prev_bid_price = bid_price
        self.prev_bid_volume = bid_volume
        self.prev_ask_price = ask_price
        self.prev_ask_volume = ask_volume

        # OFI 为买卖增量净偏差
        ofi_val = delta_w_bid - delta_w_ask
        return ofi_val


class OBICalculator:
    """
    OBI (Order Book Imbalance) 买卖挂单深度不平衡度计算器。
    支持 Level 1 的最优档计算，以及 Level 2/3 的 5档、20档、40档深度加权不平衡度计算。
    """
    @staticmethod
    def calculate_l1(bid_vol: int, ask_vol: int) -> float:
        """
        计算一档买卖盘不平衡度。
        公式: OBI = (V_bid - V_ask) / (V_bid + V_ask)
        物理单位: 归一化比例 (-1.0 到 +1.0)
        """
        denominator = float(bid_vol + ask_vol)
        if denominator <= 0.0:
            return 0.0
        return float(bid_vol - ask_vol) / denominator

    @staticmethod
    def calculate_depth(
        bid_depth: List[Tuple[float, int, int]], 
        ask_depth: List[Tuple[float, int, int]], 
        levels: int = 5
    ) -> float:
        """
        计算多档挂单量加权深度不平衡度。
        :param bid_depth: 买单档位元组列表，格式为: [(Price, Volume, OrderCount), ...] (应已按买单由高到低排序)
        :param ask_depth: 卖单档位元组列表，格式为: [(Price, Volume, OrderCount), ...] (应已按卖单由低到高排序)
        :param levels: 深度档数 (如 5, 20, 40)
        :return: 归一化深度不平衡度值 (-1.0 到 +1.0)
        """
        # 参数边界和类型自适应
        if not bid_depth or not ask_depth or levels <= 0:
            return 0.0

        # 自适应裁剪，防止数组越界
        m_bid = min(levels, len(bid_depth))
        m_ask = min(levels, len(ask_depth))
        m = min(m_bid, m_ask)

        if m <= 0:
            return 0.0

        # 累加买方和卖方在深度 M 内的所有挂单量
        # 元组结构为 (price, volume, order_count)
        sum_bid_vol = sum(float(bid_depth[i][1]) for i in range(m))
        sum_ask_vol = sum(float(ask_depth[i][1]) for i in range(m))

        denominator = sum_bid_vol + sum_ask_vol
        if denominator <= 0.0:
            return 0.0

        return (sum_bid_vol - sum_ask_vol) / denominator


class VPINCalculator:
    """
    VPIN (Volume-Synchronized Probability of Toxicity) 交易毒性概率计算器。
    基于固定成交量桶 (Volume Bucket) 的滚动计算，用于检测订单流中的知情交易（Informed Trading）毒性。
    
    物理意义: 接近 1.0 代表极度不对称的买/卖流挤压，市场流动性遭遇“毒化”；接近 0.0 代表买卖博弈均衡、无信息优势。
    """
    def __init__(self, bucket_volume: int = 10000, num_buckets: int = 50):
        """
        :param bucket_volume: 每个量能桶的规定容量 (如 10,000 股)
        :param num_buckets: 用于滚动的窗口桶数 (N = 50)
        """
        self.bucket_volume: int = bucket_volume
        self.num_buckets: int = num_buckets
        
        # 内存缓冲状态
        self.current_bucket_id: int = 0
        self.current_buy_vol: float = 0.0
        self.current_sell_vol: float = 0.0
        self.accumulated_vol: float = 0.0
        
        # 存储历史桶的交易方向绝对偏差: |V_buy - V_sell| 序列
        self.historical_deviations: List[float] = []

    def reset(self) -> None:
        """重置 VPIN 计算器所有内存状态"""
        self.current_bucket_id = 0
        self.current_buy_vol = 0.0
        self.current_sell_vol = 0.0
        self.accumulated_vol = 0.0
        self.historical_deviations.clear()
        logger.info("VPIN state has been reset.")

    def add_ticker(self, price: float, volume: int, direction: str) -> Optional[float]:
        """
        增量注入单笔逐笔成交明细 (Ticker)。
        
        :param price: 该笔成交价格 (Price)
        :param volume: 该笔成交股数 (Volume)
        :param direction: 交易方向: 'BUY' (外盘主动买), 'SELL' (内盘主动卖), 或 'NEUTRAL' (中性)
        :return: 当填满一个或数个桶时，返回最新滚动的 VPIN 浮点数 (0.0 到 1.0 之间)；若无新桶填满，则返回 None。
        """
        if volume <= 0:
            return None

        # 1. 拆分买卖方向量能 (中性量均分)
        dir_upper = direction.upper()
        if dir_upper == "BUY":
            v_b, v_s = float(volume), 0.0
        elif dir_upper == "SELL":
            v_b, v_s = 0.0, float(volume)
        else: # NEUTRAL 或 其它暗盘
            v_b, v_s = float(volume) * 0.5, float(volume) * 0.5

        v_b_remaining = v_b
        v_s_remaining = v_s
        total_remaining = float(volume)
        
        latest_vpin = None

        # 2. 分桶溢出填充循环 (支持单笔超大成交量横跨多桶情况)
        while total_remaining > 0.0:
            space = self.bucket_volume - self.accumulated_vol
            
            if total_remaining < space:
                # 当前桶可以完全容纳剩余的成交量
                self.current_buy_vol += v_b_remaining
                self.current_sell_vol += v_s_remaining
                self.accumulated_vol += total_remaining
                total_remaining = 0.0
            else:
                # 溢出：需要截断并将当前桶集满打包
                ratio = space / total_remaining
                self.current_buy_vol += v_b_remaining * ratio
                self.current_sell_vol += v_s_remaining * ratio
                
                # 计算当前桶的绝对偏差并记录
                dev = abs(self.current_buy_vol - self.current_sell_vol)
                self.historical_deviations.append(dev)
                
                # 保持滚动窗口大小 N
                if len(self.historical_deviations) > self.num_buckets:
                    self.historical_deviations.pop(0)

                # 当窗口收集满足 N 个桶时，计算最新的 VPIN
                # VPIN = Sum(|V_buy_k - V_sell_k|) / (N * V)
                if len(self.historical_deviations) == self.num_buckets:
                    latest_vpin = sum(self.historical_deviations) / (self.num_buckets * self.bucket_volume)

                # 更新未消耗的剩余成交量
                v_b_remaining -= v_b_remaining * ratio
                v_s_remaining -= v_s_remaining * ratio
                total_remaining -= space
                
                # 初始化开启下一个新桶
                self.current_buy_vol = 0.0
                self.current_sell_vol = 0.0
                self.accumulated_vol = 0.0
                self.current_bucket_id += 1

        return latest_vpin


class QuantileNormalizer:
    """
    30天历史分位数极速归一化工具 (不查库、O(1) 二分查断点设计)。
    用于将盘中实时的绝对微观指标 (如 OFI=150,000, VPIN=0.85)，折算为历史长周期相对分位数 (0.00 到 1.00)。
    """
    def __init__(self):
        # 缓存每个指标的分位数区间断点，提高盘中查找速度
        # 键值为指标名称，值为由 101 个元素组成的升序浮点数列表 (代表 0% 到 100% 分位数)
        self.cdf_cache: Dict[str, List[float]] = {}

    def update_cdf_cache(self, metric_name: str, historical_series: List[float]) -> None:
        """
        使用外部传入的指标历史时序（如过去30天的数据），利用 NumPy 精确计算并刷新 101 档升序百分位断点缓存。
        """
        if not historical_series:
            logger.warning(f"update_cdf_cache -> Empty historical series for '{metric_name}'. Cache not updated.")
            return

        # 利用 numpy.percentile 计算从 0, 1, 2, ..., 100% 的 101 个断点
        arr = np.array(historical_series, dtype=float)
        arr = arr[~np.isnan(arr)] # 移除 NaN 干扰
        if len(arr) == 0:
            logger.warning(f"update_cdf_cache -> All-NaN/empty data for '{metric_name}' after stripping NaN.")
            return

        percentiles = np.linspace(0, 100, 101)
        bins = np.percentile(arr, percentiles).tolist()
        
        self.cdf_cache[metric_name] = bins
        logger.info(f"CDF cache updated for '{metric_name}'. Bins range: [{bins[0]:.4f} to {bins[-1]:.4f}]")

    def get_percentile(self, metric_name: str, current_value: float) -> float:
        """
        将实时绝对数值，利用二分法在 CDF 缓存列表中高速折算为线性插值后的相对历史百分位 (0.00 到 1.00)。
        如果无该指标的 CDF 缓存，则返回默认中性值 0.50。
        """
        bins = self.cdf_cache.get(metric_name)
        if not bins:
            return 0.50  # 无缓存时的降级默认值

        # NaN 输入保护
        if math.isnan(current_value):
            return 0.50

        # 二分查找
        idx = bisect.bisect_left(bins, current_value)
        if idx <= 0:
            return 0.0
        if idx >= len(bins):
            return 1.0

        # 精确线性插值换算
        lower_val, upper_val = bins[idx-1], bins[idx]
        lower_pct = (idx - 1) / 100.0
        
        if upper_val == lower_val:
            return lower_pct
        
        fraction = (current_value - lower_val) / (upper_val - lower_val)
        return float(lower_pct + (fraction * 0.01))
