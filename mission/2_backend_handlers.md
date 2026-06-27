# QQQ 期权 GEX & 市场微观结构系统 - 实时数据回调与数据清洗规格说明书 (2_backend_handlers.md)

本规范书旨在为 `backend/handlers/` 目录下的实时数据推送与清洗模块提供绝对严谨、详尽的工程规范。本模块是整个 QQQ 期权 GEX 系统的“物理数据网关”，其核心任务是在毫秒级的高频推送中，对原始脏数据进行机构级过滤、剃刀裁剪（Data Shaving）、指标状态计算，并以极速、线程安全的方式持久化至本地 DuckDB 数据库，同时触发 WebSocket 实时广播。

---

## 模块总体概述与物理拓扑

在美股日内交易中，高频行情与盘口数据的吞吐量极大。为了保障系统的高性能与稳定性，我们必须严格执行 **“仅对现货标的 `US.QQQ` 进行高频订阅，期权合约全链每 10 秒极速轮询”** 的二阶段数据获取模式。

以下是实时数据回调、清洗与存储的物理数据拓扑图：

```mermaid
graph TD
    subgraph "富途 OpenD 物理推送层 (TCP)"
        F_Quote["SubType.QUOTE<br>(正股最新报价)"]
        F_Book["SubType.ORDER_BOOK<br>(四十档摆盘)"]
        F_Ticker["SubType.TICKER<br>(逐笔明细)"]
        F_Trade["Trade Callback<br>(实盘订单与成交)"]
    end

    subgraph "后端数据网关 (backend/handlers/)"
        H_Quote["quote_handler.py<br>(报价解析 & 增量量差)"]
        H_Book["book_handler.py<br>(盘口自检 & OBI计算)"]
        H_Ticker["ticker_handler.py<br>(噪声过滤 & CVD/VPIN分桶)"]
        H_Trade["trade_handler.py<br>(幂等更新 & 敞口重算)"]
    end

    subgraph "数据存储与通信层"
        DB[("DuckDB Storage<br>(storage.db)")]
        WS_Server["WebSocket Broadcaster<br>(main.py)"]
        Sched["Dynamic Scheduler<br>(加速/常态控制)"]
    end

    F_Quote --> H_Quote
    F_Book --> H_Book
    F_Ticker --> H_Ticker
    F_Trade --> H_Trade

    H_Quote -->|剃刀清洗| DB
    H_Book -->|不平衡度指标| DB
    H_Ticker -->|剃刀清洗| DB
    H_Trade -->|幂等 UPSERT| DB

    H_Quote -->|实时现价/Greeks| WS_Server
    H_Book -->|实时 OBI| WS_Server
    H_Ticker -->|实时 CVD/VPIN| WS_Server
    H_Trade -->|实时持仓同步| WS_Server

    H_Trade -->|持仓感知状态转变| Sched
```

### 单一职责原则 (SRP) 矩阵

为了杜绝代码臃肿和杂乱交织，四个 Handler 的职责边界划分如下：

| 文件路径 | 必须做的事 (Must Do) | 绝不能做的事 (Must NOT Do) | 依赖关系 |
| :--- | :--- | :--- | :--- |
| **`backend/handlers/quote_handler.py`** | 1. 缓存前帧累计成交量，计算单次推送区间成交量增量（Interval Volume）。<br>2. 提取正股/期权最新价、Greeks 及 IV。<br>3. 写入时序表 `market_quotes_history` 并触发 WebSocket 广播。 | 1. 不计算 OBI、OFI、VPIN 等微观指标。<br>2. 不包含任何企微推送逻辑。 | 依赖 `db/connection.py` |
| **`backend/handlers/book_handler.py`** | 1. 自检 Bid1 / Ask1 是否存在交叉盘口（$Ask_1 \le Bid_1$），若是则丢弃本帧。<br>2. 计算 OBI L1 和 5档、20档、40档深度不平衡度（OBI Depth）。<br>3. 写入 `micro_metrics_history`。 | 1. 不保留历史帧来计算 OFI。<br>2. 不参与期权 Greeks 的 B-S 公式计算。 | 依赖 `math_engines/micro_calculators.py` |
| **`backend/handlers/ticker_handler.py`** | 1. 机构级过滤：剔除 Odd Lot (碎股) 和 Late Report (迟报) 交易。<br>2. 计算累计 CVD。<br>3. 实现 VPIN 内存分桶、平分 Neutral 成交量，并完成 VPIN 计算。<br>4. 执行 Data Shaving，写入剃刀后数据。 | 1. 不执行复杂的账户资产对齐。<br>2. 不进行期权持仓 Greeks 的计算。 | 依赖 `math_engines/micro_calculators.py` |
| **`backend/handlers/trade_handler.py`** | 1. 捕获实盘订单与成交推送，执行基于 `deal_id` 的幂等去重。<br>2. 对 `position_inventory` 表进行增量更新（UPSERT）。<br>3. 触发 Portfolio Greeks 敞口重算，并通知调度器改变频率。 | 1. 不订阅和接收任何基础行情数据。<br>2. 不执行图表渲染。 | 依赖 `math_engines/bs_greeks.py` |

---

## 1. 报价回调接收与增量计算：`quote_handler.py`

### 1.1 完整路径与单一职责
*   **完整路径**：`backend/handlers/quote_handler.py`
*   **单一职责**：专门负责解析 `SubType.QUOTE`（实时报价）推送。对于频繁推送的标的成交量（富途默认返回日内累计值 `volume`），必须利用内存缓存进行“增量作差”计算，求出两次推送间隔内的纯增量成交量（Interval Volume），随后过滤提取核心字段（Data Shaving），写入 DuckDB 并通过 WebSocket 广播。

### 1.2 物理类定义与接口声明

```python
import pandas as pd
from typing import Tuple, Dict
from futu import StockQuoteHandlerBase, RET_OK, RET_ERROR
import logging

class QuoteHandler(StockQuoteHandlerBase):
    """
    实时报价推送回调处理类
    继承自富途 OpenAPI 的 StockQuoteHandlerBase
    """
    def __init__(self, db_conn, ws_broadcaster) -> None:
        """
        初始化 Handler
        :param db_conn: DuckDB 的线程安全连接句柄/包装器
        :param ws_broadcaster: WebSocket 广播服务句柄，用于向前端实时推送
        """
        super().__init__()
        self.db = db_conn
        self.ws = ws_broadcaster
        self.logger = logging.getLogger("QuoteHandler")
        
        # 内存缓存：记录每个标的代码最新一帧的累计成交量，用于计算区间增量
        # 格式: { "US.QQQ": 14500200, "US.QQQ260626C450000": 340 }
        self._last_accumulated_volumes: Dict[str, int] = {}

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, pd.DataFrame | str]:
        """
        富途 OpenD 底层工作线程异步触发的回调接口
        :param rsp_pb: Protobuf 原始报文体
        :return: (RET_OK/RET_ERROR, data)
        """
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code != RET_OK:
            self.logger.error(f"[QUOTE] Callback receive failed: {data}")
            return RET_ERROR, data
        
        try:
            cleaned_df = self.process_quote(data)
            return RET_OK, cleaned_df
        except Exception as e:
            self.logger.error(f"[QUOTE] Exception in process_quote: {str(e)}", exc_info=True)
            return RET_ERROR, str(e)

    def process_quote(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        核心处理与清洗流程 (纯计算与写库，不产生阻塞)
        """
        pass
```

### 1.3 核心计算与数据清洗实现指南

#### 1) 区间增量成交量计算 (Interval Volume Accumulation & Diff)
富途推送的 `volume` 字段是**今日累计成交量**。为了获得当前推送片段内的真实成交强度，必须在内存中维护状态：
设 $Volume_t$ 为当前推送帧的累计成交量，$Volume_{t-1}$ 为内存缓存中上一帧的累计成交量。区间增量 $Interval\_Volume$ 计算公式为：

$$ Interval\_Volume = \begin{cases} 
0, & \text{若 } Code \notin \text{Cache} \quad (\text{首次启动初始化缓存}) \\
Volume_t, & \text{若 } Volume_t < Volume_{t-1} \quad (\text{跨日或数据重置}) \\
Volume_t - Volume_{t-1}, & \text{其他情况}
\end{cases} $$

#### 2) 数据处理步骤
1.  **时间戳对齐**：读取 `data_date` 和 `data_time`，融合成统一的 TIMESTAMP 格式，若缺失则降级采用系统本地高精度纳秒时间戳。
2.  **增量成交量作差**：
    *   遍历 DataFrame 中的每一行（多合约批量推送）。
    *   提取 `code` 和 `volume`（累计值）。
    *   按照上述公式计算 $Interval\_Volume$，并用最新的 $Volume_t$ 覆写 `self._last_accumulated_volumes[code]`。
3.  **核心字段清洗（Data Shaving）**：
    只保留下表中的 10 个高计算价值的核心物理字段，其余不相关的派生列一律舍弃：

    | 目标物理列 | 来源列 | 空值/失效默认值 |
    | :--- | :--- | :--- |
    | `timestamp` | `data_date` + `data_time` | 美东时间 |
    | `code` | `code` | 抛异常丢弃 |
    | `last_price` | `last_price` | `0.0` |
    | `volume` | $Interval\_Volume$ (计算得出) | `0` |
    | `open_interest`| `open_interest` (若有) | `0` |
    | `iv` | `implied_volatility` (若有) | `0.0` |
    | `delta` | `delta` (若有) | `0.0` |
    | `gamma` | `gamma` (若有) | `0.0` |
    | `vega` | `vega` (若有) | `0.0` |
    | `theta` | `theta` (若有) | `0.0` |

4.  **极速线程安全写入 DuckDB**：
    将剃刀清洗后的 Pandas DataFrame 直接通过 DuckDB 连接句柄追加写入 `market_quotes_history` 表。
5.  **WebSocket 双向广播**：
    将此结构序列化为 JSON 字符串，异步推送至主频广播队列：
    ```json
    {
      "type": "QUOTE_UPDATE",
      "timestamp": "2026-06-26 16:00:00.123",
      "code": "US.QQQ",
      "last_price": 452.45,
      "interval_volume": 1200
    }
    ```

---

## 2. 摆盘自检与买卖盘不平衡度计算：`book_handler.py`

### 2.1 完整路径与单一职责
*   **完整路径**：`backend/handlers/book_handler.py`
*   **单一职责**：专门负责接收 `SubType.ORDER_BOOK`（四十档摆盘高频推送）数据。核心职责是保障**摆盘物理健全性**：检测买一/卖一价格是否存在交叉或锁单（Crossed/Locked Book），如果 $Ask_1 \le Bid_1$ 则立刻执行降级熔断、物理丢弃该帧。通过健全性自检后，计算盘口的 OBI L1 和 5档、20档、40档深度不平衡度（OBI Depth），并写入 DuckDB。

### 2.2 物理类定义与接口声明

```python
from typing import Tuple, Dict, Any
from futu import OrderBookHandlerBase, RET_OK, RET_ERROR
import logging

class BookHandler(OrderBookHandlerBase):
    """
    实时买卖盘(Order Book)推送回调处理类
    继承自富途 OpenAPI 的 OrderBookHandlerBase
    """
    def __init__(self, db_conn, ws_broadcaster) -> None:
        """
        :param db_conn: DuckDB 连接单例
        :param ws_broadcaster: WebSocket 广播服务句柄
        """
        super().__init__()
        self.db = db_conn
        self.ws = ws_broadcaster
        self.logger = logging.getLogger("BookHandler")

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, Dict[str, Any] | str]:
        """
        重写摆盘推送回调
        注意：富途 Order Book 推送返回的 data 为 Python 字典结构，而非 DataFrame
        """
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code != RET_OK:
            self.logger.error(f"[BOOK] OrderBook callback failed: {data}")
            return RET_ERROR, data
        
        try:
            processed_metrics = self.process_orderbook(data)
            return RET_OK, processed_metrics
        except Exception as e:
            self.logger.error(f"[BOOK] Exception in process_orderbook: {str(e)}", exc_info=True)
            return RET_ERROR, str(e)

    def process_orderbook(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        核心盘口清洗、自检与 OBI 计算逻辑
        """
        pass
```

### 2.3 核心计算与数据清洗实现指南

#### 1) 盘口交叉与锁单物理自检算法 (Crossed-Locks Check)
在极快、极度剧烈的波动行情下，由于网络数据包到达顺序或物理网卡队列微小延迟，可能会出现卖一价小于或等于买一价的异常瞬态：

$$ Ask_1 \le Bid_1 $$

系统对此实施**物理降级过滤器**：
1.  从 `data` 字典中提取 `'Ask'` 列表和 `'Bid'` 列表：
    *   `ask_list = data.get('Ask', [])`
    *   `bid_list = data.get('Bid', [])`
2.  若 `ask_list` 或 `bid_list` 为空，属于“报价真空”，立刻丢弃该帧，不予计算。
3.  提取首档物理量：
    *   卖一价 $Ask_1 = ask\_list[0][0]$，卖一量 $V_{\text{ask}, 1} = ask\_list[0][1]$
    *   买一价 $Bid_1 = bid\_list[0][0]$，买一量 $V_{\text{bid}, 1} = bid\_list[0][1]$
4.  执行判定：
    ```python
    if Ask_1 <= Bid_1:
        self.logger.warning(
            f"[BOOK] [CROSSED_BOOK] Outlier detected: Ask1({Ask_1}) <= Bid1({Bid_1}). "
            f"This is a crossed/locked market state. Dropping this frame to prevent negative spread."
        )
        return {} # 物理上直接丢弃此帧，不进行后续任何计算与写库
    ```

#### 2) 分层 OBI (Order Book Imbalance) 计算
当且仅当盘口通过交叉自检后，调用计算引擎：

##### A. L1 盘口不平衡度 ($OBI_{\text{L1}}$)：

$$ OBI_{\text{L1}} = \frac{V_{\text{bid}, 1} - V_{\text{ask}, 1}}{V_{\text{bid}, 1} + V_{\text{ask}, 1}} $$

##### B. OBI 深度不平衡度 ($OBI_{\text{Depth}, M}$)（支持 5档、20档、40档）：

$$ OBI_{\text{Depth}, M} = \frac{\sum_{i=1}^M V_{\text{bid}, i} - \sum_{i=1}^M V_{\text{ask}, i}}{\sum_{i=1}^M V_{\text{bid}, i} + \sum_{i=1}^M V_{\text{ask}, i}} \quad (M \in \{5, 20, 40\}) $$

> [!IMPORTANT]
> **容错约束与降级**：
> 1. 如果用户未开通美股 Level 3 权限，返回的摆盘深度最高只有 10 档。
> 2. 代码在计算深度累加时，**物理上限必须与当前实际返回的最大长度对齐**，即 $M = \min(M, \text{len}(bid\_list), \text{len}(ask\_list))$。
> 3. 防范分母为零：若 $V_{\text{bid}} + V_{\text{ask}} == 0$，此项指标强制归零。

#### 3) 数据写入与广播
*   **时间戳拼接**：将 `data.get('svr_recv_time_bid')` (或 `svr_recv_time_ask`) 转化为本地标准 TIMESTAMP。
*   **DuckDB 写入**：向 `micro_metrics_history` 表插入最新一帧指标（将 $OBI_{\text{L1}}$ 存入主 `obi` 列，其他深度指标广播至前端）。
*   **WebSocket 广播**：
    ```json
    {
      "type": "MICRO_METRICS_UPDATE",
      "timestamp": "2026-06-26 16:00:00.125",
      "ticker": "US.QQQ",
      "obi_l1": 0.35,
      "obi_5": 0.12,
      "obi_20": -0.05,
      "obi_40": -0.18
    }
    ```

---

## 3. 逐笔成交过滤与 CVD/VPIN 计算：`ticker_handler.py`

### 3.1 完整路径与单一职责
*   **完整路径**：`backend/handlers/ticker_handler.py`
*   **单一职责**：专门负责接收 `SubType.TICKER`（逐笔成交高频推送）DataFrame 数据。该文件是微观结构分析中最核心的**低噪声高纯净过滤器**。它必须强行滤除碎股（Odd Lots）和迟报单（Late Reports），累加计算 CVD（累计成交量偏差），完成 VPIN（成交量同步有毒订单流概率）的内存分桶及中性对倒量（Neutral）平分，最后对成交明细数据执行 80% 大幅度的剃刀式 Data Shaving 洗偏处理，极速入库。

### 3.2 物理类定义与接口声明

```python
import pandas as pd
from typing import Tuple, Dict, Any, List
from collections import deque
from futu import TickerHandlerBase, RET_OK, RET_ERROR
import logging

class TickerHandler(TickerHandlerBase):
    """
    实时高频逐笔成交推送回调处理类
    继承自富途 OpenAPI 的 TickerHandlerBase
    """
    def __init__(self, db_conn, ws_broadcaster, bucket_size: int = 50000, num_buckets: int = 50) -> None:
        """
        :param db_conn: DuckDB 连接单例
        :param ws_broadcaster: WebSocket 广播服务句柄
        :param bucket_size: VPIN 单个量桶的股数容量 V (默认 50,000 股)
        :param num_buckets: VPIN 计算滑动窗口中包含的量桶数 N (默认 50 个)
        """
        super().__init__()
        self.db = db_conn
        self.ws = ws_broadcaster
        self.logger = logging.getLogger("TickerHandler")
        
        # 1. 累计成交量偏差 (CVD) 内存状态
        self._current_cvd: float = 0.0
        
        # 2. VPIN 内存分桶状态机
        self.bucket_size: int = bucket_size
        self.num_buckets: int = num_buckets
        
        # 当前进行中(未填满)的 VPIN 桶状态
        self._current_bucket_vol: float = 0.0
        self._current_bucket_buy: float = 0.0
        self._current_bucket_sell: float = 0.0
        
        # 已封好、固定容量 V 的历史桶双端队列 (保存 (V_buy, V_sell) 元组，最长为 N)
        self._sealed_buckets: deque[Tuple[float, float]] = deque(maxlen=self.num_buckets)

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, pd.DataFrame | str]:
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code != RET_OK:
            self.logger.error(f"[TICKER] Ticker callback failed: {data}")
            return RET_ERROR, data
        
        try:
            processed_data = self.process_ticker(data)
            return RET_OK, processed_data
        except Exception as e:
            self.logger.error(f"[TICKER] Exception in process_ticker: {str(e)}", exc_info=True)
            return RET_ERROR, str(e)

    def process_ticker(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        完成清洗、过滤、CVD 累加、VPIN 桶填充及 Data Shaving 写入
        """
        pass
```

### 3.3 核心计算与数据清洗实现指南

#### 1) 机构级噪声清洗过滤器 (Microstructure Filter)
在迭代处理高频推送的 Ticker DataFrame 时，必须对 `type` (成交细分类型) 实施硬性规则清洗：
*   **碎股过滤 (Odd Lot Filtering)**：若 `row['type'] == 'ODD_LOT'`，此类成交多为散户零星碎单或非主流对倒，价格可能存在非理性溢价，**物理上直接彻底丢弃该行**。
*   **迟报交易过滤 (Late Report Filtering)**：若 `row['type']` 包含 `'LATE'`、`'LATE_SOLD'`、`'REOP'`（延迟上报交易、重开盘延迟单），此类数据的时间戳已严重滞后（属于时序真空数据），如果硬性塞入当前时间，会造成瞬时 OFI 与 VPIN 指标的严重毛刺。**系统必须彻底舍弃该笔成交**。
*   **中性对倒分流处理 (Neutral Handling)**：若 `row['ticker_direction'] == 'NEUTRAL'`，此类成交属于暗盘大宗或撮合中性单，不代表主动的多空方向。因此：
    *   **CVD/OFI 计算**：其方向权重为 `0`，不改变 CVD 值。
    *   **VPIN 桶填充**：为了不丢失大机构在此价格上的海量成交体量，该笔成交量的 $50\%$ 强行切分为主动买，另外 $50\%$ 切分为主动卖，即：

$$ V^{\text{buy}}_{\tau} = Volume_\tau / 2.0, \quad V^{\text{sell}}_{\tau} = Volume_\tau / 2.0 $$

#### 2) CVD (Cumulative Volume Delta) 计算
对每一笔通过过滤的正常成交 Ticker $\tau$：

$$ CVD_t = CVD_{t-1} + \Delta CVD_t $$

其中增量 $\Delta CVD_t$ 的决定公式为：

$$ \Delta CVD_t = \begin{cases} 
Volume_\tau, & \text{若 } Direction_\tau = \text{'BUY'} \\
-Volume_\tau, & \text{若 } Direction_\tau = \text{'SELL'} \\
0, & \text{若 } Direction_\tau = \text{'NEUTRAL'}
\end{cases} $$

#### 3) VPIN 分桶状态机与溢出截断算法 (VPIN Bucket Carry-Over)
为了实现纯正的成交量同步分桶（Volume-Synchronized Bucketing），桶容量 $V$ 是固定的。由于 Ticker 往往以大包形式推来，单笔 Ticker 可能会导致当前进行中的桶溢出，必须实施精密的多桶切分与溢出携带（Carry-over）算法：

```python
def update_vpin_state(self, direction: str, vol: int):
    """
    VPIN 内存分桶状态机更新
    """
    # 1. 判定当前 Tick 的 buy/sell 成交量比例
    if direction == "BUY":
        tick_buy, tick_sell = vol, 0.0
    elif direction == "SELL":
        tick_buy, tick_sell = 0.0, vol
    else: # NEUTRAL: 采用中性平分剃刀
        tick_buy, tick_sell = vol / 2.0, vol / 2.0

    remaining_tick_vol = vol

    while remaining_tick_vol > 0:
        # 计算当前量桶距离被填满还差多少额度
        space_left = self.bucket_size - self._current_bucket_vol
        
        if remaining_tick_vol < space_left:
            # A. 当前 Ticker 未突破桶界限：直接塞入并累加
            self._current_bucket_vol += remaining_tick_vol
            self._current_bucket_buy += (remaining_tick_vol / vol) * tick_buy
            self._current_bucket_sell += (remaining_tick_vol / vol) * tick_sell
            remaining_tick_vol = 0
        else:
            # B. 当前 Ticker 将当前桶彻底撑爆：进行精准切割
            # 填满当前桶
            self._current_bucket_buy += (space_left / vol) * tick_buy
            self._current_bucket_sell += (space_left / vol) * tick_sell
            
            # 封桶写入历史队列
            self._sealed_buckets.append((self._current_bucket_buy, self._current_bucket_sell))
            
            # 计算溢出携带部分，准备注入下一个新桶
            remaining_tick_vol -= space_left
            tick_buy_left = (remaining_tick_vol / vol) * tick_buy
            tick_sell_left = (remaining_tick_vol / vol) * tick_sell
            
            # 初始化全新 VPIN 桶
            self._current_bucket_vol = 0.0
            self._current_bucket_buy = 0.0
            self._current_bucket_sell = 0.0
            
            # 扣减后的溢出部分充当下一次循环的起点
            tick_buy, tick_sell = tick_buy_left, tick_sell_left
            vol = remaining_tick_vol
```

当已封好的历史量桶队列长度达到 $N$（即 `len(self._sealed_buckets) == self.num_buckets`）时，重算最新的 $VPIN$：

$$ VPIN = \frac{\sum_{k=1}^{N} |V_k^B - V_k^S|}{N \times V} $$

#### 4) Data Shaving 剃刀去重写盘
为了防止由于高频逐笔写入导致本地硬盘上的 `storage.db` 发生病态膨胀，写入数据库前必须强行裁剪去除非核心列。仅保留以下 7 个列入库：
`sequence` (今日唯一逐笔ID，主键), `time` (标准时间戳), `code`, `price`, `volume`, `ticker_direction`, `type`。
类似 `turnover`、`turnover_rate`、`dark_status` 等冗余派生列一律舍弃。

---

## 4. 实盘账户成交幂等同步：`trade_handler.py`

### 4.1 完整路径与单一职责
*   **完整路径**：`backend/handlers/trade_handler.py`
*   **单一职责**：专门用于监听模拟和实盘的成交与订单回调（`TradeDealHandlerBase` 和 `TradeOrderHandlerBase`）。核心职责为**账户资产的强幂等与强一致性更新**。一旦捕获到成交回调，必须通过 `deal_id`（唯一清算号）进行去重（Idempotence），防止由于网络重连导致重复计入。随后更新 DuckDB 本地持仓表并触发 Portfolio Greeks 的重算，向前端实时广播并通知常驻调度器加速至高频轮询模式。

### 4.2 物理类定义与接口声明

```python
import pandas as pd
from typing import Tuple
from futu import TradeDealHandlerBase, TradeOrderHandlerBase, RET_OK, RET_ERROR
import logging

class TradeDealHandler(TradeDealHandlerBase):
    """
    实盘/模拟盘成交推送(Trade Deal)回调处理类
    继承自富途 OpenAPI 的 TradeDealHandlerBase
    """
    def __init__(self, db_conn, ws_broadcaster, scheduler_handler) -> None:
        """
        :param db_conn: DuckDB 连接句柄
        :param ws_broadcaster: WebSocket 广播句柄
        :param scheduler_handler: 动态感知调度器，用于盘中高频轮询频率控制
        """
        super().__init__()
        self.db = db_conn
        self.ws = ws_broadcaster
        self.scheduler = scheduler_handler
        self.logger = logging.getLogger("TradeDealHandler")

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, pd.DataFrame | str]:
        """
        成交推送回调接口
        """
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code != RET_OK:
            self.logger.error(f"[TRADE_DEAL] Callback failed: {data}")
            return RET_ERROR, data
            
        try:
            processed_data = self.process_deal(data)
            return RET_OK, processed_data
        except Exception as e:
            self.logger.error(f"[TRADE_DEAL] Exception in process_deal: {str(e)}", exc_info=True)
            return RET_ERROR, str(e)

    def process_deal(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        处理成交单：幂等过滤、持仓 UPSERT 重构、整体 Greeks 重算触发
        """
        pass


class TradeOrderHandler(TradeOrderHandlerBase):
    """
    实盘/模拟盘订单状态变动(Trade Order)回调处理类
    继承自富途 OpenAPI 的 TradeOrderHandlerBase
    """
    def __init__(self, ws_broadcaster) -> None:
        super().__init__()
        self.ws = ws_broadcaster
        self.logger = logging.getLogger("TradeOrderHandler")

    def on_recv_rsp(self, rsp_pb) -> Tuple[int, pd.DataFrame | str]:
        """
        订单状态变化通知
        """
        ret_code, data = super().on_recv_rsp(rsp_pb)
        if ret_code != RET_OK:
            self.logger.error(f"[TRADE_ORDER] Callback failed: {data}")
            return RET_ERROR, data
        
        # 将最新的订单状态(如 FILLED, PARTIALLY_FILLED, CANCELLED)直接广播至 Web 控制台控制面板
        self.ws.broadcast({"type": "ORDER_STATUS_UPDATE", "data": data.to_dict(orient="records")})
        return RET_OK, data
```

### 4.3 核心计算与数据清洗实现指南

#### 1) 强幂等去重过滤算法 (Trade Idempotency)
网络抖动或 OpenD 重连可能会多次触发相同的 `TradeDealHandler` 推送。
*   **实现方法**：从 DataFrame 提取 `deal_id` (或 `fill_id`)。在写入或更新 `position_inventory` 表之前，执行一次 light 快速的索引查询：
    ```sql
    -- 校验该成交单是否已经在今日成交流水或持仓流水表中存在
    SELECT COUNT(1) FROM deal_history WHERE deal_id = ?;
    ```
*   **处理逻辑**：若 `COUNT` 返回 $\ge 1$，说明该笔成交属于重复推送。直接打印 `INFO` 级别的幂等防护日志并退出，**坚决不改变本地持仓记录和账目，也绝不重复触发 Greeks 敞口重算**。

#### 2) 持仓物理增量 UPSERT 算法 (Bookkeeping Ledger)
若成交单未曾记录，开始对 `position_inventory` 执行基于 **买开 (Buy Open)、卖平 (Sell Close)、卖开 (Sell Open/Short)、买平 (Buy Close)** 完整期权账本（Ledger）规则的 `UPSERT`：

设当前持仓股数/张数为 $Qty_{\text{old}}$（正数代表 Long，负数代表 Short，`0` 代表无持仓），当前成本均价为 $Cost_{\text{old}}$。
本次成交：方向为 $TrdSide$ (BUY/SELL)，成交数量为 $Dealt\_Qty$，成交价格为 $Dealt\_Price$。

##### 情况 A：交易方向 $TrdSide == \text{'BUY'}$ (多头加仓 或 空头平仓)

$$ Qty_{\text{new}} = Qty_{\text{old}} + Dealt\_Qty $$

$$ Cost_{\text{new}} = \begin{cases} 
\frac{Qty_{\text{old}} \times Cost_{\text{old}} + Dealt\_Qty \times Dealt\_Price}{Qty_{\text{new}}}, & \text{若 } Qty_{\text{old}} \ge 0 \quad (\text{加多头仓}) \\
Cost_{\text{old}}, & \text{若 } Qty_{\text{old}} < 0 \text{ 且 } Qty_{\text{new}} \le 0 \quad (\text{平空头仓，成本价不发生变化}) \\
Dealt\_Price, & \text{若 } Qty_{\text{old}} < 0 \text{ 且 } Qty_{\text{new}} > 0 \quad (\text{平完空头并反向开多})
\end{cases} $$

##### 情况 B：交易方向 $TrdSide == \text{'SELL'}$ (多头平仓 或 空头开仓/加空)

$$ Qty_{\text{new}} = Qty_{\text{old}} - Dealt\_Qty $$

$$ Cost_{\text{new}} = \begin{cases} 
Cost_{\text{old}}, & \text{若 } Qty_{\text{old}} > 0 \text{ 且 } Qty_{\text{new}} \ge 0 \quad (\text{平多头仓，成本价不变}) \\
\frac{|Qty_{\text{old}}| \times Cost_{\text{old}} + Dealt\_Qty \times Dealt\_Price}{|Qty_{\text{new}}|}, & \text{若 } Qty_{\text{old}} \le 0 \quad (\text{加空头仓}) \\
Dealt\_Price, & \text{若 } Qty_{\text{old}} > 0 \text{ 且 } Qty_{\text{new}} < 0 \quad (\text{平完多头并反向开空})
\end{cases} $$

> [!TIP]
> **物理清除**：若计算得出 $Qty_{\text{new}} == 0$，表明仓位已被完全清空。执行 SQL 强制 `DELETE`，将该 `(acc_id, code)` 行从 `position_inventory` 表中移除，彻底释放计算压力。

#### 3) 持仓感知状态转变与风险重算
1.  **触发 Greeks 重算**：
    仓位更新成功后，系统即刻读取最新持仓底表，加载 `math_engines/bs_greeks.py` 重算当前的 Portfolio Greeks 总敞口：

$$ Portfolio\_Delta = \sum (Qty_i \times \Delta_i \times 100) $$

$$ Portfolio\_Gamma = \sum (Qty_i \times \Gamma_i \times 100) $$

2.  **调度器提频控制**：
    由于检测到持仓资产发生实质变动，Handler 必须调用 `self.scheduler.accelerate_polling()` 接口：
    *   动态调度器接收到强指令，将盘中轮询频率从 **常态 (5分钟/次) 提速至 加速态 (1分钟/次)**，以此对已有风险头寸进行近身盯市防护。
3.  **WebSocket 持仓广播**：
    向 Web 控制台发送 `POSITION_SYNC` 消息，刷新玻璃磨砂界面的“实时持仓面板”和“组合风险图表”。

---

## 5. 日志规范与全局异常容灾机制

### 5.1 日志统一格式规范
所有 Handler 必须统一使用如下格式进行日志打印：
`[Timestamp] [LEVEL] [MODULE] Message`

*   **Timestamp**: `YYYY-MM-DD HH:mm:ss,SSS` (高精度)
*   **LEVEL**: `INFO` | `WARNING` | `ERROR`
*   **MODULE**: `[QUOTE]` | `[BOOK]` | `[TICKER]` | `[TRADE_DEAL]` | `[TRADE_ORDER]`

#### 日志示例：
```log
2026-06-26 16:00:00,123 [INFO] [QUOTE] Successfully accumulated 45200 shares interval volume for US.QQQ.
2026-06-26 16:00:05,456 [WARNING] [BOOK] [CROSSED_BOOK] Drop orderbook frame for US.QQQ. Ask1(452.40) <= Bid1(452.42).
2026-06-26 16:00:10,789 [ERROR] [TICKER] Database write failed. Error: DuckDB Write Lock Contention. Retrying in 1s.
```

### 5.2 边界情况与异常恢复策略

| 边界场景 | 物理风险 | 容灾/清洗与自动恢复策略 |
| :--- | :--- | :--- |
| **除数为零** | OFI/OBI/VPIN 公式分母相加为 `0` 导致崩溃 | 采用防御性编程：在计算前判断分母 `if total_volume == 0:`，若是则强制该项指标返回值归为 `0.0`。 |
| **字段缺失** | 富途由于系统升级或传输抖动，缺失核心希腊字母或价格字段 | 在提取字段时，统一采用 `.get(col, default_val)` 语法安全包裹。若缺失价格，整帧丢弃并输出 `WARNING` 日志；若缺失 Greeks，在内存中标记为 `0.0` 后调用本地 B-S 引擎自重算补齐。 |
| **DuckDB 单写锁冲突** | 高频写入时，多个 Handler 同时调用 `INSERT` 产生数据库锁定报错 | 1. 建立基于单写线程的消息缓冲队列。<br>2. 数据库连接句柄 `backend/db/connection.py` 内部使用 **Python 锁（Threading Lock）** 包装。任何写库动作必须在获取锁后才能执行，保障单写排他性。 |
| **重连期间数据真空** | 断线重连重订阅耗时 10s，此期间的逐笔成交和摆盘数据丢失 | 1. Ticker 自动记录 `sequence`（逐笔序号）。<br>2. 连接恢复后，自启动一阶段拉取，同步 `position_list_query` 强制对齐持仓与最终状态，对中间流失的过程指标仅做时间线插值平滑，不回溯计算。 |

---

## 6. 开发者手动验收与测试 Checklists

在开发完成每一只 Handler 后，必须按照以下测试场景，进行完整的自动化单元测试与手动控制台调试验收：

### Quote Handler 验收清单 (quote_handler.py)
*   [ ] **增量累加测试**：输入两行模拟数据（`Volume_t = 1000`，随后 `Volume_{t+1} = 1500`），校验输出的 `Interval_Volume` 是否等于 `500`。
*   [ ] **数据重置测试**：模拟跨日重置（`Volume_t = 1500`，随后 `Volume_{t+1} = 200`），校验 `Interval_Volume` 是否能正确自适应对齐并返回 `200`，缓存是否重新初始化。
*   [ ] **Data Shaving 校验**：验证存入 DuckDB 的表格列中，是否已完全剥离诸如 `turnover_rate`、`amplitude` 等冗余多余列。
*   [ ] **WebSocket 触发**：启动实时推送，检查 Web 控制台底部的滚动日志中是否每 100ms 成功接收并显示带有 `QUOTE_UPDATE` 标识的最新现货价格。

### Book Book Handler 验收清单 (book_handler.py)
*   [ ] **物理交叉盘自检测试**：人为构造交叉挂单（`Bid = [(452.50, 100, 1)]`，`Ask = [(452.48, 100, 1)]`），验证控制台是否输出 `[BOOK] [CROSSED_BOOK]` 警告日志，且该帧被成功丢弃（不写库、不入 VPIN/OBI）。
*   [ ] **分层 OBI 测试**：传入包含不同深度的挂单，分别校验 $OBI_{\text{L1}}$、5档深度 OBI、20档深度 OBI 及 40档深度 OBI 的计算值，要求数值完全符合公式。
*   [ ] **降级测试**：在未开通 40 档权限（如只有 10 档 Level 2）时，验证 20 档和 40 档深度计算是否自动降级且不发生数组越界报错。

### Ticker Handler 验收清单 (ticker_handler.py)
*   [ ] **Odd Lot 剔除测试**：构造 Ticker 数据，设定其 `type = 'ODD_LOT'`。验证该数据已被 100% 滤除（不改变累计 CVD 与 VPIN 状态）。
*   [ ] **Late Report 剔除测试**：设定 `type = 'LATE'` 或 `'REOP'`，验证该行数据不会引发 OFI/VPIN 指标异常。
*   [ ] **中性盘对半分流测试**：设定成交量为 `10,000` 股且方向为 `NEUTRAL`。验证在 VPIN 状态机累加时，该桶的 $V^B$ 自动增加 `5,000`，$V^S$ 自动增加 `5,000`，而 CVD 保持不变。
*   [ ] **VPIN 状态机溢出截断测试**：设定 bucket 大小为 50,000，当一笔 55,000 股的 BUY Tick 注入时，校验：
    *   当前量桶被填满并立刻封箱计入 `_sealed_buckets`。
    *   多出的 5,000 股溢出携带部分作为 `BUY` 属性被正确塞入下一个新创建的量桶起点。

### Trade Handler 验收清单 (trade_handler.py)
*   [ ] **幂等去重测试**：向 `TradeDealHandler` 传入两笔完全相同 `deal_id = "DEAL100203"` 的成交推送。验证系统第二笔仅触发 `INFO` 日志说明拦截成功，且本地 DuckDB 不会发生双重计入，也绝不重复重算 Greeks。
*   [ ] **账目加仓与平仓测试**：
    *   [ ] 多头加仓（`Qty=2`, 均价`4.0` ➔ 成交`BUY 1张 @ 5.0`）：验证最终 Qty 变为 `3`，成本变为 `4.33`。
    *   [ ] 多头平仓（`Qty=3`, 均价`4.33` ➔ 成交`SELL 1张 @ 6.0`）：验证最终 Qty 变为 `2`，成本均价依然保持为 `4.33` 且不发生无理漂移。
    *   [ ] 组合翻转（`Qty=1`, 均价`4.33` ➔ 成交`SELL 2张 @ 2.0`）：验证最终持仓 Qty 变为 `-1`（空头），成本重置更新为 `2.0`。
*   [ ] **调度提频与 WebSocket 联动**：点击模拟成交，观察系统是否在 1s 内：
    *   更新 `position_inventory` 表。
    *   使常驻调度器的轮询扫描周期物理上由 `300s` 自动切换降频至 `60s`。
    *   Web 控制台上的持仓卡片即时刷新并发出绿色发光呼吸灯。
