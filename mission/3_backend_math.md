# QQQ 期权 GEX & 市场微观结构系统任务书：纯数学计算引擎 (backend/math_engines)

本任务书详细定义了 **QQQ 期权 GEX & 市场微观结构分析系统** 中纯数学计算引擎（Math Engines）的规格说明。此模块处于系统计算金字塔的底层，负责提供高精度、高频且无 I/O 阻塞的纯粹数理计算。

---

## 零、模块概述与架构职责

数学计算模块位于后端的核心计算层，其设计生命线为：**“绝对无 I/O 污染（Pure Functions & Zero-IO Dependency）”**。这意味着该模块下的所有文件在物理上：
*   **不导入也不连接** 任何数据库（如 DuckDB）或外部网络连接。
*   **不直接读取** 外部配置文件或进行系统级别的调用。
*   所有计算函数均设计为**确定性纯函数**（输入相同的参数，必然返回完全相同且高精度的结果），使得它们天然对单元测试极其友好，计算响应控制在微秒级（$\mu s$）。

### 1. 模块数据拓扑与调用流
```mermaid
graph TD
    subgraph 回调接收与清洗 (Futu Callback Handlers)
        TB[book_handler.py]
        TT[ticker_handler.py]
        TQ[quote_handler.py]
    end

    subgraph 纯数学计算引擎 (backend/math_engines/)
        BC[micro_calculators.py]
        BS[bs_greeks.py]
        GEX[gex_model.py]
    end

    subgraph 数据存储与对齐 (Data & State)
        DB[(DuckDB storage.db)]
        DF[30天分位数滚动计算]
    end

    TB -->|实时盘口| BC
    TT -->|增量逐笔| BC
    BC -->|实时不平衡度| DB
    DF -->|滚动指标| BC
    
    TQ -->|现价/期权链| GEX
    GEX -->|调用 B-S 算子| BS
    GEX -->|GEX分布/零点能级| DB
```

---

## 一、`backend/math_engines/bs_greeks.py` 规格说明

### 1.1 物理路径与单一职责
*   **物理路径**：`backend/math_engines/bs_greeks.py`
*   **单一职责（SRP）**：基于标准 Black-Scholes 连续股息分析模型，计算期权全套希腊字母（Delta、Gamma、Vega、Theta）。
    *   **必须做**：提供极速、无分配、零外部库依赖（支持 SciPy 及纯 math.erf 双模）的单期权 Greeks 精确求解。
    *   **绝对禁止**：禁止在此文件中解析期权代码、进行期权链累加，或直接处理 pandas DataFrame。

### 1.2 接口与类定义
```python
from typing import Dict, Union

def bs_d1(S: float, K: float, T: float, r: float, q: float, sigma: float) -> float:
    """
    计算 Black-Scholes 模型的 d1 参量。
    
    :param S: 标的现货价格 (Spot Price)
    :param K: 期权行权价 (Strike Price)
    :param T: 年化到期时间 (Time to Expiration in years)
    :param r: 无风险利率 (Risk-free Rate, e.g. 0.05 代表 5%)
    :param q: 标的年化股息率 (Dividend Yield, QQQ e.g. 0.006 代表 0.6%)
    :param sigma: 隐含波动率 (Implied Volatility, e.g. 0.2 代表 20%)
    :return: d1 值的浮点数
    """
    pass

def bs_d2(d1: float, T: float, sigma: float) -> float:
    """
    根据 d1 计算 d2 参量。
    """
    pass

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
    
    :param option_type: 'CALL' 或 'PUT' (不区分大小写)
    :return: 包含 {'delta', 'gamma', 'vega', 'theta'} 的字典
    """
    pass
```

### 1.3 核心数学公式与算法实现指南

#### 1. Black-Scholes 经典方程
根据 Black-Scholes 股息调整模型，定义以下核心计算：

##### d1 参量公式：
$$ d_1 = \frac{\ln\left(\frac{S}{K}\right) + \left(r - q + \frac{\sigma^2}{2}\right) T}{\sigma \sqrt{T}} $$

##### d2 参量公式：
$$ d_2 = d_1 - \sigma \sqrt{T} $$

其中，标准正态分布的累积概率分布函数（CDF）记为 $N(x)$，其概率密度函数（PDF）记为 $n(x)$：
$$ n(x) = \frac{1}{\sqrt{2\pi}} e^{-\frac{x^2}{2}} $$
$$ N(x) = \frac{1}{2} \left[1 + \text{erf}\left(\frac{x}{\sqrt{2}}\right)\right] $$

#### 2. 各希腊字母分析解
*   **Delta ($\Delta$)**：
    $$ \Delta_{\text{Call}} = e^{-q T} N(d_1) $$
    $$ \Delta_{\text{Put}} = -e^{-q T} N(-d_1) = e^{-q T} (N(d_1) - 1) $$
*   **Gamma ($\Gamma$)**（看涨与看跌完全相同）：
    $$ \Gamma = \frac{e^{-q T} n(d_1)}{S \sigma \sqrt{T}} $$
*   **Vega ($\nu$)**（看涨与看跌完全相同，此公式求得的是变动 1% 的绝对值，需乘以 0.01）：
    $$ \text{Vega} = S e^{-q T} \sqrt{T} n(d_1) \times 0.01 $$
*   **Theta ($\theta$)**（日化 Theta，原年化公式需除以 365）：
    $$ \theta_{\text{Call}} = \frac{1}{365} \left[ -\frac{S e^{-q T} n(d_1) \sigma}{2 \sqrt{T}} + q S e^{-q T} N(d_1) - r K e^{-r T} N(d_2) \right] $$
    $$ \theta_{\text{Put}} = \frac{1}{365} \left[ -\frac{S e^{-q T} n(d_1) \sigma}{2 \sqrt{T}} - q S e^{-q T} N(-d_1) + r K e^{-r T} N(-d_2) \right] $$

#### 3. 极速纯 Python 无外部依赖实现
为保证计算效率且不强依赖 `scipy`，使用内置的 `math.erf` 实现正态分布：

```python
import math

SQRT_TWO_PI = math.sqrt(2.0 * math.pi)

def _nd_pdf(x: float) -> float:
    """标准正态分布概率密度函数 (PDF)"""
    return math.exp(-0.5 * x * x) / SQRT_TWO_PI

def _nd_cdf(x: float) -> float:
    """标准正态分布累积分布函数 (CDF)"""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))
```

### 1.4 极端边界处理与风控防御

> [!WARNING]
> 对于 0DTE 期权，在交易日的最后一小时乃至最后数分钟，年化到期时间 $T \to 0$。此时 $\sqrt{T}$ 处于分母位置，会导致浮点数溢出或 `NaN`（零除错误）。系统必须实施以下极值熔断。

1.  **极小到期时间限制（$T \le 10^{-6}$，相当于小于 30 秒）**：
    *   **Delta 临界收敛值**：
        *   若 $S > K$，则 $\Delta_{\text{Call}} \to e^{-q T} \approx 1.0$，$\Delta_{\text{Put}} \to 0.0$。
        *   若 $S < K$，则 $\Delta_{\text{Call}} \to 0.0$，$\Delta_{\text{Put}} \to -e^{-q T} \approx -1.0$。
        *   若 $S = K$（精确平值），则 $\Delta_{\text{Call}} \to 0.5 e^{-q T}$，$\Delta_{\text{Put}} \to -0.5 e^{-q T}$。
    *   **Gamma、Vega、Theta 临界收敛值**：直接归零。即：$\Gamma \to 0.0$，$\text{Vega} \to 0.0$，$\theta \to 0.0$（平值点处虽有无穷大脉冲，但在对冲汇总中作平滑归零处理）。
2.  **极小隐含波动率限制（$\sigma \le 10^{-4}$，相当于波动率小于 0.01%）**：
    *   直接将 $\sigma$ 强制截断至微小边界 $10^{-4}$，防止在计算 $d_1$ 时出现除以零错误。
3.  **零现价或零行权价限制（$S \le 0$ 或 $K \le 0$）**：
    *   若输入非正数，立刻引发错误并打印，不予计算，直接返回全 `0.0` 字典。

---

## 二、`backend/math_engines/micro_calculators.py` 规格说明

### 2.1 物理路径与单一职责
*   **物理路径**：`backend/math_engines/micro_calculators.py`
*   **单一职责（SRP）**：实现市场高频微观结构指标（OFI、OBI、VPIN）的基础切片与聚合计算，同时对时序指标提供 DuckDB 滚动历史分位数转换映射。
    *   **必须做**：设计内存级高频增量滚动状态机，确保在每帧 L2 行情与 Ticker 推送过来时，实现 $O(1)$ 级算力开销的指标生成。
    *   **绝对禁止**：禁止在此文件中发起数据库持久化 `INSERT` 动作，也不得包含断线重连或富途 API 原生请求逻辑。

### 2.2 接口与类定义
```python
from typing import List, Tuple, Optional, Dict
import pandas as pd

class OFICalculator:
    """
    OFI (Order Flow Imbalance) 内存高频计算器
    保持一阶前向状态，输出增量不平衡量
    """
    def __init__(self):
        self.prev_bid_price: Optional[float] = None
        self.prev_bid_volume: Optional[int] = None
        self.prev_ask_price: Optional[float] = None
        self.prev_ask_volume: Optional[int] = None

    def update(
        self, 
        bid_price: float, 
        bid_volume: int, 
        ask_price: float, 
        ask_volume: int
    ) -> float:
        """
        接收最新的买一/卖一快照，输出增量 OFI 变化值。
        """
        pass

class OBICalculator:
    """
    OBI (Order Book Imbalance) 买卖盘排队不平衡度计算器
    支持 L1 及 5档、20档、40档深度计算
    """
    @staticmethod
    def calculate_l1(bid_vol: int, ask_vol: int) -> float:
        """计算 L1 级不平衡度 (-1.0 ~ +1.0)"""
        pass

    @staticmethod
    def calculate_depth(
        bid_depth: List[Tuple[float, int, int]], 
        ask_depth: List[Tuple[float, int, int]], 
        levels: int = 5
    ) -> float:
        """
        计算多档挂单量加权深度不平衡度
        :param bid_depth: 买单档位元组列表 [(Price, Volume, OrderCount), ...]
        :param ask_depth: 卖单档位元组列表 [(Price, Volume, OrderCount), ...]
        :param levels: 深度档数 (e.g., 5, 20, 40)
        """
        pass

class VPINCalculator:
    """
    VPIN (Volume-Synchronized Probability of Toxicity) 毒性概率计算器
    基于固定成交量桶 (Volume Bucket) 的滚动计算
    """
    def __init__(self, bucket_volume: int = 10000, num_buckets: int = 50):
        self.bucket_volume: int = bucket_volume
        self.num_buckets: int = num_buckets
        
        # 内存缓冲状态
        self.current_bucket_id: int = 0
        self.current_buy_vol: float = 0.0
        self.current_sell_vol: float = 0.0
        self.accumulated_vol: float = 0.0
        
        # 存储历史桶的交易方向绝对偏差: |V_buy - V_sell| 序列
        self.historical_deviations: List[float] = []

    def add_ticker(self, price: float, volume: int, direction: str) -> Optional[float]:
        """
        增量注入逐笔成交明细
        :param direction: "BUY" / "SELL" / "NEUTRAL"
        :return: 当新桶填满时返回最新 VPIN 浮点数 (0.0 ~ 1.0)，否则返回 None
        """
        pass

class QuantileNormalizer:
    """
    30天历史分位数极速归一化工具 (不查库设计)
    """
    def __init__(self):
        # 缓存每个指标的分位数区间断点，提高盘中 $O(1)$ 查找速度
        # 键值为指标名称，值为由 101 个元素组成的升序浮点数列表 (代表 0% 到 100% 分位数)
        self.cdf_cache: Dict[str, List[float]] = {}

    def update_cdf_cache(self, metric_name: str, historical_series: List[float]) -> None:
        """
        使用过去30天的数据，重新生成并缓存该指标的 100 档分位数临界点
        """
        pass

    def get_percentile(self, metric_name: str, current_value: float) -> float:
        """
        将实时绝对数值，高速折算为历史相对分位数
        :return: 归一化分位数 (0.00 ~ 1.00)
        """
        pass
```

### 2.3 核心数学公式与算法实现指南

#### 1. OFI 状态推导公式
OFI 用于捕获订单簿一阶最优档位供给与需求的净变化率。
设 $t$ 时刻买一价格为 $P_{\text{bid}, t}$，买一挂单量为 $V_{\text{bid}, t}$；卖一价格为 $P_{\text{ask}, t}$，卖一挂单量为 $V_{\text{ask}, t}$。

##### 买方供给流变化量 $\Delta W_{\text{bid}, t}$：
$$ \Delta W_{\text{bid}, t} = \begin{cases} V_{\text{bid}, t}, & \text{若 } P_{\text{bid}, t} > P_{\text{bid}, t-1} \\ V_{\text{bid}, t} - V_{\text{bid}, t-1}, & \text{若 } P_{\text{bid}, t} = P_{\text{bid}, t-1} \\ -V_{\text{bid}, t-1}, & \text{若 } P_{\text{bid}, t} < P_{\text{bid}, t-1} \end{cases} $$

##### 卖方供给流变化量 $\Delta W_{\text{ask}, t}$：
$$ \Delta W_{\text{ask}, t} = \begin{cases} -V_{\text{ask}, t}, & \text{若 } P_{\text{ask}, t} > P_{\text{ask}, t-1} \\ V_{\text{ask}, t-1} - V_{\text{ask}, t}, & \text{若 } P_{\text{ask}, t} = P_{\text{ask}, t-1} \\ V_{\text{ask}, t-1}, & \text{若 } P_{\text{ask}, t} < P_{\text{ask}, t-1} \end{cases} $$

##### OFI 增量值：
$$ OFI_t = \Delta W_{\text{bid}, t} - \Delta W_{\text{ask}, t} $$

```python
# OFICalculator 核心 update 逻辑
def update(self, bid_p: float, bid_v: int, ask_p: float, ask_v: int) -> float:
    if self.prev_bid_price is None:
        self.prev_bid_price, self.prev_bid_volume = bid_p, bid_v
        self.prev_ask_price, self.prev_ask_volume = ask_p, ask_v
        return 0.0

    # 买方状态
    if bid_p > self.prev_bid_price:
        delta_w_bid = bid_v
    elif bid_p == self.prev_bid_price:
        delta_w_bid = bid_v - self.prev_bid_volume
    else:
        delta_w_bid = -self.prev_bid_volume

    # 卖方状态
    if ask_p > self.prev_ask_price:
        delta_w_ask = -ask_v
    elif ask_p == self.prev_ask_price:
        delta_w_ask = self.prev_ask_volume - ask_v
    else:
        delta_w_ask = self.prev_ask_volume

    # 状态转移
    self.prev_bid_price, self.prev_bid_volume = bid_p, bid_v
    self.prev_ask_price, self.prev_ask_volume = ask_p, ask_v

    return float(delta_w_bid - delta_w_ask)
```

#### 2. OBI 深度挂单不平衡度公式
$$ OBI_{\text{Depth}} = \frac{\sum_{i=1}^M V_{\text{bid}, i} - \sum_{i=1}^M V_{\text{ask}, i}}{\sum_{i=1}^M V_{\text{bid}, i} + \sum_{i=1}^M V_{\text{ask}, i}} \quad (M \in \{1, 5, 20, 40\}) $$

#### 3. VPIN 交易毒性分桶聚合算法
设桶容量为 $V$。对于每一笔交易量为 $v_i$ 且价格为 $p_i$ 的 Ticker：
1.  **成交拆分（根据 `direction` 标签进行中性暗盘平分）**：
    *   若 `direction` 为 `"BUY"`：买方量 $v_i^{\text{buy}} = v_i$，卖方量 $v_i^{\text{sell}} = 0$。
    *   若 `direction` 为 `"SELL"`：买方量 $v_i^{\text{buy}} = 0$，卖方量 $v_i^{\text{sell}} = v_i$。
    *   若 `direction` 为 `"NEUTRAL"`：买卖均分 $v_i^{\text{buy}} = 0.5 \times v_i$，$v_i^{\text{sell}} = 0.5 \times v_i$。
2.  **分桶溢出填充逻辑**：
    *   由于 Ticker 成交量是离散的（如单笔 3500 股），往往无法刚好凑齐 $V=10000$ 的整数。必须将成交划入当前桶，溢出部分自动截断，并传递填充至下一个新桶。
    *   设当前桶还差 $V_{\text{rem}}$ 容量：
        *   若 $v_i < V_{\text{rem}}$：当前桶直接吸收 $v_i$，更新：
            $$ V^{\text{buy}}_{\tau} = V^{\text{buy}}_{\tau} + v_i^{\text{buy}} $$
            $$ V^{\text{sell}}_{\tau} = V^{\text{sell}}_{\tau} + v_i^{\text{sell}} $$
        *   若 $v_i \ge V_{\text{rem}}$：将该 Ticker按比例拆分。
            *   比例因子 $f = \frac{V_{\text{rem}}}{v_i}$。
            *   当前桶填充 $f \times v_i^{\text{buy}}$ 和 $f \times v_i^{\text{sell}}$。此时当前桶正好集满。
            *   **计算当前桶的绝对偏差**：$D_{\tau} = |V^{\text{buy}}_{\tau} - V^{\text{sell}}_{\tau}|$ 并压入历史数组。
            *   计算最新的 VPIN 滚动输出值：
                $$ VPIN = \frac{\sum_{k=1}^N D_k}{N \cdot V} $$
            *   **开启新一轮桶**：将剩余未耗完的份额 $(1-f) \times v_i^{\text{buy}}$ 和 $(1-f) \times v_i^{\text{sell}}$，注入下一任初始化空桶，作为其期初底值。

```python
# VPINCalculator 核心分桶溢出处理
def add_ticker(self, price: float, volume: int, direction: str) -> Optional[float]:
    # 1. 拆分买卖方向
    if direction == "BUY":
        v_b, v_s = float(volume), 0.0
    elif direction == "SELL":
        v_b, v_s = 0.0, float(volume)
    else:  # NEUTRAL
        v_b, v_s = float(volume) * 0.5, float(volume) * 0.5

    remaining_space = self.bucket_volume - self.accumulated_vol

    if volume < remaining_space:
        # 当前桶装得下
        self.current_buy_vol += v_b
        self.current_sell_vol += v_s
        self.accumulated_vol += volume
        return None
    else:
        # 溢出，需要切割
        ratio = remaining_space / volume
        self.current_buy_vol += v_b * ratio
        self.current_sell_vol += v_s * ratio
        
        # 集满，打包当前桶
        dev = abs(self.current_buy_vol - self.current_sell_vol)
        self.historical_deviations.append(dev)
        if len(self.historical_deviations) > self.num_buckets:
            self.historical_deviations.pop(0)

        # 计算最新的 VPIN
        current_vpin = None
        if len(self.historical_deviations) == self.num_buckets:
            current_vpin = sum(self.historical_deviations) / (self.num_buckets * self.bucket_volume)

        # 开启新桶并注入剩余量
        left_ratio = 1.0 - ratio
        self.current_buy_vol = v_b * left_ratio
        self.current_sell_vol = v_s * left_ratio
        self.accumulated_vol = float(volume) * left_ratio
        self.current_bucket_id += 1
        
        return current_vpin
```

#### 4. 30天历史分位数归一化与快速 CDF 算法
为降低高频查询对 DuckDB 的性能损耗，在 `QuantileNormalizer` 中使用基于 **Cdf-Cache** 的二分法：
1.  **离线基准生成（由后台调度器每 5 分钟轮询触发一次 DuckDB 刷新缓存）**：
    *   利用 DuckDB 窗口函数，提取过去 30 天该指标（如 `ofi`）的历史序列并进行百分位排序。
    *   使用 numpy 等价物，将此序列切分为 101 个临界区间值（代表分位数从 0.00, 0.01, 0.02 到 1.00）。
2.  **在线 $O(1)$ 归一化求解（盘中高频微秒级求值）**：
    *   取得实时绝对值 `current_value`。
    *   在对应的列表 `self.cdf_cache[metric_name]` 中执行**二分查找（Binary Search / bisect）**：
        ```python
        import bisect
        
        def get_percentile(self, metric_name: str, current_value: float) -> float:
            bins = self.cdf_cache.get(metric_name)
            if not bins:
                return 0.50  # 默认中性值
            # 查出位置
            idx = bisect.bisect_left(bins, current_value)
            if idx <= 0:
                return 0.0
            if idx >= len(bins):
                return 1.0
            # 线性插值映射
            lower_val, upper_val = bins[idx-1], bins[idx]
            lower_pct = (idx - 1) / 100.0
            if upper_val == lower_val:
                return lower_pct
            
            # 精确比例换算
            fraction = (current_value - lower_val) / (upper_val - lower_val)
            return lower_pct + (fraction * 0.01)
        ```

### 2.4 极端边界处理与异常自愈

1.  **除零熔断机制（Crossed/Zero Book & Volume Vacuum）**：
    *   在计算 OBI 时，如果挂盘出现真空，分母 $V_{\text{bid}} + V_{\text{ask}} = 0$，则直接捕获异常，OBI 输出归零。
    *   在极速行情下触发盘口锁定 $Ask_1 \le Bid_1$ 时，计算出来的不平衡度不可靠。此异常由 Handler 直接在入参前进行“熔断丢弃”（参见 [method.md#L415-L420](file:///d:/kc/Desktop/OrderFlowTrade/method.md#L415-L420)），不传给此计算器。
2.  **VPIN 桶启动真空溢出**：
    *   在系统冷启动的最初几分钟，成交量尚未凑齐第一个桶，VPIN 无法计算。此时 `add_ticker` 返回 `None`，上游逻辑必须妥善接住 `None` 并让 UI 显示 `⏳ 填充中` 样式，绝不能向后传递导致其他公式崩坏。

---

## 三、`backend/math_engines/gex_model.py` 规格说明

### 3.1 物理路径与单一职责
*   **物理路径**：`backend/math_engines/gex_model.py`
*   **单一职责（SRP）**：负责 0DTE 期权链数据解析，计算平值隐波偏置因子（ATM IV Shift Factor），重算全链隐含波动率并最终汇总输出行权价分布上的 GEX（Gamma Exposure）曲线与 Gamma Flip（零对冲翻转能级）精确交点。
    *   **必须做**：实现行权价的强正则提取、IV Shift 修正因子的比率映射、多空期权在特定股价下的 Gamma 对冲敞口加权，以及零点零线区间的高精度二分数值搜索。
    *   **绝对禁止**：禁止在此文件中包含多设备 WebSocket 广播与 WeChat 消息队列分段拼装等网络传输层逻辑。

### 3.2 接口与类定义
```python
import re
import pandas as pd
from typing import Tuple, Dict, Any, List, Optional

class GexModel:
    """
    期权 Gamma 敞口计算与对冲结构模型
    """
    # 匹配 Futu US Option 格式: QQQYYMMDDC/P行权价*1000
    # 例如: US.QQQ260626C450000 ➔ 看涨 (C), 提取行权价 450000 -> 450.0
    OPTION_CODE_PATTERN = re.compile(r"^US\.QQQ\d{6}([CP])(\d+)$")

    @classmethod
    def parse_strike_and_type(cls, option_code: str) -> Optional[Tuple[float, str]]:
        """
        静态强正则解析方法
        :param option_code: 富途期权合约代码，如 'US.QQQ260626C450000'
        :return: 元组 (行权价float, 类型'CALL'/'PUT')，若解析失败返回 None
        """
        pass

    @staticmethod
    def calculate_atm_iv_shift(
        option_chain_df: pd.DataFrame, 
        spot_price: float, 
        pre_market_base_ivs: Dict[float, float]
    ) -> float:
        """
        寻找平值 (ATM) 周边 5 档 0DTE 合约，计算隐含波动率盘中实时偏离因子
        :param option_chain_df: 含有 'option', 'iv' 字段的 DataFrame
        :param spot_price: QQQ 现货最新价 S
        :param pre_market_base_ivs: 盘前预存的行权价->基准IV字典
        :return: 隐波漂移校准因子 (IV_Shift_Factor)
        """
        pass

    def calculate_gex_profile(
        self, 
        option_chain_df: pd.DataFrame, 
        spot_price: float, 
        r: float, 
        q: float, 
        iv_shift_factor: float = 1.0,
        simulated_spot_shift_pct: float = 0.0,
        simulated_iv_shift_pct: float = 0.0
    ) -> pd.DataFrame:
        """
        计算全链 Gamma 敞口分布
        
        :param option_chain_df: 输入原始期权链，内含 'option', 'open_interest', 'iv' 字段
        :param iv_shift_factor: 当前计算出的盘中 IV Shift 校准系数
        :param simulated_spot_shift_pct: 调试控制台偏置：模拟股价百分比变化（如 +0.02 代表 QQQ 上涨 2%）
        :param simulated_iv_shift_pct: 调试控制台偏置：模拟隐波百分比变化（如 -0.10 代表全链隐波暴降 10%）
        :return: 包含 ['strike', 'call_gex', 'put_gex', 'total_gex', 'raw_gamma'] 的高精度 DataFrame
        """
        pass

    def find_gamma_flip_point(
        self, 
        gex_profile_df: pd.DataFrame
    ) -> float:
        """
        高精度搜索做市商 Gamma 多空对冲天平翻转零点 (Gamma Flip Line)
        :return: 零对冲能级对应的 QQQ 股价 (Float)
        """
        pass
```

### 3.3 核心数学公式与算法实现指南

#### 1. 0DTE 正则解析器 (Regex Extractor)
富途美股期权统一带有唯一标示符前缀 `'US.QQQ'`。行权价在 `'C'` 或 `'P'` 之后，放大了一千倍（乘以 1000）。
```python
# 示例解析函数
@classmethod
def parse_strike_and_type(cls, option_code: str) -> Optional[Tuple[float, str]]:
    match = cls.OPTION_CODE_PATTERN.match(option_code)
    if not match:
        return None
    opt_type_char, strike_scaled_str = match.groups()
    opt_type = "CALL" if opt_type_char == "C" else "PUT"
    strike_price = float(strike_scaled_str) / 1000.0
    return strike_price, opt_type
```

#### 2. IV 偏移因子自适应修正 ($IV\_Shift\_Factor$)
盘中由于尾盘隐波坍缩（IV Crush）或高空突发行情，偏离平值（ATM）较远处的隐波报价多呈钝化状态。为此，系统需实时求取最靠近现价的 5 个平值行权价，并计算其当前真实 IV 与盘前静态 IV 的均值比率，充当缩放比例尺。

##### 隐波偏移比率计算公式：
$$ IV\_Shift\_Factor = \frac{\sum_{j=1}^{5} \sigma^{\text{real}}_{j}}{\sum_{j=1}^{5} \sigma^{\text{pre}}_{j}} $$

其中，这 5 个 Strike 的选取逻辑如下：
1.  计算当前 QQQ 现价 $S$。
2.  对所有 0DTE 出现的 unique 行权价进行升序排序。
3.  利用 `bisect` 定位，找出与 $S$ 差值绝对值最小的 Strike $K_{\text{ATM}}$。
4.  向上取 2 个 Strike（$K_{\text{ATM}+1}$、$K_{\text{ATM}+2}$），向下取 2 个 Strike（$K_{\text{ATM}-1}$、$K_{\text{ATM}-2}$），组成 5 档平值行权价集合。
5.  应用：此后计算非平值 Strike 的隐含波动率时，若发生盘中剧震或调试控制台产生拖拽，则全链 IV 修正为：
    $$ \sigma^{\text{scaled}}_{i} = \sigma^{\text{base}}_{i} \times IV\_Shift\_Factor \times (1 + \text{simulated\_iv\_shift\_pct}) $$

#### 3. 做市商 GEX 敞口汇总计算模型 (Squeezemetrics Assumptions)
为了量化做市商在现货市场进行对冲而产生的反馈压力，我们基于 Squeezemetrics 的做市商对冲盘天平假设（散户买入 Call ➔ 做市商卖出 Call ➔ 做市商持有多头 Delta 并持有正 Gamma ➔ 做市商对冲行为是“高抛低吸”，平抑波动。散户买入 Put ➔ 做市商卖出 Put ➔ 做市商持有空头 Delta 并持有负 Gamma ➔ 做市商对冲行为是“追涨杀跌”，放大波动）。

##### 认购期权单个行权价 Gamma 敞口（Call GEX）：
$$ GEX_{\text{Call}, i} = OI_i \times \Gamma_{i} \times S^2 \times 0.5 \times 100 $$

##### 认沽期权单个行权价 Gamma 敞口（Put GEX）：
$$ GEX_{\text{Put}, i} = -OI_i \times \Gamma_{i} \times S^2 \times 0.5 \times 100 $$

##### 单档行权价总 Gamma 敞口：
$$ GEX_{\text{Total}, i} = GEX_{\text{Call}, i} + GEX_{\text{Put}, i} $$

*   **参数物理意义与乘数**：
    *   $OI_i$ 为该期权日内的未平仓合约量 (Open Interest)。
    *   $\Gamma_{i}$ 为通过 [bs_greeks.py](file:///d:/kc/Desktop/OrderFlowTrade/backend/math_engines/bs_greeks.py) 计算出的单腿 Gamma 希腊字母。
    *   $S$ 为 QQQ 的标的当前价格（计算时需带入受滑动条控制的偏置价格 $S \times (1 + \text{simulated\_spot\_shift\_pct})$）。
    *   $0.5$ 因子反映了 Squeezemetrics 的零售多空倾向折算比率。
    *   $100$ 是标准美股期权合约乘数（1 张期权合约 = 100 股现货）。

```python
# gex_model.py 核心敞口重算循环框架
import numpy as np

def calculate_gex_profile(
    self, 
    option_chain_df: pd.DataFrame, 
    spot_price: float, 
    r: float, 
    q: float, 
    iv_shift_factor: float = 1.0,
    simulated_spot_shift_pct: float = 0.0,
    simulated_iv_shift_pct: float = 0.0
) -> pd.DataFrame:
    # 模拟偏置注入
    S = spot_price * (1.0 + simulated_spot_shift_pct)
    
    # 提取行权价与类型
    parsed_results = [self.parse_strike_and_type(code) for code in option_chain_df['option']]
    
    strikes = []
    option_types = []
    for res in parsed_results:
        if res is None:
            strikes.append(np.nan)
            option_types.append(None)
        else:
            strikes.append(res[0])
            option_types.append(res[1])
            
    df = option_chain_df.copy()
    df['strike'] = strikes
    df['type'] = option_types
    df = df.dropna(subset=['strike', 'type'])
    
    call_gex_list = []
    put_gex_list = []
    raw_gamma_list = []
    
    for _, row in df.iterrows():
        # IV 校准缩放
        base_iv = row.get('base_iv', row['iv'])  # 若无 pre_market 备份则采用当前值作为基准
        sigma_scaled = base_iv * iv_shift_factor * (1.0 + simulated_iv_shift_pct)
        
        # 边界修剪 (IV <= 0.01% 直接归零 Gamma)
        if sigma_scaled <= 0.0001:
            gamma = 0.0
        else:
            # 调用底层纯 BS 算子
            greeks = bs_greeks(S=S, K=row['strike'], T=row['T'], r=r, q=q, sigma=sigma_scaled, option_type=row['type'])
            gamma = greeks['gamma']
            
        # 针对深虚值期权 (Delta 极靠边缘 [0.0, 0.02) 和 (0.98, 1.0]) 强制 Gamma Clipping 防噪声
        delta_val = greeks.get('delta', 0.5) if sigma_scaled > 0.0001 else 0.0
        abs_delta = abs(delta_val)
        if abs_delta < 0.02 or abs_delta > 0.98:
            gamma = 0.0
            
        raw_gamma_list.append(gamma)
        
        # Squeezemetrics GEX 核心测算
        oi = row['open_interest']
        gex_val = oi * gamma * (S ** 2) * 0.5 * 100.0
        
        if row['type'] == 'CALL':
            call_gex_list.append(gex_val)
            put_gex_list.append(0.0)
        else:
            call_gex_list.append(0.0)
            put_gex_list.append(-gex_val)
            
    df['raw_gamma'] = raw_gamma_list
    df['call_gex'] = call_gex_list
    df['put_gex'] = put_gex_list
    df['total_gex'] = df['call_gex'] + df['put_gex']
    
    # 聚合并按行权价升序排列输出
    grouped = df.groupby('strike')[['call_gex', 'put_gex', 'total_gex']].sum().reset_index()
    return grouped
```

#### 4. Gamma Flip 零点高精度数值搜索逻辑
由于离散的行权价之间可能并不正好存在 $Total\_GEX = 0$ 的点。系统必须定义股价 $S^*$，在这个股价下，全链做市商的总 Gamma 敞口刚好为 $0$。

##### 目标函数定义：
$$ f(\tilde{S}) = \sum_{i} GEX_i(\tilde{S}) $$

我们需要在区间 $[0.9 \times S_{\text{current}}, 1.1 \times S_{\text{current}}]$ 内搜索得到：
$$ f(S^*) = 0 $$

##### 寻找零点的二分迭代搜索算法：
1.  设定左边界 $S_{\text{left}} = 0.9 \times S_{\text{current}}$，右边界 $S_{\text{right}} = 1.1 \times S_{\text{current}}$。
2.  评估目标函数两端的值：$f(S_{\text{left}})$ 和 $f(S_{\text{right}})$。
    *   若 $f(S_{\text{left}}) \times f(S_{\text{right}}) > 0$，说明该价格区间内不存在 Gamma 翻转点（做市商全盘正 Gamma 锁死或全盘负 Gamma 爆表），此时直接返回 QQQ 历史翻转点或返回 `0.0`，并不在 UI 渲染零点标志线。
3.  若存在异号：
    *   开始二分迭代（最大迭代 50 次，高精度容差 $10^{-4}$）：
        *   令 $S_{\text{mid}} = 0.5 \times (S_{\text{left}} + S_{\text{right}})$。
        *   计算中点处的总 GEX：$y_{\text{mid}} = f(S_{\text{mid}})$。
        *   若 $|y_{\text{mid}}| < 10^{-4}$ 且 $|S_{\text{left}} - S_{\text{right}}| < 10^{-4}$，退出循环，返回 $S_{\text{mid}}$。
        *   若 $f(S_{\text{left}}) \times y_{\text{mid}} < 0$，说明零点在左半区，置 $S_{\text{right}} = S_{\text{mid}}$。
        *   否则，说明在右半区，置 $S_{\text{left}} = S_{\text{mid}}$。
4.  最终收敛返回的 $S^*$ 即为精确的 **Gamma Flip Zero Line**。

---

## 四、异常、噪音过滤与数学安全防御

纯数学计算模块需要高频运行在实时行情数据流之下，任何未捕获的脏数据、零数据均会导致系统计算崩溃或触发不必要的警报推送。

### 1. Greeks 异常数据剃刀
*   **做市商报价非理性真空**：
    开盘竞价期间（09:30-09:35）由于缺乏对手盘，Futu API 可能会将隐含波动率 $IV$ 返回为 `0`。B-S Greeks 引擎检测到 $IV \le 0.01\%$ 时，必须触发**零阻截**，不计算也不累加对应合约的 $\Gamma$ 敞口，防止 GEX 出现病态跳跃。
*   **深虚值期权噪声平滑 (Gamma Clipping)**：
    对于深度虚值期权（如 Delta $< 0.02$ 且 $OI$ 极为庞大的老合约），由于 $\Gamma$ 的数值极度微弱且波动频繁，容易累积形成计算噪点。在 `gex_model.py` 遍历中，对此边界区间的 Gamma **强制剪切（Clipping）为 0.0**，以得到纯净无毛刺的 GEX 物理分布曲线。

### 2. 微观指标除零保护
*   **盘口不合理熔断 (Crossed Book Filter)**：
    由于 TCP 毫秒级推送延迟，偶尔会出现 $Ask_1 \le Bid_1$ 的“锁盘/交叉盘口”（例如狂暴拉升瞬间的行情错位）。在计算 OBI 和 OFI 时，如果输入该错位，会导致分母或价格差逻辑返回不物理的极大负值。Handler 层在此环节必须实施预先拦截自检：
    ```python
    if ask_price <= bid_price:
        # 判定此帧无效，直接返回 None，不调用 OFICalculator.update() 和 OBICalculator.calculate_l1()
        return None
    ```

---

## 五、数学计算高精度验证与验收 Checklist

为保障系统的长期稳定运行与物理一致性，开发者必须在 `tests/test_gex.py` 和手动调参中跑通以下验收用例，方可合入 `dev` 分支上线：

### 1. 物理模型一致性单元测试 (Accuracy Test)
- [ ] **B-S Greeks 精确对齐验证**：
  *   **测试输入**：$S = 450.0$，$K = 450.0$（平值），$T = 0.019$（年化约 5 天），$r = 0.05$，$q = 0.006$，$\sigma = 0.20$，期权类型为 `'CALL'`。
  *   **期望输出**：验证本地计算出的希腊字母与专业量化库（如 SciPy 或 QuantLib）进行小数点后 6 位对比：
      *   `delta` 应收敛于约 $0.519391$。
      *   `gamma` 应收敛于约 $0.058376$。
      *   单测断言：`assert abs(local_delta - expected_delta) < 1e-6`，`assert abs(local_gamma - expected_gamma) < 1e-6`。
- [ ] **0DTE 期权 T=0 边界截断测试**：
  *   **测试输入**：$S = 455.0$，$K = 450.0$，$T = 1e-10$（行权前 1 毫秒），$\sigma = 0.20$。
  *   **期望输出**：Greeks 引擎不抛出任何 `ZeroDivisionError`。Call Delta 应精确等于 $1.0$，Gamma 应精确等于 $0.0$，Vega 应精确等于 $0.0$，Theta 应精确等于 $0.0$。
- [ ] **0DTE 正则强一致性测试**：
  *   **测试输入**：测试多种不规则代码：`'US.QQQ260626C450000'`，`' US.QQQ260626P450000 '`，`'US.QQQ260626C450'`，`'US.SPY260626C450000'`。
  *   **期望输出**：前两个代码必须成功解析出 Strike 为 `450.0`，方向对应正确；第三个由于尾部填充不足报错返回 `None`，第四个由于非 QQQ 代码必须拦截返回 `None`。

### 2. 微观不平衡度算法状态机测试 (State Integrity Test)
- [ ] **OFI 状态转移链条验证**：
  *   **测试场景**：
      *   第一帧：买一价 450.00，量 100；卖一价 450.05，量 100。➔ OFI = 0 (状态初始化)。
      *   第二帧：买一价 450.00，量 120；卖一价 450.05，量 95。➔ OFI = (120 - 100) - (95 - 100) = 20 - (-5) = 25。
      *   第三帧：买一价 450.01（向上推），量 50；卖一价 450.06（向上移），量 80。➔ OFI = 50 - (-100) = 150。
  *   **期望输出**：注入此三帧明细到 `OFICalculator`，断言输出序列为 `[0.0, 25.0, 150.0]`。
- [ ] **VPIN 分桶与暗盘平分边界测试**：
  *   **测试输入**：设置桶大小 $V=10000$。向 `VPINCalculator` 连续注入 4 笔成交：
      1.  `BUY` 方向 4000 股。
      2.  `SELL` 方向 3000 股。
      3.  `NEUTRAL` 方向 4000 股（中性成交）。
      4.  `BUY` 方向 5000 股。
  *   **期望输出**：前三笔累计 11000 股，导致桶集满溢出。第三笔中的 4000 股中性成交中，需将 $2000$ 股拆入第一个桶，$2000$ 股拆入第二个空桶。第一个桶内最终：$V_{\text{buy}} = 4000 + 1000$（中性拆分）$= 5000$，$V_{\text{sell}} = 3000 + 1000$（中性拆分）$= 4000$。第一个桶的绝对偏差 $D_1 = |5000 - 4000| = 1000$。第四笔 5000 股 `BUY` 写入第二个桶，第二个桶当前容量为 $2000$（中性剩余）$+ 5000 = 7000$ 股，尚未集满不输出 VPIN，直到下一轮集满。
- [ ] **QuantileNormalizer CDF二分查找精度验证**：
  *   **测试场景**：手动为指标 `vpin` 输入一个由 $0.0$ 递增到 $1.0$ 的 101 个均匀阶梯作为 CDF 缓存断点。
  *   **期望输出**：输入实时数值 `0.455`，`get_percentile('vpin', 0.455)` 必须高精度返回分位数 `0.4550`；输入极低边界 `-10.0` 应返回 `0.0`，输入极高溢出值 `50.0` 应返回 `1.0`，无任何溢出崩溃风险。

### 3. GEX 模型与 Gamma Flip 寻零测试 (GEX Integrity Test)
- [ ] **ATM 5档 IV Shift 搜索与缩放验证**：
  *   **测试输入**： spot 现价 $S = 452.12$。
  *   **期望输出**：寻找 QQQ 0DTE 合约链中最靠近的平值行权价，定位到的 5 档 Strike 必须为：`[451.0, 452.0, 453.0, 454.0, 455.0]`（假定行权价间隔为 1.0 元），无任何错位漏选。
- [ ] **GEX Flip 零点高精度寻优验证**：
  *   **测试场景**：传入含有实际未平仓合约量的 0DTE 模拟期权链（多空均匀分布，看跌期权大 OI 堆积在 448.0 以下，看涨大 OI 堆积在 452.0 以上）。
  *   **期望输出**：
      *   `find_gamma_flip_point` 必须在 2 秒内跑完 50 次高精度二分逼近。
      *   计算得出的股价零点 $S^*$ 处，再次代入 `calculate_gex_profile`，输出的 `total_gex` 汇总绝对值应 $< 10^{-4}$，在物理上达到机构级的计算一致性。
