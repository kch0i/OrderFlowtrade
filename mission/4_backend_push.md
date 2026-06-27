# QQQ 期权 GEX & 市场微观结构系统 - 智能推送与 LLM 路由规格说明书 (4_backend_push.md)

> [!IMPORTANT]
> 本文档定义了系统的“神经网络与通信咽喉”模块：**企业微信智能防封降频推送队列（WeChat Throttler）** 与 **大语言模型自适应温控智能路由器（LLM Router）**。
> 本模块承载着高频微观物理指标的分析提炼、多模态图表识别，以及平滑、不漏报、低成本、高可靠的消息路由传输。所有实现均须遵守 SOLID 原则与极严苛的生产环境安全基线。

---

## 1. 模块概述 (Module Overview)

### 1.1 模块定位与职责
在整个 QQQ 交易助手中，`backend/push/` 目录属于**出境数据网关（Egress Data Gateway）**。其处于数据计算 model（Math Engines）之后，Web 控制台和企业微信服务器之前。它的两个核心文件职责明确、相互独立：
1. **`wechat_throttler.py`**：微信推送的“物理保镖”。负责处理发送频率限制（防微信服务官封）、超长报文优雅切割自愈，以及物理断网/接口挂单时的本地重试持久化。
2. **`llm_router.py`**：大模型调用的“智能大脑”。负责根据输入资产的维度（多模态 vs 纯数值）以及行情异动紧急度，自动路由到最经济、最高效的 LLM 节点，以最低成本和最高专业性输出对冲报告。

### 1.2 模块通信拓扑与时序流 (Topology & Sequential Flow)

```mermaid
sequenceDiagram
    autonumber
    participant S as Scheduler/Math Engines
    participant R as LLM Router
    participant T as WeChat Throttler
    participant DB as DuckDB Storage
    participant API as WeChat/LLM Server

    S->>R: 发送分析请求 (TaskRequest: 指标、快照、急迫度)
    alt 包含视觉图表 (Playwright 截图)
        R->>API: 路由至 Gemini 3.5 Flash (API)
        API-->>R: 返回多模态分析 MD
    else 纯数值逻辑 (急迫度 / 特征百分位爆表)
        R->>API: 自动选择 DeepSeek V4-Pro (API)
        API-->>R: 返回专家级深度对冲报告 MD
    else 纯数值逻辑 (常规盘整/例行汇报)
        R->>API: 自动选择 DeepSeek V4-Flash (API)
        API-->>R: 返回基础数值逻辑推演 MD
    end
    R-->>S: 返回最终分析 Markdown 文本
    S->>T: 请求推送至企业微信 (WeChatPushTask)
    
    rect rgb(200, 220, 255)
        note right of T: 令牌桶限流检查 (<= 15次/分钟)
        alt 令牌充足
            T->>T: 4096字节智能分段 & 代码块闭合自愈
            loop 每一子包 (Segment)
                T->>API: POST 发送至企业微信 Webhook
                alt 发送成功
                    API-->>T: 返回 200 OK
                else 微信报错 / 网络离线
                    T->>DB: 写入 failed_push_queue (PENDING)
                end
            end
        else 令牌不足 (桶空)
            T->>T: 将消息挂起，压入内存缓冲队列
            note right of T: 等待令牌注入后自动秒级喷发
        end
    end

    loop 30秒轮询
        T->>DB: 扫描 failed_push_queue (PENDING且达重试时间)
        DB-->>T: 返回待重试消息列表
        T->>T: 重新提交到推送队列
    end
```

### 1.3 核心依赖项
- **Python 异步标准库**：`asyncio`, `time`, `typing`, `uuid`
- **大模型客户端**：`google-generativeai` (Gemini), `openai` (DeepSeek API 兼容)
- **数据库驱动**：`duckdb` (用于离线推送消息持久化，共用全局 Connection)
- **正则表达式**：`re` (用于 Markdown 标签捕获与行拆分)

---

## 2. `backend/push/wechat_throttler.py` 详细规格说明

### 2.1 文件路径与单一职责 (SRP)
- **完整路径**：`backend/push/wechat_throttler.py`
- **单一职责**：
  - **必须做到**：管理企业微信消息的发送频次（每分钟最多 15 次，保留 5 次安全冗余）；处理单条消息的 Markdown 层次树结构切割，防止超过 4096 字节被企业微信拒载；实现对因网络或服务端故障发送失败的消息进行 DuckDB 持久化备份与 30 秒间隔的退避重试。
  - **绝对不能做到**：生成、拼装或润色 Markdown 文本（这是 `llm_router.py` 和 Prompt Engine 的职责）；处理交易逻辑、 Greeks 计算或持仓状态更新。

### 2.2 类定义、方法签名与接口规格

```python
import asyncio
import time
import uuid
from datetime import datetime
from enum import Enum
from typing import List, Optional, Tuple, Dict, Any
import duckdb

class PushStatus(str, Enum):
    PENDING = "PENDING"
    FAILED = "FAILED"
    SENT = "SENT"

class WeChatPushTask:
    """企业微信推送任务实体数据类"""
    def __init__(
        self,
        content: str,
        task_id: Optional[str] = None,
        recipient_url: Optional[str] = None,
        retry_count: int = 0,
        max_retries: int = 5,
        timestamp: Optional[datetime] = None
    ):
        self.task_id: str = task_id or f"msg_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        self.content: str = content
        self.recipient_url: str = recipient_url or ""  # 默认使用 config 中的 webhook
        self.retry_count: int = retry_count
        self.max_retries: int = max_retries
        self.timestamp: datetime = timestamp or datetime.now()

class TokenBucket:
    """令牌桶算法限流器"""
    def __init__(self, capacity: float, refill_rate: float):
        self.capacity: float = capacity          # 桶最大容量（如 15.0）
        self.refill_rate: float = refill_rate    # 每秒补充速率（如 15/60 = 0.25）
        self.tokens: float = capacity            # 当前可用令牌数
        self.last_update: float = time.time()    # 上次刷新时间戳
        self._lock = asyncio.Lock()

    async def consume(self, tokens_to_consume: float = 1.0) -> bool:
        """尝试消费指定数量的令牌，若不足则返回 False"""
        async with self._lock:
            self._refill()
            if self.tokens >= tokens_to_consume:
                self.tokens -= tokens_to_consume
                return True
            return False

    async def wait_and_consume(self, tokens_to_consume: float = 1.0) -> None:
        """强行阻塞等待，直到获取到足够令牌并消费"""
        while True:
            async with self._lock:
                self._refill()
                if self.tokens >= tokens_to_consume:
                    self.tokens -= tokens_to_consume
                    return
                # 计算需要等待的物理秒数
                needed_tokens = tokens_to_consume - self.tokens
                sleep_seconds = needed_tokens / self.refill_rate
            await asyncio.sleep(sleep_seconds)

    def _refill(self) -> None:
        """内部刷新令牌数量（无锁保护，必须在外部 Lock 块中调用）"""
        now = time.time()
        delta_t = now - self.last_update
        self.tokens = min(self.capacity, self.tokens + delta_t * self.refill_rate)
        self.last_update = now

class WeChatThrottler:
    """企业微信限流、切分、持久化与自动重试推送中心 (单例模式)"""
    def __init__(self, db_conn: duckdb.DuckDBPyConnection, webhook_url: str):
        self.db_conn: duckdb.DuckDBPyConnection = db_conn
        self.webhook_url: str = webhook_url
        # 令牌桶配置：最大容量 15 条，每秒自动生产 0.25 个令牌 (一分钟刚好 15 个)
        self.limiter = TokenBucket(capacity=15.0, refill_rate=15.0 / 60.0)
        self.memory_queue: asyncio.Queue[WeChatPushTask] = asyncio.Queue()
        self.is_running: bool = False
        self._worker_task: Optional[asyncio.Task] = None
        self._retry_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """拉起推送守护协程与 30s 自动补发扫描器"""
        self.is_running = True
        self._init_db_schema()
        self._worker_task = asyncio.create_task(self._process_queue())
        self._retry_task = asyncio.create_task(self._start_retry_loop())

    async def stop(self) -> None:
        """安全停止推送器"""
        self.is_running = False
        if self._worker_task:
            self._worker_task.cancel()
        if self._retry_task:
            self._retry_task.cancel()

    async def push_message(self, content: str, priority_high: bool = False) -> None:
        """外部调用入口：将消息内容包装成 WeChatPushTask 并压入待推送队列
        
        Args:
            content: 原始 Markdown 长文本消息。
            priority_high: 是否优先插队。若 True，则创建 Task 并直接从队列头部处理 (或由限流器强行阻塞发送)。
        """
        pass

    def _init_db_schema(self) -> None:
        """在 DuckDB 中建立失败消息表"""
        pass

    async def _process_queue(self) -> None:
        """主消费循环：从内存 queue 中调取任务，申请令牌，智能切分并调用微信 HTTP API"""
        pass

    def _split_markdown(self, content: str, max_bytes: int = 4000) -> List[str]:
        """将超过最大字节数的 Markdown 文本按换行或分割线自然切分为多个子包，
        并针对代码块(```)执行状态机自愈，返回合法子包列表
        """
        pass

    async def _send_http_payload(self, content: str, task: WeChatPushTask) -> bool:
        """物理执行 HTTP POST 企微 Webhook，返回是否成功"""
        pass

    async def _save_to_db(self, task: WeChatPushTask, error_msg: str) -> None:
        """将失败的任务写入 DuckDB 暂存"""
        pass

    async def _start_retry_loop(self) -> None:
        """每隔 30 秒，扫描 DuckDB 中的 PENDING 记录并执行退避重试"""
        pass
```

### 2.3 核心算法与逻辑实现指南 (Algorithms & Physics Formula)

#### 1) 令牌桶速率限制模型
系统必须严格控制企业微信 Webhook 调用频次。官方硬指标是 20次/分钟。本系统设置为 **15次/分钟** 的软件层面限制：
- **最大容量 $C = 15.0$**。
- **填充速率 $r = 0.25 \text{ tokens/s}$**。
- 每次发生**实际的 HTTP POST 企微接口请求**（一个长文本被拆为 $K$ 个子段，意味着将产生 $K$ 次请求），都必须向令牌桶申请 $K$ 个令牌：
  $$ T_t = \min(C, T_{t-\Delta t} + r \cdot \Delta t) $$
  如果当前桶内令牌 $T_t < 1.0$，程序计算补齐 1 个令牌所需的最短物理等待时间并进入非阻塞休眠：
  $$ t_{\text{wait}} = \frac{1.0 - T_t}{r} $$

#### 2) Markdown 树级智能切分与代码块自愈状态机
为应对 4096 字节的物理长度极限（单字节中文字符占 3 个字节，因此留 4000 字节作为安全阈值），系统绝不能通过 `content[:4000]` 的无脑暴力字符裁切，否则会把中文宽字符拦腰切断导致乱码，且破坏 Markdown 代码块的渲染：

```mermaid
graph TD
    Start[开始切分: 输入 Content, max_bytes=4000] --> Init[初始化: segments=[], curr_seg="", in_code=False, code_lang=""]
    Init --> SplitLines[按行 split: lines = Content.splitlines]
    
    LoopLines{遍历每一行 line} --> CheckBlock{是否以 ``` 开头?}
    
    CheckBlock -->|Yes| ToggleCode[翻转 in_code 状态]
    ToggleCode --> UpdateLang[解析并更新 code_lang]
    UpdateLang --> CheckLen
    
    CheckBlock -->|No| CheckLen{当前子段 curr_seg 字节数 + line 字节数 < max_bytes?}
    
    CheckLen -->|Yes| AppendLine[curr_seg += line + '\n']
    AppendLine --> NextLine[读取下一行]
    
    CheckLen -->|No| CloseSeg{in_code == True?}
    CloseSeg -->|Yes| CloseAndSave[curr_seg += '\n```\n' 闭合代码块 -> 存入 segments]
    CloseAndSave --> OpenNext[新子段初始化: curr_seg = '```' + code_lang + '\n' + line + '\n']
    OpenNext --> NextLine
    
    CloseSeg -->|No| SaveSeg[curr_seg 存入 segments]
    SaveSeg --> InitNext[新子段初始化: curr_seg = line + '\n']
    InitNext --> NextLine

    NextLine --> LoopLines
    AllLinesDone{所有行处理完毕?} --> FinalCheck{curr_seg 是否为空?}
    FinalCheck -->|No| SaveFinal[curr_seg 存入 segments]
    SaveFinal --> Return[返回 segments]
```

##### 状态机算法细节 (Python 干净代码样例)
```python
def _split_markdown(self, content: str, max_bytes: int = 4000) -> List[str]:
    lines = content.splitlines()
    segments = []
    current_segment = []
    current_bytes = 0
    
    in_code_block = False
    code_block_lang = "markdown"  # 默认代码块语言
    
    for line in lines:
        line_bytes = len(line.encode('utf-8')) + 1  # 计入换行符
        
        # 捕获 ``` 状态转换
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
            if in_code_block:
                # 提取代码块语言，例如 ```python
                lang = line.strip().lstrip("`").strip()
                code_block_lang = lang if lang else "markdown"
        
        # 预估加上这一行是否会超限
        # 考虑到如果需要自动补齐 ``` 尾部，需预留 10 字节安全裕度
        reserve_bytes = 10 if in_code_block else 0
        if current_bytes + line_bytes + reserve_bytes > max_bytes:
            if in_code_block:
                # 1. 强行闭合上一包的代码块
                current_segment.append("```")
                segments.append("\n".join(current_segment))
                # 2. 在下一包开头重开代码块并补齐语言标识
                current_segment = [f"```{code_block_lang}", line]
                current_bytes = len(f"```{code_block_lang}\n{line}\n".encode('utf-8'))
            else:
                # 正常切分
                segments.append("\n".join(current_segment))
                current_segment = [line]
                current_bytes = line_bytes
        else:
            current_segment.append(line)
            current_bytes += line_bytes

    if current_segment:
        # 如果最后还残留未闭合的代码块，执行物理修复
        if in_code_block:
            current_segment.append("```")
        segments.append("\n".join(current_segment))
        
    return [seg for seg in segments if seg.strip()]
```

#### 3) DuckDB 失败暂存与 30s 自动补发扫描算法
为保证推送不丢报，在 `wechat_throttler` 建立时必须创建一张独立的离线暂存表 `failed_push_queue`。

```sql
-- 暂存表 DDL
CREATE TABLE IF NOT EXISTS failed_push_queue (
    task_id VARCHAR(64) PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL,
    recipient_url TEXT NOT NULL,
    content TEXT NOT NULL,
    retry_count INTEGER DEFAULT 0,
    max_retries INTEGER DEFAULT 5,
    last_error TEXT,
    status VARCHAR(16) DEFAULT 'PENDING', -- PENDING, FAILED, SENT
    next_retry_time TIMESTAMP NOT NULL
);
```

##### 扫描重试机制 (The 30s Loop)
1. 协程每隔 30 秒执行一次查询：
   ```sql
   SELECT task_id, recipient_url, content, retry_count, max_retries 
   FROM failed_push_queue 
   WHERE status = 'PENDING' 
     AND next_retry_time <= CURRENT_TIMESTAMP 
     AND retry_count < max_retries 
   ORDER BY timestamp ASC;
   ```
2. 对拉出来的每个任务，重新包装成 `WeChatPushTask` 实体，再次投递（`push_message`）进行限流排队发送。
3. 若发送成功，执行 DML 状态更新：
   ```sql
   UPDATE failed_push_queue SET status = 'SENT', retry_count = retry_count + 1 WHERE task_id = ?;
   ```
4. 若发送失败，更新重试时间（采用指数退避机制 $2^{\text{retry\_count}} \times 30\text{ 秒}$）及错码：
   ```sql
   UPDATE failed_push_queue 
   SET retry_count = retry_count + 1, 
       next_retry_time = CURRENT_TIMESTAMP + INTERVAL '30 seconds', -- 示例简化
       last_error = ?,
       status = CASE WHEN retry_count + 1 >= max_retries THEN 'FAILED' ELSE 'PENDING' END
   WHERE task_id = ?;
   ```

### 2.4 数据校验、清洗与沙盒过滤 (Data Validation & Shaving)
- **输入合法性强自检**：在 `push_message` 和 `_send_http_payload` 前，必须剔除危险字符和敏感卡密数据（如富途 `unlock_password`、企业微信秘钥 Token、大模型 API-KEY 等）。敏感行如果误撞进推送内容，系统将自动采用 **星号（***）模糊脱敏**。
- **空内容剪枝**：如果消息体经过 `strip()` 后为空或仅含有 Markdown 空白符号，直接拦截，不占用任何队列和令牌配额。
- **去重幂等**：对内容进行 MD5 哈希计算，如果在短时间（如 5 秒内）收到相同哈希的推送请求，判定为指标计算的瞬态高频重入，**物理上直接丢弃重复帧**，从源头防止微信群被无意义的重复刷屏。

### 2.5 错误处理与降级回退 (WeChat Offline Fallback)
- **微信 API 全面瘫痪/离线恢复机制**：
  若企业微信 Webhook 持续返回 `40058` 或物理断网，系统绝不能阻塞核心计算引擎，必须立刻执行**数据降级**：
  1. 将全部堆积消息退避压入本地 DuckDB 的 `failed_push_queue` 中保存。
  2. 控制台指示灯闪烁黄色或红色警告（通过 WebSocket 广播消息给前端）。
  3. **控制台日志回退接收**：后端自动将推送消息的所有 Markdown 纯文本重定向输出到控制台底部的 `ConsoleLog` 滚动日志终端内，允许操盘手直接在 iPad 网页端阅读完整的期权深度报告，确保交易信息不断流！

### 2.6 验证与验收标准 (Acceptance Checklist)
- [ ] **限流平滑测试**：用测试脚本在一秒内并发推送 40 条信息，微信群内消息必须以每 4 秒一条（即一分钟最多 15 条）的平滑节奏逐条跳出，且未出现任何漏报。
- [ ] **超长切分测试**：传入一段包含复杂 Markdown 表格、Python 代码块且长度为 9000 字节的虚构分析报告。验证群内收到的两条分段消息，第一条尾部代码块正常闭合，第二条开头代码块正常重开，且两者内容能无缝拼接，无任何显示乱码。
- [ ] **断线容灾测试**：手动拔掉测试机网线，连续触发 3 条警报，确认 DuckDB `failed_push_queue` 表中新增了 3 条 `PENDING` 记录。插回网线后 30s 内，3 条消息被自动补发，且数据库状态完美变更为 `SENT`。

---

## 3. `backend/push/llm_router.py` 详细规格说明

### 3.1 文件路径与单一职责 (SRP)
- **完整路径**：`backend/push/llm_router.py`
- **单一职责**：
  - **必须做到**：在运行时根据任务类型（时序数值推理、Playwright 多模态视觉图表解析）智能裁决流流向；针对 DeepSeek 实施性能档位无缝自适应（Pro 与 Flash 自动切换）；构建统一、结构严谨的期权微观结构 Prompt（提示词模板系统）。
  - **绝对不能做到**：实现底层的 LLM API 物理网络连接建立（由对应的 SDK 包装库完成）；向企业微信或 WebSocket 发送任何物理报文（只返回解析好的 Markdown 文本供后续链路消费）。

### 3.2 类定义、方法签名与接口规格

```python
from enum import Enum
from typing import Dict, Any, List, Optional
from pydantic import BaseModel

class TaskType(str, Enum):
    VISUAL_ANALYSIS = "VISUAL_ANALYSIS"       # 多模态截图解析 (GEX Chart / Trend Screen)
    NUMERIC_REPORT = "NUMERIC_REPORT"         # 纯数值逻辑时序计算汇报
    POST_TRADE_REVIEW = "POST_TRADE_REVIEW"   # 盘后交易对账与心理学复盘

class UrgencyLevel(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

class TaskRequest(BaseModel):
    task_id: str
    task_type: TaskType
    urgency: UrgencyLevel = UrgencyLevel.NORMAL
    data_payload: Dict[str, Any]             # 包含 OFI, OBI, VPIN, GEX 等数值字典
    visual_payload: Optional[List[str]] = None # 图片文件绝对路径或 Base64 编码列表
    system_prompt_appendix: Optional[str] = None # 前端 UI 在线编辑注入的 System Prompt 补丁

class RoutingResult(BaseModel):
    routed_model: str                        # 选定的物理模型名称, e.g. "gemini-3.5-flash", "deepseek-v4-pro", "deepseek-v4-flash"
    prompt_used: str                         # 最终拼装 of 提示词原文
    generation_time_ms: float = 0.0          # LLM 耗时
    tokens_consumed: Dict[str, int]          # 输入输出 Token 计数

class LLMRouter:
    """大模型智能流向控制器"""
    def __init__(self, gemini_api_key: str, deepseek_api_key: str):
        self.gemini_api_key: str = gemini_api_key
        self.deepseek_api_key: str = deepseek_api_key
        self._init_clients()

    def _init_clients(self) -> None:
        """初始化大模型物理 API Client"""
        pass

    async def route_task(self, request: TaskRequest) -> RoutingResult:
        """核心路由裁决引擎
        
        执行以下自适应决策树：
        1. 检查是否存在 visual_payload。若有，强制分流至 Gemini 3.5 Flash 节点。
        2. 若为纯数值逻辑，检查行情是否异动。
        3. 判断是否触发 DeepSeek-V4-Pro (高紧急度) 还是 DeepSeek-V4-Flash (常规)。
        """
        pass

    def _should_trigger_pro(self, payload: Dict[str, Any], urgency: UrgencyLevel) -> bool:
        """自适应异动检测算法：读取 GEX/OFI/OBI/VPIN 是否突破极端百分位数"""
        pass

    def _build_prompt(self, request: TaskRequest) -> str:
        """拼接系统 Prompt 模板与当前市场状态上下文"""
        pass
```

### 3.3 核心算法与逻辑实现指南 (Algorithms & Decision Trees)

#### 1) 智能路由分流决策流与异动判定算法
当一个 `TaskRequest` 进入 `route_task` 时，决策树会依照以下逻辑执行：

```mermaid
graph TD
    Request[收到 TaskRequest] --> IsVisual{1. 存在 visual_payload 或类型为 VISUAL_ANALYSIS?}
    
    IsVisual -->|Yes| RouteGemini[路由至 Gemini 3.5 Flash<br>· 极强多模态<br>· 超低延迟与费用]
    IsVisual -->|No| CheckUrgency{2. Urgency 为 HIGH/CRITICAL?}
    
    CheckUrgency -->|Yes| RouteDSPro[路由至 DeepSeek V4-Pro<br>· 专家级逻辑推理<br>· 深度心智对冲模型]
    CheckUrgency -->|No| ExtractMetrics[3. 提取 data_payload 中的核心物理指标]
    
    ExtractMetrics --> CheckMetrics{指标是否触发月度极值边界?<br>· GEX 翻转: Spot 贴近 G-Spot<br>· OFI% 或 OBI% <=0.02 或 >=0.98<br>· VPIN% >=0.95}
    
    CheckMetrics -->|Yes| RouteDSPro
    CheckMetrics -->|No| RouteDSFlash[路由至 DeepSeek V4-Flash<br>· 高速低成本<br>· 纯时序数值基础推理]
```

##### 极值判定逻辑 (Python 代码级实现)
```python
def _should_trigger_pro(self, payload: Dict[str, Any], urgency: UrgencyLevel) -> bool:
    # 1. 物理紧急度最高级别直接触发
    if urgency in (UrgencyLevel.HIGH, UrgencyLevel.CRITICAL):
        return True
        
    # 2. 提取市场微观指标的滚动历史分位数
    ofi_percentile = payload.get("ofi_percentile", 0.5)
    obi_percentile = payload.get("obi_percentile", 0.5)
    vpin_percentile = payload.get("vpin_percentile", 0.5)
    
    # 3. 检查是否发生 GEX Flip 线跨越或极其贴近平值
    spot_price = payload.get("spot_price", 0.0)
    gex_flip_line = payload.get("gex_flip_line", 0.0)
    gex_proximity = abs(spot_price - gex_flip_line) / spot_price if spot_price > 0 else 1.0
    
    # 4. 判断极值触发条件 (OFI/OBI 触发 2% 极端长尾，VPIN 触发 5% 严重毒性)
    if ofi_percentile >= 0.98 or ofi_percentile <= 0.02:
        return True
    if obi_percentile >= 0.98 or obi_percentile <= 0.02:
        return True
    if vpin_percentile >= 0.95:
        return True
    if gex_proximity <= 0.005:  # 股价与 Gamma Flip 翻转线距离在 0.5% 以内
        return True
        
    return False
```

#### 2) 结构化提示词构造系统 (Prompt Construction System)
为了让 LLM 摆脱无意义的文学抒情，产出符合“华尔街高级做市商与心理对冲专家”的硬核分析报告，`llm_router.py` 必须使用以下严格的 **Prompt 构造框架**：

##### 提示词组件组成
1. **System Core (角色与灵魂声明)**：
   > “你是一名拥有 15 年买方高频自营背景的 QQQ 期权做市商首席分析师。你熟稔做市商对冲盘（Delta/Gamma hedging）对现货的磁铁吸引力，并擅长在盘中根据 OFI、OBI、VPIN 指标探测知情机构大鳄的疯狂扫货踪迹。你说话风格极其专业、严谨、多用客观数字，绝不包含无用废话、情绪化看涨看跌。你输出的每一句点评都必须紧扣 Gamma 对冲动力学与微观结构力量。”
2. **Current Context (市场状态快照 Markdown 数据区)**：
   将 `data_payload` 中的实时数值转化为高度格式化的表格或键值对注入，并显示历史分位数：
   ```markdown
   【当前 QQQ 实时微观数据快照】
   - 现货股价: $spot_price (距离零 Gamma 翻转线 $gex_proximity_pct)
   - 订单流不平衡度 (OFI): $ofi_value (30天历史分位数: $ofi_percentile_pct)
   - 盘口挂单不平衡度 (OBI): $obi_value (30天历史分位数: $obi_percentile_pct)
   - 成交量毒性概率 (VPIN): $vpin_value (30天历史分位数: $vpin_percentile_pct)
   - 实时 IV 漂移因子 (Shift Factor): $iv_shift_factor
   ```
3. **Reasoning Steps (显式推理链指示)**：
   > “请严格执行以下三步推理分析：
   > 1. 解析当前现货股价所处的 Gamma 敞口区间（正/负 Gamma 磁铁区），研判做市商在当前位置是充当『减震器』还是『助推/加速器』。
   > 2. 交叉印证 OFI、OBI 与 VPIN 分位数。判断当前成交是属于中性散户无序博弈，还是存在严重的机构内幕知情交易（毒性高企），推演当前买卖压力是否具备月度级别持续性。
   > 3. 给出精确、不带情感倾向、包含具体期权策略（如 Sell Call/Buy Put/Iron Condor）的做市商视角风险防御应对指令。”
4. **UI Injection Core (用户自定义注入)**：
   若前端 `TaskRequest` 中含有 `system_prompt_appendix`，系统将作为最优先控制参数追加至 Prompt 底部。

### 3.4 异常处理与降级回退 (LLM Offline Fallback)
- **API 接口调用失败（断网/欠费/超时/频率限制）**：
  大模型 API 在行情剧震时极易超时（Futu 回调或网络抖动）。
  1. **超时机制**：对 LLM HTTP 请求设置 15s 硬性超时，防止协程卡死。
  2. **模型优雅降载**：若 DeepSeek V4-Pro 报错，系统自动回退降级到 DeepSeek V4-Flash；若 DeepSeek 全线瘫痪，系统自动尝试调用 Gemini 3.5 Flash 进行纯数值解析；若所有大模型 API 均无法访问，系统执行**无模型纯数值规则备用引擎 (Fallback Local Rule Engine)**：
     - 系统不再生成 AI 润色的 Markdown，而是采用纯 Python 硬编码拼接出一份**纯数据快照模板**，追加 `[⚠️ AI 分析服务当前离线 - 切换至本地硬规则引擎输出]` 警告标头，并直接投递给 `wechat_throttler`。确保操盘手在最恶劣的环境下依然能收到最底层的纯数值报警！

### 3.5 验证与验收标准 (Acceptance Checklist)
- [ ] **多模态路径路由验证**：在测试用例中往 Payload 传入图片字节，确认路由结果 `routed_model` 必须输出为 `gemini-3.5-flash`，生成耗时控制在 2.5 秒以内。
- [ ] **自适应降频与自动升档测试**：
  - 传入常规参数（各指标分位数均在 `0.5` 附近），确认系统选择的是低成本的 `deepseek-v4-flash`。
  - 手动修改 OFI 百分位数至 `0.99`（爆表），触发分析，确认系统在零延迟下自动切换并调用了 `deepseek-v4-pro`。
- [ ] **UI 提示词覆盖测试**：在 Web 控台上编辑 “只用粤语输出” 附加提示词，触发强启，检查最终 Prompt 尾部已包含此附加文本，且收到大模型的正确粤语分析。

---

## 4. 日志规范与监控指标 (Logging & Monitoring)

### 4.1 统一日志格式要求
本模块中所有关键行为必须打日志，格式严格遵循：
`[Timestamp] [LEVEL] [MODULE] Message`

#### 1) WeChat Throttler 日志示范
- **正常限流排队 (INFO)**：
  `[2026-06-26 16:55:00] [INFO] [WECHAT_QUEUE] Memory queue received message 'GEX Alert'. Token count: 12.5. Consuming 1 token.`
- **限流挂起排队 (WARN)**：
  `[2026-06-26 16:55:12] [WARN] [WECHAT_QUEUE] Token bucket exhausted (Tokens: 0.12). Message 'Regular Report' delayed. Waiting for 3.52s...`
- **发送失败写入 DuckDB (ERROR)**：
  `[2026-06-26 16:55:45] [ERROR] [WECHAT_QUEUE] Failed to push segment 1 for Task 'msg_10293'. Server returned 40058 (rate limit). Persisted to DuckDB pending queue.`

#### 2) LLM Router 日志示范
- **模型自适应路由决策 (INFO)**：
  `[2026-06-26 16:56:01] [INFO] [LLM_ROUTER] Urgency normal but OFI percentile is 0.99 (Extreme). Routing to [deepseek-v4-pro] for professional reasoning.`
- **API 超时降级 (WARN)**：
  `[2026-06-26 16:56:16] [WARN] [LLM_ROUTER] DeepSeek V4-Pro API Timeout (15s limit reached). Gracefully failing back to [deepseek-v4-flash].`

### 4.2 关键性能监控指标 (Prometheus/Log Metrics)
开发实现中需对以下特征进行全局变量累加，供控制台 [ConsoleLog](file:///d:/kc/Desktop/OrderFlowTrade/frontend/src/components/ConsoleLog.tsx) 以及 JSON 探针随时点击查看：
1. `wechat_total_pushed_count`: 企业微信成功发送的子段包总数。
2. `wechat_failed_persisted_count`: 当前存储在 DuckDB 中的失败消息堆积数。
3. `llm_total_calls`: 大模型调用总次数。
4. `llm_router_routing_ratio`: 模型路由分布率（Gemini vs DS Pro vs DS Flash 的占比）。
5. `llm_average_latency_ms`: 大模型平均响应时间（毫秒）。

---

## 5. 集成验证与黄金测试用例 (Integration Verification & Golden Test Cases)

为验证本智能推送与路由模块已具备上线要求，开发人员在 dev 分支合入 main 分支前，必须完整跑通以下两套**黄金测试场景**并让 AI 证明输出结果：

### 场景 A：极端大行情爆发下的 “LLM 智能升档 + 企微令牌桶限流自愈” 联合测试
- **测试前置状态**：
  1. 设定当前 QQQ 股价 $S = 450.0$，Zero Gamma Flip 翻转线 $G = 451.0$（股价处于负 Gamma 区边缘）。
  2. 模拟注入瞬时 OFI 飙升至 `12000`（30天历史分位数 `0.99`）、VPIN 飙升至 `0.89`（30天历史分位数 `0.97`）。
  3. 连续发送 20 次手动推送请求（模拟日内大波动时，高频 1m 报告、期权异动、持仓预警交叉触发）。
- **预期通过现象**：
  1. `llm_router` 识别出 OFI 百分位数 `0.99` 和 VPIN 百分位数 `0.97` 触发月度极值边界，**完全不经过** `deepseek-v4-flash`，瞬间全部升档路由至 `deepseek-v4-pro` 进行高阶对冲推理。
  2. 生成的 20 份分析报告进入 `wechat_throttler`。
  3. 企微限流器开始控流，在第一分钟内仅流出 15 条消息，剩余 5 条消息在内存队列中挂起。
  4. 每条分析文本如果由于包含过多表格导致超过 4000 字节，会被切分为 Sub-segments，且每个切片末尾和开头都带有完美对应的 ```` 标记，企微群内排版整齐漂亮，无任何排版渲染崩溃。
  5. 20s 后，测试人员手动断开网络。剩余挂起的消息和未发出的消息自动判定发送失败，**无痛写入 DuckDB** 的 `failed_push_queue` 中并标注为 `PENDING`。
  6. 10s 后恢复网络。30s 轮询自动扫描到 DuckDB 中的消息，重新将其读入并排队补发，最终微信群内成功补齐所有 20条大行情报告。

### 场景 B：盘后交易组合拼装 + 导师多模态心理复盘测试
- **测试前置状态**：
  1. 模拟注入一笔复杂的 QQQ 0DTE 期权交易。用户在 14:15:30 买入 QQQ-450-CALL，同时卖出 QQQ-455-CALL（拼装为牛市价差 Bull Spread 组合）。
  2. 启动 Playwright 无头浏览器，截取此时刻的 QQQ 1分钟 K 线趋势图及 GEX 实时剖面分布图。
  3. 发起 `POST_TRADE_REVIEW` 任务。
- **预期通过现象**：
  1. `llm_router` 识别到请求中包含 Playwright 截图文件，自动将其分流路由至 **Gemini 3.5 Flash** 进行多模态视觉处理。
  2. 路由器成功将 K线图和 GEX 剖面图以图片 Base64/文件路径形式喂给 Gemini，并在 Prompt 中配合了做市商专属对冲提示词。
  3. Gemini 准确在图表中识别出了“价格上涨受阻于 Gamma Peak 能级，多头筹码出现高位分歧”的视觉特征，并输出了一份 Markdown 格式的、不带情绪化的、包含成交点微观指标（OFI/OBI）还原的“交易案发现场导师复盘报告”。
  4. 最终生成的 Markdown 复盘文本被优雅写入 DuckDB `trade_reviews` 表中，完成日度持仓对账和做市商反思落库。
