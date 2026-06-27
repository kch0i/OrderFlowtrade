# QQQ Option GEX & Market Microstructure - 数据库设计与物理底表架构文档

本项目使用 **DuckDB** 作为核心分析型高性能时序存储引擎。本文档详细阐述了系统的数据库选型考量、多线程安全锁定机制、自愈死锁防范设计，以及 6 张核心数据表的完整物理 schema 与字段规范。

---

## 一、 数据库架构与技术选型

### 1. 为什么选择 DuckDB？
在美股高频期权 GEX（Gamma Exposure）计算与订单流微观结构（OFI, OBI, VPIN）分析场景下，传统的数据库（如 SQLite、MySQL）或专有时序数据库（如 InfluxDB）往往面临痛点。本项目选用 **DuckDB**，因其具有以下独特优势：
1. **高性能列式存储**：针对 OLAP（分析型查询，如计算过去 30天 OFI 的 CDF 分位数）进行了极致优化。采用向量化执行引擎，单核每秒可处理数千万行数据，速度比 SQLite 快 100-1000 倍。
2. **免服务端嵌入式设计**：像 SQLite 一样以单个物理文件（`storage.db`）形式存在，无需独立部署和运维庞大的数据库服务。极度适合局域网仿真、iPad 跨平台连接及轻量化部署。
3. **完美对接 Python 数据科学栈**：原生支持将查询结果直接输出为 **Pandas DataFrame**、**Numpy NDArray** 或 **Apache Arrow**，实现计算链上的零拷贝，大幅缩短从时序提取到希腊字母 B-S 拟合的时间。
4. **强大的 SQL 时序分析支持**：支持 `ASOF JOIN`（用于不齐平时序对齐）、窗口函数、以及直接在 SQL 中调用复杂的聚合和时间范围截断（例如 `INTERVAL 30 DAY`）。

---

## 二、 线程安全与自愈锁定模型

由于 DuckDB 的物理文件在同一时刻**只允许单个物理进程以 Read-Write 模式打开**，且在执行写入（INSERT/UPDATE）时要求绝对互斥。而在我们的高频系统中：
* **FastAPI Web 主进程**（事件循环及 HTTP/WebSocket 协程）需要不间断读取和持久化指标；
* **富途 OpenD API 回调工作线程**（独立的 C++ 物理线程）需要在收到逐笔或摆盘推送时实时将指标存入时序。

为了彻底杜绝多线程写冲突、并发物理锁损坏（Database locked）以及 asyncio/thread 死锁，我们设计了 **“单连接 + 物理互斥锁 + 5秒自愈超时”** 的线程安全保障模型（定义于 `backend/db/connection.py`）：

```mermaid
sequenceDiagram
    participant Worker as 高频回调/HTTP 线程
    participant Provider as DuckDBConnectionProvider
    participant Lock as 物理排他锁 (threading.Lock)
    participant DB as DuckDB 物理文件 (storage.db)

    Worker->>Provider: get_db_connection() / with get_lock()
    Provider->>Lock: acquire(timeout=5.0)
    alt 锁获取成功
        Lock-->>Provider: OK
        Provider->>DB: 执行高频 DML / 查询
        DB-->>Provider: 结果集
        Provider-->>Worker: yield connection
        Worker->>Lock: release() (finally 块强制释放)
    else 锁获取超时 (5秒死锁检测)
        Lock-->>Provider: Timeout
        Provider->>Provider: 打印 ERROR 日志告警
        Provider->>Lock: force release() & reset
        Provider->>Lock: re-acquire() 强行自愈获取
        Provider->>DB: 恢复执行
    end
```

### 核心保障点：
1. **单连接复用（Single Connection Pool）**：通过 `DuckDBConnectionProvider` 确保整个 Python 进程生命周期中仅实例化一个 `duckdb.connect` 连接句柄。
2. **物理重试与自愈（Self-Healing Lock Timeout）**：如果在高频并发写下某个慢查询/物理锁定超过 `5.0 秒` 触发阻塞，系统会自动捕获该异常，在后台打出 ERROR 告警，并**强制执行 `lock.release()` 强行释放并重置物理锁**，防止整个交易系统死锁挂起。

---

## 三、 核心物理表设计规范

系统启动时，数据库自举程序（Bootstrap）会自动执行检查并创建以下 6 张核心物理数据表：

### 1. `market_quotes_history` (高频价格与希腊字母时序表)
* **定位**：记录 QQQ 标的正股和各行权价期权的秒级高频价格、隐波及希腊字母，用作 GEX 曲线日内回溯及风险监控。
* **物理定义**：
  ```sql
  CREATE TABLE IF NOT EXISTS market_quotes_history (
      timestamp TIMESTAMP,            -- 物理时间戳 (精确到毫秒)
      code VARCHAR(32),               -- 合约/正股代码 (如 'US.QQQ' 或 'US.QQQ260626C450000')
      last_price DOUBLE,              -- 最新价 / 标的价格 S / 期权权利金 price
      volume INTEGER,                 -- 累计成交量
      open_interest INTEGER,          -- 未平仓合约数 (持仓量)
      iv DOUBLE,                      -- 隐含波动率 (以小数计，如 0.185 代表 18.5%)
      delta DOUBLE,                   -- 期权 Delta 希腊值
      gamma DOUBLE,                   -- 期权 Gamma 希腊值
      vega DOUBLE,                    -- 期权 Vega 希腊值
      theta DOUBLE,                   -- 期权 Theta 希腊值
      PRIMARY KEY (timestamp, code)   -- 复合主键保证特定时间点单合约的唯一性
  );
  ```

### 2. `micro_metrics_history` (市场微观不平衡指标历史表)
* **定位**：存放高频计算出的 OBI、OFI、VPIN 等微观不平衡度指标。此表为 `QuantileNormalizer` 计算滚动 30 天 CDF（累积分布函数）百分比分位数的绝对物理源。
* **物理定义**：
  ```sql
  CREATE TABLE IF NOT EXISTS micro_metrics_history (
      timestamp TIMESTAMP PRIMARY KEY, -- 物理写入时间戳 (主键)
      ticker VARCHAR(16),              -- 标的资产代码 (默认 'US.QQQ')
      ofi DOUBLE,                      -- 挂单失衡流 (Order Flow Imbalance) 绝对值
      obi DOUBLE,                      -- 挂单簿深度失衡度 (Order Book Imbalance, 区间[-1, 1])
      vpin DOUBLE,                     -- 量毒概率 (Volume-Synchronized Probability of Toxicity, 区间[0, 1])
      iv_shift DOUBLE                  -- ATM 隐含波动率实时盘中偏置因子 (默认 1.0)
  );
  ```

### 3. `gex_profiles` (做市商 Gamma 风险敞口日内快照表)
* **定位**：每 2 秒计算一次的做市商 Gamma 敞口剖面。用于回溯和分析大资金盘中在特定行权价上的防御能级与期权引力区（如 G-Spot 零轴点）。
* **物理定义**：
  ```sql
  CREATE TABLE IF NOT EXISTS gex_profiles (
      timestamp TIMESTAMP,             -- 剖面计算快照时间戳
      ticker VARCHAR(16),              -- 标的代码 (默认 'US.QQQ')
      strike DOUBLE,                   -- 行权价 (单位: 美元)
      call_gex DOUBLE,                 -- 看涨期权贡献的 Gamma 敞口 (做市商多头/空头 Gamma 轧差值)
      put_gex DOUBLE,                  -- 看跌期权贡献的 Gamma 敞口 (常表现为负值)
      total_gex DOUBLE,                -- 该行权价上的多空 Gamma 总敞口
      PRIMARY KEY (timestamp, ticker, strike) -- 保证快照时行权价层级的唯一性
  );
  ```

### 4. `position_inventory` (交易账户实时持仓存量表)
* **定位**：用于跟踪和同步实盘/模拟账户中的正股与多腿期权持仓。在系统启动时通过 API 强行核对，并在日内由交易推送（Order Handler）实时增量维护，以支持风险大盘计算。
* **物理定义**：
  ```sql
  CREATE TABLE IF NOT EXISTS position_inventory (
      acc_id VARCHAR(32),              -- 富途证券交易物理账号 ID
      code VARCHAR(32),                -- 持仓代码 (如 'US.QQQ'、期权代码)
      qty INTEGER,                     -- 当前持仓头寸 (股数/张数。正数为多头，负数为空头)
      cost_price DOUBLE,               -- 持仓平均建仓成本 (开仓成本均价)
      updated_time TIMESTAMP,          -- 头寸最后一次变动/更新的物理时间
      PRIMARY KEY (acc_id, code)       -- 账户内单代码的唯一性
  );
  ```

### 5. `trade_reviews` (盘后交易导师多模态诊断与心理偏离评估表)
* **定位**：存储 AI 导师（DeepSeek/Gemini）每天收盘后对账户行为、心理偏差诊断生成的 Markdown 点评报告与评分。
* **物理定义**：
  ```sql
  CREATE TABLE IF NOT EXISTS trade_reviews (
      date DATE PRIMARY KEY,           -- 复盘日期 (天级主键)
      acc_id VARCHAR(32),              -- 被诊断的交易账户 ID
      grade VARCHAR(2),                -- 盘后 AI 导师评分 (如 'A+', 'B', 'D')
      raw_review_md TEXT,              -- 盘后多模态解说报告 Markdown 格式原文文本
      psych_biases TEXT                -- 心理认知偏差评估分值 (JSON 字符串，格式如 '{"FOMO": 0.82, "loss_aversion": 0.18}')
  );
  ```

### 6. `wechat_retry_queue` (企业微信消息容灾重试时序表)
* **定位**：企业微信自愈消息通知队列。当遇到局域网掉线、公网网络抖动导致企微推送超时或遭遇 42001 限流错误时，消息会自动持久化存入此重试队列，由后台自愈线程退避重试，保证交易风控警报 100% 物理可达。
* **物理定义**：
  ```sql
  CREATE TABLE IF NOT EXISTS wechat_retry_queue (
      msg_id VARCHAR(64) PRIMARY KEY,  -- 微信消息唯一 UUID (主键)
      timestamp TIMESTAMP,             -- 消息首次产生的时间戳
      message TEXT,                    -- 推送消息的文本内容 (包括 Markdown 卡片)
      status VARCHAR(16),              -- 消息发送状态 ('pending' 等待重试, 'failed' 彻底失败, 'sent' 已成功送达)
      retry_count INTEGER,             -- 当前已重试的物理次数
      last_error TEXT                  -- 上一次企微服务器返回的错误日志信息 (用于自愈追踪)
  );
  ```

---

## 四、 常用分析 SQL 示例说明

### 1. 计算过去 30 天微观指标的均值与标准差 (CDF 初始校准)
```sql
SELECT 
    AVG(ofi) as ofi_mean, STDDEV(ofi) as ofi_std,
    AVG(obi) as obi_mean, STDDEV(obi) as obi_std,
    AVG(vpin) as vpin_mean, STDDEV(vpin) as vpin_std
FROM micro_metrics_history 
WHERE timestamp >= NOW() - INTERVAL 30 DAY;
```

### 2. 盘中高频聚合指定行权价区间的累计 GEX 变化
```sql
SELECT 
    DATE_TRUNC('minute', timestamp) as minute_tick,
    SUM(total_gex) as net_gamma_exposure
FROM gex_profiles
WHERE strike BETWEEN 445.0 AND 455.0
GROUP BY minute_tick
ORDER BY minute_tick DESC
LIMIT 100;
```
