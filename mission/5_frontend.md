# QQQ 期权 GEX & 市场微观结构系统前端规范 (5_frontend.md)

本任务书旨在详细定义 **QQQ 期权 GEX & 市场微观结构交易系统** 的前端控制台（Web Console）设计与开发指标。前端将作为整个系统的“参数微调实验室”与“高阶可视化诊断中心”，严格遵循单一职责原则（SRP），将数据展示、高频指标接收、本地风险模拟与异步任务步进器无缝融合。

系统采用 **React (Vite) + TypeScript + TailwindCSS + Recharts/Canvas** 的纯前端高阶架构。页面整体呈现**现代半透明磨砂玻璃极简暗黑风 (Premium Glassmorphic Dark Mode)**。

---

## 一、 前端整体架构与技术栈

### 1.1 技术栈选型 (Technology Stack)
*   **基础框架**：React 18 (基于 Vite 构建，保障 HMR 毫秒级热更新)。
*   **语言环境**：TypeScript (开启 `strict` 编码模式，杜绝 `any` 类型，提供完备的类型安全约束)。
*   **样式库**：TailwindCSS。配合 `tailwind-merge` 和 `clsx` 提供精细、高效的 CSS 类拼装，彻底去除繁琐的 `.css` 样式文件。
*   **图表渲染引擎**：
    *   **GexChart**：使用 **Recharts** 绘制高交互性双曲线，或直接使用 **HTML5 Canvas** 自研轻量级高性能离屏渲染，保证在 100ms 级 WebSocket 高频行情广播下，页面不抖动、不掉帧。
    *   **MicroMetrics**：使用 Canvas 绘制轻量级实时仪表盘（Gauge）与滚动火浪时序图（Sparklines）。
*   **网络通信**：标准 WebSocket 长连接。前端建立本地重连状态机，支持断线自动指数退避重试与心跳保活。

### 1.2 玻璃磨砂暗黑设计规范 (Glassmorphic Dark Mode Tokens)
所有组件样式必须强对齐以下设计令牌（Design Tokens）：
*   **背景色 (Background)**：`bg-slate-950/80` 或 `bg-zinc-950/85`，配合 `backdrop-blur-md` 呈现半透明磨砂毛玻璃质感。
*   **边框线 (Borders)**：`border border-white/10` 或 `border-zinc-800/80`。
*   **阴影光效 (Glows)**：
    *   绿色发光：`shadow-[0_0_15px_rgba(16,185,129,0.15)]`
    *   黄色发光：`shadow-[0_0_15px_rgba(245,158,11,0.15)]`
    *   红色发光：`shadow-[0_0_15px_rgba(239,68,68,0.15)]`
*   **排版配色 (Typography)**：
    *   主标题/关键数值：`text-zinc-100` (`font-semibold`)
    *   次级属性/说明标签：`text-zinc-400`
    *   失效或静默状态：`text-zinc-600`
*   **高亮色系 (Highlights)**：
    *   买方/在线/正 Gamma：`text-emerald-400` (或 `#10B981`)
    *   卖方/重连/零 Gamma：`text-amber-400` (或 `#F59E0B`)
    *   极值/断开/负 Gamma：`text-rose-400` (或 `#EF4444`)

---

## 二、 目录结构与单一职责定义

前端目录结构必须严格按以下规范组织，不设多余中间层：

```
frontend/
├── src/
│   ├── main.tsx                # 前端渲染总入口 (绑定 React DOM)
│   ├── index.css               # TailwindCSS 基础原语与通用动画
│   ├── App.tsx                 # 布局骨架与全局状态核心容器
│   ├── hooks/
│   │   └── useWebSocket.ts     # 【单一职责】专职网络长连接与数据包分发
│   ├── components/
│   │   ├── FutuStatus.tsx      # 【单一职责】富途/后端连接状态呼吸指示灯
│   │   ├── GexChart.tsx        # 【单一职责】全链 GEX 实体/虚线双曲线图与 BS 模拟
│   │   ├── MicroMetrics.tsx    # 【单一职责】OFI / OBI / VPIN 仪表盘与百分位时序
│   │   ├── StepperPanel.tsx    # 【单一职责】手动强启异步任务的可视化状态步进器
│   │   └── ConsoleLog.tsx      # 【单一职责】分通道终端滚动日志与 Trace Probe 模态框
│   └── utils/
│       └── bsGreeks.ts         # 【单一职责】客户端纯 JS 级 Black-Scholes Greeks 计算引擎
```

---

## 三、 详细文件与组件规格说明

### 3.1 `frontend/src/hooks/useWebSocket.ts` (状态与网络同步)

#### 1) 单一职责 (SRP)
*   **必须做**：专职维护与后端 FastAPI 的 WebSocket 长连接；处理断线退避算法与心跳 PING-PONG；解析、校验、归一化收到的每一帧数据，将对应的数据包更新至 React 局部状态，并提供用于手动触发异步后台任务的 `send` 发送方法。
*   **绝对不能做**：禁止在此 Hook 内编写任何 UI 渲染代码、黑盒本地计算 Greeks 或写盘存储。

#### 2) TypeScript 类型与通讯协议契约 (WebSocket Contract)
```typescript
export type ConnectionStatus = 'CONNECTED' | 'RECONNECTING' | 'DISCONNECTED';

// 数据包大分类标签
export type PacketType =
  | 'HEARTBEAT_PONG'
  | 'TICKER_BROADCAST'
  | 'ORDERBOOK_BROADCAST'
  | 'GEX_PROFILE_BROADCAST'
  | 'MICRO_METRICS_BROADCAST'
  | 'POSITION_INVENTORY_BROADCAST'
  | 'STEPPER_EVENT'
  | 'SYSTEM_LOG_EVENT';

export interface WSPacket<T = any> {
  type: PacketType;
  timestamp: string; // ISO 8601 格式
  payload: T;
}

// 逐笔明细 payload
export interface TickerPayload {
  code: string;
  sequence: number;
  time: string;
  price: number;
  volume: number;
  direction: 'BUY' | 'SELL' | 'NEUTRAL';
}

// 摆盘 payload (支持四十档)
export interface DepthItem {
  price: number;
  volume: number;
  orderCount: number;
}
export interface OrderBookPayload {
  code: string;
  asks: DepthItem[];
  bids: DepthItem[];
}

// 全链 GEX 原始剖面 payload
export interface GexItem {
  strike: number;
  callGex: number;
  putGex: number;
  totalGex: number;
  oi: number;
  iv: number;
  gamma: number;
}
export interface GexProfilePayload {
  ticker: string;
  spotPrice: number;
  profile: GexItem[];
}

// 市场微观结构指标 payload
export interface MicroMetricsPayload {
  timestamp: string;
  ofi: number;
  ofiPercentile: number; // 0.00 ~ 1.00
  obi: number;
  obiPercentile: number;
  vpin: number;
  vpinPercentile: number;
  ivShift: number;
}

// 异步任务步进事件 payload
export interface StepperPayload {
  taskId: string;
  taskName: string;
  currentStep: number;
  totalSteps: number;
  stepMessage: string;
  status: 'PENDING' | 'RUNNING' | 'SUCCESS' | 'FAILED';
  subLogLine?: string; // 实时子日志行
}

// 实时滚动日志 payload
export interface LogPayload {
  id: string;
  timestamp: string;
  level: 'DEBUG' | 'INFO' | 'WARN' | 'ERROR';
  module: 'FUTU' | 'DUCKDB' | 'WECHAT' | 'LLM' | 'MATH' | 'SYSTEM';
  message: string;
  traceData?: string; // 点击后展示的 JSON Payload 或 AI Prompt，可空
}

// Hook 返回的 API 接口
export interface UseWebSocketReturn {
  status: ConnectionStatus;
  ticker: TickerPayload | null;
  orderBook: OrderBookPayload | null;
  gexProfile: GexProfilePayload | null;
  microMetrics: MicroMetricsPayload | null;
  positions: any[];
  stepper: StepperPayload | null;
  logs: LogPayload[];
  sendMessage: (action: string, data: any) => void;
  clearLogs: () => void;
}
```

#### 3) 核心逻辑与重连算法设计
*   **客户端退避补连逻辑 (Exponential Backoff)**：
    *   初始重试间隔：`1000ms`。
    *   若失败，则下一次尝试的等待间隔为：`Math.min(30000, previousDelay * 1.5) + Math.random() * 500`（添加随机扰动避免网络请求踩踏）。
    *   最大等待延迟上限为 `30000ms`。
*   **心跳保活 (Heartbeat Machine)**：
    *   客户端每 `5000ms` 发送一个自定义心跳空包 `{"type": "PING"}`。
    *   启动一个延迟为 `4000ms` 的“断线审判计时器”。如果在 `4000ms` 内没有收到后端的 `{"type": "HEARTBEAT_PONG"}` 响应，将本地状态立刻降级为 `RECONNECTING` 并强制执行 `ws.close()` 以触发底层退避重试逻辑。

#### 4) 心跳与重连逻辑伪代码 (Implementation Pseudocode)
```typescript
import { useEffect, useRef, useState, useCallback } from 'react';

export function useWebSocket(url: string): UseWebSocketReturn {
  const [status, setStatus] = useState<ConnectionStatus>('DISCONNECTED');
  const [logs, setLogs] = useState<LogPayload[]>([]);
  const [gexProfile, setGexProfile] = useState<GexProfilePayload | null>(null);
  // ... 其他指标状态声明
  
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectDelayRef = useRef<number>(1000);
  const pingTimerRef = useRef<number | null>(null);
  const pongTimerRef = useRef<number | null>(null);

  const connect = useCallback(() => {
    setStatus('RECONNECTING');
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => {
      setStatus('CONNECTED');
      reconnectDelayRef.current = 1000; // 重置退避延迟
      startHeartbeat();
    };

    ws.onmessage = (event) => {
      try {
        const packet: WSPacket = JSON.parse(event.data);
        handlePacket(packet);
      } catch (err) {
        console.error("Packet parse failed:", err);
      }
    };

    ws.onclose = () => {
      setStatus('DISCONNECTED');
      stopHeartbeat();
      // 指数退避执行重连
      const delay = reconnectDelayRef.current;
      reconnectDelayRef.current = Math.min(30000, delay * 1.5) + (Math.random() * 500);
      setTimeout(() => {
        connect();
      }, delay);
    };

    ws.onerror = () => {
      ws.close();
    };
  }, [url]);

  const startHeartbeat = () => {
    pingTimerRef.current = window.setInterval(() => {
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'PING' }));
        // 开启 Pong 判定超时器
        pongTimerRef.current = window.setTimeout(() => {
          console.warn("Heartbeat pong missing. Resetting connection...");
          wsRef.current?.close();
        }, 4000);
      }
    }, 5000);
  };

  const stopHeartbeat = () => {
    if (pingTimerRef.current) clearInterval(pingTimerRef.current);
    if (pongTimerRef.current) clearTimeout(pongTimerRef.current);
  };

  const handlePacket = (packet: WSPacket) => {
    switch (packet.type) {
      case 'HEARTBEAT_PONG':
        if (pongTimerRef.current) clearTimeout(pongTimerRef.current); // 收到回应，安全解除超时警报
        break;
      case 'GEX_PROFILE_BROADCAST':
        setGexProfile(packet.payload);
        break;
      case 'SYSTEM_LOG_EVENT':
        setLogs(prev => [...prev.slice(-300), packet.payload]); // 限制在 300 条
        break;
      // ... 其它 packet 处理
    }
  };

  const sendMessage = useCallback((action: string, data: any) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ action, data }));
    }
  }, []);

  useEffect(() => {
    connect();
    return () => {
      wsRef.current?.close();
      stopHeartbeat();
    };
  }, [connect]);

  return {
    status,
    gexProfile,
    logs,
    sendMessage,
    // ... 其余指标返回
  } as any;
}
```

---

### 3.2 `frontend/src/components/FutuStatus.tsx` (发光状态指示器)

#### 1) 单一职责 (SRP)
*   **必须做**：渲染当前富途长连接的视觉指示。对于在线、重连中和已断开三种状态显示截然不同的霓虹发光效果；并在 Hover 时展示一个悬浮卡片（Popover/Tooltip），列出连接的健康度信息（心跳延迟 RTT、最后一次收包时间、累计重连次数）。
*   **绝对不能做**：禁止直接控制 WebSocket 底层重连过程，禁止在该组件中修改全局配置。

#### 2) 状态视觉映射表 (Visual States Mapping)

| 状态类型 (`ConnectionStatus`) | 指示标签文本 | 色彩方案 (Tailwind Class) | 发光阴影效果 | 呼吸动效强度 |
| :--- | :--- | :--- | :--- | :--- |
| `CONNECTED` | `FUTU: 在线` | `bg-emerald-500/20 text-emerald-400 border-emerald-500/30` | `shadow-[0_0_12px_rgba(16,185,129,0.3)]` | 匀速发光脉冲 (`animate-pulse`) |
| `RECONNECTING` | `FUTU: 补连中`| `bg-amber-500/20 text-amber-400 border-amber-500/30` | `shadow-[0_0_12px_rgba(245,158,11,0.3)]` | 快速频率呼吸 |
| `DISCONNECTED` | `FUTU: 断开` | `bg-rose-500/20 text-rose-400 border-rose-500/30` | `shadow-[0_0_12px_rgba(239,68,68,0.3)]` | 无呼吸，静态常亮 |

#### 3) 组件视觉设计与实现
```tsx
import React from 'react';
import { ConnectionStatus } from '../hooks/useWebSocket';

interface FutuStatusProps {
  status: ConnectionStatus;
  lastHeartbeatTime: string | null;
  reconnectCount: number;
}

export const FutuStatus: React.FC<FutuStatusProps> = ({ status, lastHeartbeatTime, reconnectCount }) => {
  const getBadgeStyles = () => {
    switch (status) {
      case 'CONNECTED':
        return 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30 shadow-[0_0_15px_rgba(16,185,129,0.25)] animate-pulse';
      case 'RECONNECTING':
        return 'bg-amber-500/10 text-amber-400 border-amber-500/30 shadow-[0_0_15px_rgba(245,158,11,0.25)] animate-[pulse_1s_infinite]';
      case 'DISCONNECTED':
        return 'bg-rose-500/10 text-rose-400 border-rose-500/30 shadow-[0_0_15px_rgba(239,68,68,0.25)]';
    }
  };

  const getStatusText = () => {
    switch (status) {
      case 'CONNECTED': return '🟢 在线';
      case 'RECONNECTING': return '🟡 重连中';
      case 'DISCONNECTED': return '🔴 断开';
    }
  };

  return (
    <div className="relative group">
      <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full border text-xs font-mono font-bold transition-all duration-300 backdrop-blur-md cursor-help ${getBadgeStyles()}`}>
        <span className="relative flex h-2 w-2">
          {status === 'CONNECTED' && (
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
          )}
          <span className={`relative inline-flex rounded-full h-2 w-2 ${status === 'CONNECTED' ? 'bg-emerald-400' : status === 'RECONNECTING' ? 'bg-amber-400' : 'bg-rose-400'}`}></span>
        </span>
        {getStatusText()}
      </div>

      {/* Hover Hover Card */}
      <div className="absolute right-0 top-10 w-64 bg-slate-900/95 border border-white/10 p-3 rounded-lg backdrop-blur-xl shadow-2xl opacity-0 scale-95 origin-top-right group-hover:opacity-100 group-hover:scale-100 transition-all duration-200 pointer-events-none z-50">
        <h4 className="text-zinc-100 font-semibold text-xs mb-2 border-b border-white/5 pb-1">Futu OpenD 连接诊断</h4>
        <div className="space-y-1.5 text-[10px] font-mono">
          <div className="flex justify-between">
            <span className="text-zinc-400">长连物理状态:</span>
            <span className={status === 'CONNECTED' ? 'text-emerald-400' : 'text-rose-400'}>{status}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-zinc-400">最后收包时刻:</span>
            <span className="text-zinc-200">{lastHeartbeatTime ? lastHeartbeatTime.split('T')[1].substring(0, 12) : 'N/A'}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-zinc-400">故障重连次数:</span>
            <span className="text-amber-400">{reconnectCount}</span>
          </div>
        </div>
      </div>
    </div>
  );
};
```

---

### 3.3 `frontend/src/components/GexChart.tsx` (全链双曲线对比 GEX 图)

#### 1) 单一职责 (SRP)
*   **必须做**：
    *   绘制 GEX 随行权价（Strike $K$）分布图。
    *   **实现高精度双曲线对比**：
        *   **实线**：后端广播来的当前真实 QQQ 市场 GEX 累加剖面（只读）。
        *   **虚线**：基于前端内存拖动条计算的股价偏移（$S_{shift}$）和 IV 偏移（$IV_{shift}$）模拟衍生 GEX 剖面。
    *   **在 TypeScript 中独立构建轻量级 Black-Scholes Greeks 计算引擎**，完成内存模拟，不发送写库请求，不写入后端数据库，保障运行环境零风险。
*   **绝对不能做**：绝对禁止向后端提交模拟得出的 Greeks 数据，防止对真实分位数统计表产生物理污染。

#### 2) Client-side Greeks 模拟与黑盒计算方案 (TypeScript Model)
前端在拖动滑块时，采用以下算法计算每一个期权合约在偏置状态下的 Gamma（$\Gamma_{\text{sim}}$）。
创建独立工具文件 `frontend/src/utils/bsGreeks.ts`：

```typescript
// 1. 标准正态分布概率密度函数 n(x)
export function n_pdf(x: number): number {
  return Math.exp(-0.5 * x * x) / Math.sqrt(2 * Math.PI);
}

// 2. 累积正态分布近似函数 N(x) - 采用精度极高的五阶泰勒展开逼近法
export function N_cdf(x: number): number {
  if (x < 0) return 1.0 - N_cdf(-x);
  const p = 0.2316419;
  const b1 = 0.319381530;
  const b2 = -0.356563782;
  const b3 = 1.781477937;
  const b4 = -1.821255978;
  const b5 = 1.330274429;
  const t = 1.0 / (1.0 + p * x);
  return 1.0 - n_pdf(x) * (b1 * t + b2 * t*t + b3 * Math.pow(t, 3) + b4 * Math.pow(t, 4) + b5 * Math.pow(t, 5));
}

// 3. 计算 Black-Scholes Gamma (Γ)
export interface BSParams {
  S: number;      // 标的最新股价
  K: number;      // 行权价
  T: number;      // 距到期时间 (以年为单位，0DTE 设为小时/252/365, 例如 1小时 = 1 / (252 * 6.5) = 1/1638)
  r: number;      // 无风险利率 (默认设为 0.045, 即 4.5%)
  q: number;      // 股息率 (QQQ 默认设为 0.006, 即 0.6%)
  sigma: number;  // 隐含波动率 (以百分比表示, 例如 25% 传入 0.25)
}

export function calculateGamma(params: BSParams): number {
  const { S, K, T, r, q, sigma } = params;
  if (T <= 0 || sigma <= 0 || S <= 0 || K <= 0) return 0.0;
  
  const d1 = (Math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / (sigma * Math.sqrt(T));
  const gamma = (Math.exp(-q * T) * n_pdf(d1)) / (S * sigma * Math.sqrt(T));
  return isNaN(gamma) ? 0.0 : gamma;
}
```

> [!TIP]
> **0DTE 时间精度处理**：对于当天到期的 0DTE 期权，由于时间 $T$ 极速衰减，为了避免 $T \to 0$ 时分母为零，规定当 $T < 10^{-5}$（即临近收盘 3 分钟以内）时，强制将 $T$ 设为常量截断值 `1e-5`，以防 Gamma 计算溢出（NaN）。

#### 3) GEX 双曲线计算逻辑与映射流
*   **计算步骤**：
    1.  用户拖动滑块：
        *   股价偏置：$S_{shift} \in [-5\%, +5\%]$，模拟股价 $S_{\text{sim}} = S_{\text{live}} \times (1 + S_{shift})$。
        *   平值 IV 偏置：$IV_{shift} \in [-50\%, +50\%]$，模拟隐波 $IV_{\text{sim}, i} = IV_{\text{live}, i} \times (1 + IV_{shift})$。
    2.  对于后端推送回来的全链 `gexProfile` 中的每一个行权价 $K$ 节点：
        *   读取对应的原始持仓未平仓合约量 $OI_i$。
        *   代入 $S_{\text{sim}}$、 $IV_{\text{sim}, i}$、 $T$（默认为 0.0016，即 0DTE 常规日内半衰期）重算 $\Gamma_{\text{sim}, i}$。
        *   按照 Squeezemetrics 假设重新折算模拟 GEX：
            *   认购期权 (Call): $\text{GEX}_{\text{Call}, i} = OI_i \times \Gamma_{\text{sim}, i} \times S_{\text{sim}}^2 \times 0.5 \times 100$
            *   认沽期权 (Put): $\text{GEX}_{\text{Put}, i} = -OI_i \times \Gamma_{\text{sim}, i} \times S_{\text{sim}}^2 \times 0.5 \times 100$
            *   单 $K$ 点总 GEX 模拟值 = $\text{GEX}_{\text{Call}, i} + \text{GEX}_{\text{Put}, i}$
    3.  利用 Recharts 或 Canvas，将横轴设为 $K$，纵轴设为 $GEX$，在同一个坐标系内叠画双线进行比较。

#### 4) GexChart 交互组件代码结构
```tsx
import React, { useState, useMemo } from 'react';
import { ResponsiveContainer, ComposedChart, Line, XAxis, YAxis, Tooltip, CartesianGrid, ReferenceLine } from 'recharts';
import { GexProfilePayload, GexItem } from '../hooks/useWebSocket';
import { calculateGamma } from '../utils/bsGreeks';

interface GexChartProps {
  data: GexProfilePayload | null;
}

export const GexChart: React.FC<GexChartProps> = ({ data }) => {
  const [spotShift, setSpotShift] = useState<number>(0); // 范围: -0.05 ~ 0.05 (-5% ~ +5%)
  const [ivShift, setIvShift] = useState<number>(0);     // 范围: -0.50 ~ 0.50 (-50% ~ +50%)

  const processedChartData = useMemo(() => {
    if (!data) return [];

    const S_live = data.spotPrice;
    const S_sim = S_live * (1 + spotShift);

    return data.profile.map((item: GexItem) => {
      // 1. 实盘数据 (直接来自后端)
      const liveGexValue = item.totalGex / 1000000; // 归一化为百万美元 (M$)

      // 2. 模拟计算 (B-S Greeks 保持在内存中本地计算)
      const sigma_sim = (item.iv / 100) * (1 + ivShift); // 转换为百分比并应用偏移
      
      const computedGammaSim = calculateGamma({
        S: S_sim,
        K: item.strike,
        T: 1.0 / (252 * 6.5), // 假设剩余 1 个小时
        r: 0.045,
        q: 0.006,
        sigma: sigma_sim
      });

      // 累加模拟的 GEX 值 (Call 为正，Put 为负)
      // Call GEX = OI * Gamma * S^2 * 0.5 * 100
      // Put GEX = -OI * Gamma * S^2 * 0.5 * 100
      const isCall = item.callGex >= 0; 
      const directionFactor = isCall ? 0.5 : -0.5;
      const simGexValue = (item.oi * computedGammaSim * S_sim * S_sim * directionFactor * 100) / 1000000;

      return {
        strike: item.strike,
        liveGex: parseFloat(liveGexValue.toFixed(4)),
        simGex: parseFloat(simGexValue.toFixed(4)),
        strikeLabel: `$${item.strike}`
      };
    }).sort((a, b) => a.strike - b.strike);
  }, [data, spotShift, ivShift]);

  // 寻找到 Live Gex 翻转点 (即 Zero Gamma Flip Line)
  const findZeroFlipLine = (profile: any[]) => {
    if (profile.length < 2) return null;
    for (let i = 0; i < profile.length - 1; i++) {
      if (profile[i].liveGex * profile[i+1].liveGex < 0) {
        return (profile[i].strike + profile[i+1].strike) / 2;
      }
    }
    return null;
  };

  const zeroFlipStrike = useMemo(() => findZeroFlipLine(processedChartData), [processedChartData]);

  if (!data) {
    return (
      <div className="h-[400px] flex items-center justify-center bg-zinc-950/40 backdrop-blur-md rounded-xl border border-white/5 text-zinc-500 font-mono text-xs">
        等待获取实时 0DTE 全链 GEX 剖面广播...
      </div>
    );
  }

  return (
    <div className="bg-zinc-950/40 border border-white/10 p-5 rounded-xl backdrop-blur-md flex flex-col gap-4 relative">
      {/* 顶部调参中心 */}
      <div className="flex flex-wrap justify-between items-center gap-4 border-b border-white/5 pb-4">
        <div>
          <h3 className="text-zinc-100 font-semibold text-sm">QQQ 0DTE GEX 双曲线模拟面板</h3>
          <p className="text-[10px] text-zinc-400 font-mono mt-0.5">Live Spot: ${data.spotPrice.toFixed(2)} | Zero Gamma Flip: {zeroFlipStrike ? `$${zeroFlipStrike.toFixed(2)}` : '未触发'}</p>
        </div>
        <div className="flex gap-6">
          {/* 股价偏置滑块 */}
          <div className="flex flex-col gap-1 w-44 font-mono text-[11px]">
            <div className="flex justify-between">
              <span className="text-zinc-400">Spot Shift (股价)</span>
              <span className={spotShift >= 0 ? 'text-emerald-400' : 'text-rose-400'}>{(spotShift * 100).toFixed(1)}%</span>
            </div>
            <input 
              type="range" min="-0.05" max="0.05" step="0.001" value={spotShift}
              onChange={(e) => setSpotShift(parseFloat(e.target.value))}
              className="w-full accent-emerald-500 h-1 bg-zinc-800 rounded-lg cursor-pointer"
            />
          </div>
          {/* IV 偏置滑块 */}
          <div className="flex flex-col gap-1 w-44 font-mono text-[11px]">
            <div className="flex justify-between">
              <span className="text-zinc-400">IV Shift (隐波)</span>
              <span className={ivShift >= 0 ? 'text-emerald-400' : 'text-rose-400'}>{(ivShift * 100).toFixed(0)}%</span>
            </div>
            <input 
              type="range" min="-0.50" max="0.50" step="0.05" value={ivShift}
              onChange={(e) => setIvShift(parseFloat(e.target.value))}
              className="w-full accent-amber-500 h-1 bg-zinc-800 rounded-lg cursor-pointer"
            />
          </div>
        </div>
      </div>

      {/* 图表渲染区 */}
      <div className="h-[320px] w-full font-mono text-[10px]">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={processedChartData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#27272a" />
            <XAxis dataKey="strike" stroke="#71717a" tickLine={false} />
            <YAxis stroke="#71717a" tickLine={false} unit="M" />
            <Tooltip 
              contentStyle={{ backgroundColor: 'rgba(9, 9, 11, 0.95)', border: '1px solid rgba(255, 255, 255, 0.1)', borderRadius: '8px' }}
              labelStyle={{ color: '#fff', fontSize: '11px', fontWeight: 'bold' }}
              itemStyle={{ fontSize: '11px' }}
            />
            {/* 真实 GEX (实线) */}
            <Line type="monotone" dataKey="liveGex" name="实时 Live" stroke="#10b981" strokeWidth={2.5} dot={false} activeDot={{ r: 4 }} />
            {/* 模拟 GEX (虚线) */}
            <Line type="monotone" dataKey="simGex" name="模拟 Sim" stroke="#f59e0b" strokeWidth={2} strokeDasharray="5 5" dot={false} />
            {/* 零轴分界 */}
            <ReferenceLine y={0} stroke="#4b5563" strokeWidth={1} />
            {/* 股价定位线 */}
            <ReferenceLine x={data.spotPrice} stroke="#ef4444" label={{ value: 'SPOT', position: 'top', fill: '#ef4444', fontSize: 10 }} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};
```

---

### 3.4 `frontend/src/components/MicroMetrics.tsx` (市场微观结构指标仪)

#### 1) 单一职责 (SRP)
*   **必须做**：显示 OFI (订单流不平衡)、OBI (挂单盘口不平衡) 和 VPIN (成交量毒性概率) 的实时数值以及**滚动历史分位数百分比**（由后端 DuckDB 归一化输出）；并利用颜色安全级区间展现多空异常异动。
*   **绝对不能做**：禁止在前端累加原始的 Ticker 数据或自己进行百分位排序。所有原始统计交由后端，前端仅做纯数值解析和警报动画渲染。

#### 2) 多维度指标色阶区间映射规则 (Quantile Percentile Ranges)
系统不采用不切实际的绝对值，而是使用后端基于过去 30 天 DuckDB 数据库自动得出的历史分位数（0.00 ~ 1.00，即 $0\% \sim 100\%$）。前端根据分位数位置自动匹配以下发光配色：

```
分位数 (Percentile Q)
 ├── 0.90 ~ 1.00 ── [红色警报] 机构疯狂买入极值 (CVD/OFI暴涨) 或 交易极其不安全 (VPIN毒性爆表) => border-rose-500 text-rose-400
 ├── 0.70 ~ 0.90 ── [橙色预警] 多头情绪强盛或知情交易活跃 => border-amber-500 text-amber-400
 ├── 0.30 ~ 0.70 ── [绿色中性] 震荡区间，市场正常博弈 => border-emerald-500 text-emerald-400
 ├── 0.10 ~ 0.30 ── [橙色预警] 空头情绪探底 => border-amber-500 text-amber-400
 └── 0.00 ~ 0.10 ── [红色警报] 机构巨额砸单底线极值 => border-rose-500 text-rose-400
```

#### 3) 指标组件视觉排版
```tsx
import React from 'react';
import { MicroMetricsPayload } from '../hooks/useWebSocket';

interface MicroMetricsProps {
  metrics: MicroMetricsPayload | null;
}

export const MicroMetrics: React.FC<MicroMetricsProps> = ({ metrics }) => {
  const getStyleForPercentile = (q: number, isVpin = false) => {
    // VPIN 只有大值属于高风险 (毒性偏向单边)
    if (isVpin) {
      if (q >= 0.90) return { border: 'border-rose-500/40 shadow-[0_0_12px_rgba(239,68,68,0.2)]', text: 'text-rose-400', label: '极度毒性(知情疯狂吃单)' };
      if (q >= 0.70) return { border: 'border-amber-500/40 shadow-[0_0_12px_rgba(245,158,11,0.2)]', text: 'text-amber-400', label: '高度毒性(机构行为)' };
      return { border: 'border-emerald-500/30 shadow-[0_0_12px_rgba(16,185,129,0.1)]', text: 'text-emerald-400', label: '安全常态' };
    }

    // OFI/OBI 双向极值均为警报
    if (q >= 0.90) return { border: 'border-rose-500/40 shadow-[0_0_12px_rgba(239,68,68,0.2)]', text: 'text-rose-400', label: '向上突破极值' };
    if (q <= 0.10) return { border: 'border-rose-500/40 shadow-[0_0_12px_rgba(239,68,68,0.2)]', text: 'text-rose-400', label: '向下砸盘极值' };
    if (q >= 0.70) return { border: 'border-amber-500/40 shadow-[0_0_12px_rgba(245,158,11,0.2)]', text: 'text-amber-400', label: '买盘蓄势' };
    if (q <= 0.30) return { border: 'border-amber-500/40 shadow-[0_0_12px_rgba(245,158,11,0.2)]', text: 'text-amber-400', label: '卖压加重' };
    
    return { border: 'border-emerald-500/30 shadow-[0_0_12px_rgba(16,185,129,0.1)]', text: 'text-emerald-400', label: '均衡盘整' };
  };

  const renderCard = (title: string, value: number, percentile: number, isVpin = false) => {
    const config = getStyleForPercentile(percentile, isVpin);
    return (
      <div className={`flex-1 bg-zinc-950/40 border p-4 rounded-xl backdrop-blur-md flex flex-col justify-between transition-all duration-300 ${config.border}`}>
        <div className="flex justify-between items-start">
          <span className="text-zinc-400 text-xs font-bold font-mono">{title}</span>
          <span className={`text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-black/40 border border-white/5 ${config.text}`}>
            {config.label}
          </span>
        </div>
        
        <div className="my-3 flex items-baseline gap-2">
          <span className="text-2xl font-bold font-mono text-zinc-100">{value.toFixed(2)}</span>
          <span className="text-zinc-500 text-[10px] font-mono">abs</span>
        </div>

        {/* 30天滚动分位数指示条 */}
        <div className="flex flex-col gap-1 font-mono text-[10px]">
          <div className="flex justify-between text-zinc-400">
            <span>30天滚动历史百分位</span>
            <span className={`font-bold ${config.text}`}>{(percentile * 100).toFixed(1)}%</span>
          </div>
          <div className="h-1.5 w-full bg-zinc-800 rounded-full overflow-hidden relative">
            <div 
              className={`h-full rounded-full transition-all duration-500 ${percentile >= 0.9 || percentile <= 0.1 ? 'bg-rose-500' : percentile >= 0.7 || percentile <= 0.3 ? 'bg-amber-500' : 'bg-emerald-500'}`}
              style={{ width: `${percentile * 100}%` }}
            />
          </div>
        </div>
      </div>
    );
  };

  if (!metrics) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 h-[120px]">
        {[1, 2, 3].map(i => (
          <div key={i} className="bg-zinc-950/20 backdrop-blur-md rounded-xl border border-white/5 animate-pulse" />
        ))}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
      {renderCard('OFI (订单挂单流不平衡度)', metrics.ofi, metrics.ofiPercentile)}
      {renderCard('OBI (盘口委比不平衡度)', metrics.obi, metrics.obiPercentile)}
      {renderCard('VPIN (知情者成交量毒性)', metrics.vpin, metrics.vpinPercentile, true)}
    </div>
  );
};
```

---

### 3.5 `frontend/src/components/StepperPanel.tsx` (异步工作流状态步进器)

#### 1) 单一职责 (SRP)
*   **必须做**：显示在后台运行时间在 30~60 秒的异步密集任务（如“点击手动强启企业微信推送测试”、“进行盘后全天交易导师 GPT 点评复盘”等）的动态流程状态；实时高亮当前处于哪一步；在步进条下方提供内嵌的实时子日志流视窗，让用户一目了然底层运行实况。
*   **绝对不能做**：禁止在组件内自己启动定时器假跑步骤，禁止拦截 WebSocket 真实回调，确保步进器状态与后端实际发送的 `STEPPER_EVENT` 绝对物理同步。

#### 2) 步进器状态视觉转换机制 (Workflow Stepper)
后端返回 `currentStep` 与 `totalSteps`。前端使用发光的步进节点建立动态时间轴（Timeline）：
*   **已完成步骤 (Finished)**：`🟢` 节点背景，高亮绿边，表示已经通过。
*   **进行中步骤 (Active)**：`🟡` 节点背景，带呼吸闪烁效果与进度加载条。
*   **等待中步骤 (Pending)**：`⚪` 静默灰色无边。

#### 3) 子日志窗体设计 (Diagnostic Log Sub-window)
步进器面板底部，专设一个高度为 `120px` 的等宽打字机式迷你黑框终端（Terminal Pane），专职流式显示该任务当前在后端运行时吐出的 Playwright 和 LLM API 详细执行日志。

```tsx
import React, { useRef, useEffect } from 'react';
import { StepperPayload } from '../hooks/useWebSocket';

interface StepperPanelProps {
  stepper: StepperPayload | null;
  subLogs: string[]; // 由 App.tsx 统一收集该 Task 产生的子日志行
}

export const StepperPanel: React.FC<StepperPanelProps> = ({ stepper, subLogs }) => {
  const terminalEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    terminalEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [subLogs]);

  if (!stepper || stepper.status === 'PENDING') return null;

  return (
    <div className="bg-slate-950/80 border border-amber-500/20 shadow-[0_0_20px_rgba(245,158,11,0.1)] p-5 rounded-xl backdrop-blur-md flex flex-col gap-4 font-mono">
      <div className="flex justify-between items-center border-b border-white/5 pb-2">
        <div className="flex items-center gap-2">
          <span className="text-xs bg-amber-500/20 text-amber-400 border border-amber-500/30 px-2 py-0.5 rounded font-bold animate-pulse">
            TASK IN PROGRESS
          </span>
          <h4 className="text-zinc-100 font-semibold text-xs">{stepper.taskName}</h4>
        </div>
        <span className="text-[10px] text-zinc-400">Step {stepper.currentStep} of {stepper.totalSteps}</span>
      </div>

      {/* 步进Timeline */}
      <div className="flex items-center justify-between my-2 relative">
        {/* 背景槽 */}
        <div className="absolute top-1/2 left-0 right-0 h-0.5 bg-zinc-800 -translate-y-1/2 z-0" />
        {/* 发光进度条 */}
        <div 
          className="absolute top-1/2 left-0 h-0.5 bg-gradient-to-r from-emerald-500 to-amber-500 -translate-y-1/2 z-0 transition-all duration-500" 
          style={{ width: `${((stepper.currentStep - 1) / (stepper.totalSteps - 1)) * 100}%` }}
        />

        {Array.from({ length: stepper.totalSteps }).map((_, index) => {
          const stepNum = index + 1;
          const isFinished = stepNum < stepper.currentStep;
          const isActive = stepNum === stepper.currentStep;
          
          return (
            <div key={stepNum} className="flex flex-col items-center gap-1.5 z-10 relative">
              <div className={`w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-bold border transition-all duration-300 ${
                isFinished 
                  ? 'bg-emerald-500 border-emerald-400 text-zinc-950 shadow-[0_0_10px_rgba(16,185,129,0.5)]'
                  : isActive 
                    ? 'bg-amber-500 border-amber-400 text-zinc-950 shadow-[0_0_10px_rgba(245,158,11,0.5)] animate-bounce'
                    : 'bg-zinc-900 border-zinc-700 text-zinc-500'
              }`}>
                {stepNum}
              </div>
            </div>
          );
        })}
      </div>

      {/* 实时步骤指示说明 */}
      <p className="text-zinc-200 text-xs text-center font-bold bg-zinc-900/60 py-1 rounded border border-white/5">
        &gt;&gt;&gt; {stepper.stepMessage}
      </p>

      {/* 诊断级子日志流 */}
      <div className="flex flex-col gap-1.5">
        <span className="text-[10px] text-zinc-500">子日志流式诊断窗 (Playwright / LLM Trace)</span>
        <div className="h-28 overflow-y-auto bg-black/60 rounded border border-white/5 p-3 text-[10px] space-y-1 scrollbar-thin scrollbar-thumb-zinc-800 scrollbar-track-transparent">
          {subLogs.map((log, i) => (
            <div key={i} className="text-zinc-300 flex gap-2">
              <span className="text-zinc-500">[{i+1}]</span>
              <span className="whitespace-pre-wrap">{log}</span>
            </div>
          ))}
          {subLogs.length === 0 && (
            <span className="text-zinc-600 italic">正在等待底层引擎抓取报文输出...</span>
          )}
          <div ref={terminalEndRef} />
        </div>
      </div>
    </div>
  );
};
```

---

### 3.6 `frontend/src/components/ConsoleLog.tsx` (双通道滚动控制台)

#### 1) 单一职责 (SRP)
*   **必须做**：将后端发来的主控制台系统运行日志展示为一个分通道、可搜索、颜色分级的终端滚动视窗。支持按日志级别（DEBUG/INFO/WARN/ERROR）过滤。
*   **高阶点击交互 - 交互式调用探针 (Trace Probe)**：对于带有敏感或巨量通信内容的日志（如“企业微信完整 Markdown 报文”、“发送给 DeepSeek 的 System/User Prompt”等），在行末显示 `[🔍 调试探针]` 的可点击链接。点击后，弹出一个磨砂玻璃质感的 Modal 模态框，格式化渲染出完整的 JSON 原始报文或文本。
*   **绝对不能做**：禁止直接在终端里修改任何服务器端代码或直接发起重连命令。

#### 2) 双通道分栏过滤机制 (Dual-Channel Pane)
前端控制台通过 Tab 分栏：
*   **通道 1: 系统运行流**：呈现系统的常规逻辑流，过滤只看 `[SYSTEM]`、`[MATH]`、`[DUCKDB]` 模块日志。
*   **通道 2: 通讯/推送流**：重点展现富途长连数据交换、大模型 Prompt 和企业微信接口报文，过滤只看 `[FUTU]`、`[WECHAT]`、`[LLM]` 日志，方便用户定位大模型的账单额度和富途回调封包。

#### 3) 调用探针模态框 (Trace Probe Modal) 规格
Modal 必须拥有完备的代码高亮，且提供：
*   **一键复制** 按钮（利用 `navigator.clipboard.writeText`），方便把发送失败的 Prompt 直接粘贴到其它网页浏览器端手工重测。
*   **自动 JSON 格式化校准**：如果数据是字符串，检测其是否为 JSON，若是，则自动执行 `JSON.stringify(JSON.parse(data), null, 2)` 进行美化缩进。

#### 4) ConsoleLog 核心代码实现
```tsx
import React, { useState, useMemo } from 'react';
import { LogPayload } from '../hooks/useWebSocket';

interface ConsoleLogProps {
  logs: LogPayload[];
  onClear: () => void;
}

export const ConsoleLog: React.FC<ConsoleLogProps> = ({ logs, onClear }) => {
  const [activeTab, setActiveTab] = useState<'SYSTEM' | 'COMMUNICATION'>('SYSTEM');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [levelFilter, setLevelFilter] = useState<string>('ALL');
  const [modalContent, setModalContent] = useState<string | null>(null);

  const filteredLogs = useMemo(() => {
    return logs.filter(log => {
      // 1. Tab 分栏过滤
      const isComm = ['FUTU', 'WECHAT', 'LLM'].includes(log.module);
      if (activeTab === 'SYSTEM' && isComm) return false;
      if (activeTab === 'COMMUNICATION' && !isComm) return false;

      // 2. 搜索词匹配
      if (searchTerm && !log.message.toLowerCase().includes(searchTerm.toLowerCase())) return false;

      // 3. 级别过滤
      if (levelFilter !== 'ALL' && log.level !== levelFilter) return false;

      return true;
    });
  }, [logs, activeTab, searchTerm, levelFilter]);

  const handleTraceClick = (traceData: string) => {
    try {
      // 尝试对 JSON 执行自动格式化校准
      const parsed = JSON.parse(traceData);
      setModalContent(JSON.stringify(parsed, null, 2));
    } catch {
      setModalContent(traceData); // 普通文本直接展示
    }
  };

  const getLevelColor = (level: string) => {
    switch (level) {
      case 'ERROR': return 'text-rose-400 bg-rose-500/10 border-rose-500/20';
      case 'WARN': return 'text-amber-400 bg-amber-500/10 border-amber-500/20';
      case 'INFO': return 'text-emerald-400 bg-emerald-500/10 border-emerald-500/20';
      default: return 'text-zinc-500 bg-zinc-500/10 border-zinc-500/20';
    }
  };

  return (
    <div className="bg-zinc-950/40 border border-white/10 rounded-xl backdrop-blur-md flex flex-col h-[400px] font-mono text-xs overflow-hidden">
      {/* 终端头部控制条 */}
      <div className="bg-zinc-900/50 px-4 py-2 border-b border-white/5 flex flex-wrap justify-between items-center gap-3">
        <div className="flex gap-2">
          <button 
            onClick={() => setActiveTab('SYSTEM')}
            className={`px-3 py-1 rounded font-bold transition-all ${activeTab === 'SYSTEM' ? 'bg-zinc-800 text-zinc-100 border border-white/10' : 'text-zinc-400 hover:text-zinc-200'}`}
          >
            💻 系统主运行流
          </button>
          <button 
            onClick={() => setActiveTab('COMMUNICATION')}
            className={`px-3 py-1 rounded font-bold transition-all ${activeTab === 'COMMUNICATION' ? 'bg-zinc-800 text-zinc-100 border border-white/10' : 'text-zinc-400 hover:text-zinc-200'}`}
          >
            📡 通讯/推送诊断流
          </button>
        </div>

        <div className="flex items-center gap-3">
          {/* 日志过滤 */}
          <select 
            value={levelFilter} onChange={(e) => setLevelFilter(e.target.value)}
            className="bg-zinc-900 border border-white/10 px-2 py-1 rounded text-zinc-300 outline-none"
          >
            <option value="ALL">ALL LEVELS</option>
            <option value="INFO">INFO</option>
            <option value="WARN">WARN</option>
            <option value="ERROR">ERROR</option>
          </select>
          {/* 日志搜索 */}
          <input 
            type="text" placeholder="搜索日志内容..." value={searchTerm} onChange={(e) => setSearchTerm(e.target.value)}
            className="bg-zinc-900 border border-white/10 px-3 py-1 rounded text-zinc-300 placeholder-zinc-500 outline-none w-48"
          />
          <button onClick={onClear} className="text-zinc-400 hover:text-rose-400 border border-white/5 hover:border-rose-500/30 px-2 py-1 rounded transition-all">
            🗑️ 清空
          </button>
        </div>
      </div>

      {/* 滚动日志核心展示体 */}
      <div className="flex-1 overflow-y-auto p-4 space-y-1.5 scrollbar-thin scrollbar-thumb-zinc-800 scrollbar-track-transparent">
        {filteredLogs.map((log) => (
          <div key={log.id} className="flex items-start gap-2 hover:bg-white/5 py-0.5 px-1 rounded transition-colors group">
            <span className="text-zinc-500 select-none">[{log.timestamp.split('T')[1].substring(0, 12)}]</span>
            <span className={`px-1.5 py-0.2 rounded border text-[9px] font-bold ${getLevelColor(log.level)}`}>
              {log.level}
            </span>
            <span className="text-zinc-400 select-none">&lt;{log.module}&gt;</span>
            <span className="text-zinc-200 flex-1 break-all">{log.message}</span>
            {log.traceData && (
              <button 
                onClick={() => handleTraceClick(log.traceData!)}
                className="text-[10px] text-amber-400 hover:text-amber-300 font-bold bg-amber-500/10 hover:bg-amber-500/20 px-2 py-0.5 rounded border border-amber-500/20 cursor-pointer transition-all ml-2"
              >
                🔍 调试探针
              </button>
            )}
          </div>
        ))}
        {filteredLogs.length === 0 && (
          <div className="text-center text-zinc-600 italic mt-12">暂无符合过滤条件的日志输出</div>
        )}
      </div>

      {/* 调用探针 Modal */}
      {modalContent && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-md flex items-center justify-center z-[999] p-6 animate-fade-in">
          <div className="bg-zinc-950 border border-zinc-800 rounded-xl w-full max-w-4xl max-h-[85vh] flex flex-col shadow-[0_0_50px_rgba(0,0,0,0.8)] overflow-hidden">
            <div className="bg-zinc-900/80 px-5 py-3 border-b border-zinc-800 flex justify-between items-center">
              <h4 className="text-zinc-200 font-semibold text-xs flex items-center gap-2">
                <span>📡 交互式通信探针 - 原始通信报文及 LLM Prompt 分析</span>
              </h4>
              <div className="flex items-center gap-2">
                <button 
                  onClick={() => {
                    navigator.clipboard.writeText(modalContent);
                    alert("报文内容已成功复制到剪贴板！");
                  }}
                  className="bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-white px-3 py-1 rounded text-[11px] font-bold transition-colors"
                >
                  📋 一键复制
                </button>
                <button 
                  onClick={() => setModalContent(null)}
                  className="bg-rose-500/20 hover:bg-rose-500 text-rose-400 hover:text-white border border-rose-500/30 px-3 py-1 rounded text-[11px] font-bold transition-all"
                >
                  关闭
                </button>
              </div>
            </div>
            <div className="flex-1 overflow-auto p-5 bg-black/40">
              <pre className="text-[11px] text-emerald-400 leading-relaxed font-mono whitespace-pre-wrap select-all">
                {modalContent}
              </pre>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
```

---

### 3.7 `frontend/src/App.tsx` (全局视图布局与状态容器)

#### 1) 单一职责 (SRP)
*   **必须做**：担当整个 SPA 应用的唯一布局骨架（Layout Skeleton）；统一接收 `useWebSocket` hook 吐出的所有原始数据、日志与步进器状态；在内存中集中处理子日志流的增量聚合（当监测到新的 `STEP_UPDATE` 时，将 `subLogLine` 拼接至当前 Task 的子日志历史列表中）；并将过滤、归一化后的状态通过 React Props 精确无偏地推给对应的子组件。
*   **绝对不能做**：组件内部不应含有任何 WebSocket 重连和 B-S Greeks 的直接重算逻辑。

#### 2) 高阶磨砂玻璃网格排版布局 (Premium Grid)
页面采用上下三段式，左右对流的网格划分，既充分利用宽屏监控空间，又在视觉上形成连贯的数据流。

```
+----------------------------------------------------------------------------------+
| QQQ Option GEX System Header       [🟢 FUTU: 在线]   [LAN IP: 192.168.1.100:5173] |
+----------------------------------------------------------------------------------+
|  [交互参数与状态注入区 (GexChart)]     |  [微观不平衡指标仪 (MicroMetrics)]         |
|  * Spot Shift 滑块                  |  OFI 卡片            OBI 卡片          VPIN 卡片|
|  * IV Shift 滑块                    |                                            |
|  * 双折线全链 Gamma 敞口分布曲线图表  +--------------------------------------------+
|                                    |  [异步工作流状态步进器 (StepperPanel)]     |
|                                    |  [1/3] ➔ [2/3] ➔ [3/3]                    |
|                                    |  子日志行 1 | 子日志行 2 | 子日志行 3        |
+------------------------------------+---------------------------------------------+
|  [双通道系统终端滚动控制台 (ConsoleLog)]                                            |
|  Tab 1: 系统主运行流                 Tab 2: 通讯/推送诊断流       [🔍 调试探针按钮]  |
+----------------------------------------------------------------------------------+
```

#### 3) App 状态机拼装与数据通道分发代码
```tsx
import React, { useState, useEffect } from 'react';
import { useWebSocket } from './hooks/useWebSocket';
import { FutuStatus } from './components/FutuStatus';
import { GexChart } from './components/GexChart';
import { MicroMetrics } from './components/MicroMetrics';
import { StepperPanel } from './components/StepperPanel';
import { ConsoleLog } from './components/ConsoleLog';

export const App: React.FC = () => {
  // 连接本地后端 FastAPI 广播端点
  const wsData = useWebSocket('ws://localhost:8000/ws');
  const [subLogs, setSubLogs] = useState<string[]>([]);

  // 监听 Stepper 任务生命周期，动态累加并聚合诊断子日志行
  useEffect(() => {
    if (wsData.stepper) {
      if (wsData.stepper.status === 'PENDING') {
        setSubLogs([]); // 任务初始化，强清子日志
      } else if (wsData.stepper.subLogLine) {
        // 增量累加
        setSubLogs(prev => [...prev, wsData.stepper!.subLogLine!]);
      }
    }
  }, [wsData.stepper]);

  return (
    <div className="min-h-screen bg-slate-950 text-zinc-100 flex flex-col p-6 gap-6 selection:bg-emerald-500/20 overflow-x-hidden">
      
      {/* 顶部高端大气的 Header */}
      <header className="flex justify-between items-center border border-white/10 bg-zinc-950/60 p-4 rounded-xl backdrop-blur-lg">
        <div className="flex items-center gap-3">
          <div className="h-3 w-3 rounded-full bg-emerald-500 shadow-[0_0_10px_rgba(16,185,129,0.8)]" />
          <div>
            <h1 className="text-sm font-black tracking-wider uppercase font-mono text-zinc-100">
              QQQ Option GEX & Market Microstructure Trade System
            </h1>
            <p className="text-[10px] text-zinc-400 font-mono mt-0.5">Vibe Trading System - Precision & Control Console</p>
          </div>
        </div>
        
        {/* 指示灯区域与局域网 IP */}
        <div className="flex items-center gap-4">
          <span className="text-[10px] font-mono text-zinc-500">LAN Broadcast: http://localhost:5173</span>
          <FutuStatus 
            status={wsData.status} 
            lastHeartbeatTime={wsData.gexProfile ? wsData.timestamp : null} 
            reconnectCount={0} 
          />
        </div>
      </header>

      {/* 中间核心交互与监控栅格 */}
      <main className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        
        {/* 左侧：GEX 曲线图及其客户端调参面板 */}
        <section className="lg:col-span-7 flex flex-col gap-6">
          <GexChart data={wsData.gexProfile} />
        </section>

        {/* 右侧：微观结构与异步步进面板 */}
        <section className="lg:col-span-5 flex flex-col gap-6">
          <MicroMetrics metrics={wsData.microMetrics} />
          <StepperPanel stepper={wsData.stepper} subLogs={subLogs} />
          
          {/* 手动强启测试触发区 */}
          <div className="bg-zinc-950/40 border border-white/10 p-5 rounded-xl backdrop-blur-md flex flex-col gap-3 font-mono">
            <h4 className="text-zinc-300 font-bold text-xs">🛠️ 局域网物理手动强启动作区</h4>
            <div className="grid grid-cols-2 gap-3">
              <button 
                onClick={() => wsData.sendMessage('TRIGGER_WECHAT_TEST', {})}
                disabled={wsData.status !== 'CONNECTED'}
                className="bg-emerald-500/10 hover:bg-emerald-500/20 active:scale-95 disabled:opacity-40 text-emerald-400 border border-emerald-500/30 px-3 py-2.5 rounded-lg text-xs font-bold transition-all text-center"
              >
                🚀 强启企微通道自测
              </button>
              <button 
                onClick={() => wsData.sendMessage('TRIGGER_LLM_REVIEW', {})}
                disabled={wsData.status !== 'CONNECTED'}
                className="bg-amber-500/10 hover:bg-amber-500/20 active:scale-95 disabled:opacity-40 text-amber-400 border border-amber-500/30 px-3 py-2.5 rounded-lg text-xs font-bold transition-all text-center"
              >
                🤖 强启盘后 AI 点评复盘
              </button>
            </div>
          </div>
        </section>
      </main>

      {/* 底部：等宽双通道日志终端 */}
      <footer className="w-full mt-auto">
        <ConsoleLog logs={wsData.logs} onClear={wsData.clearLogs} />
      </footer>
    </div>
  );
};
```

---

## 四、 零生产风险客户端内存模拟机制

本系统将“股价模拟”、“隐含波动率 (IV) 偏移模拟”和“虚拟持仓注入”一律限制在 React 内存中，不发送任何写库动作。开发及验证流程中必须死守以下边界：

```mermaid
graph TD
    Slide[用户拖动 UI 滑动条] --> Render[React 监听到 state 改变]
    Render --> CalGreeks[调用前端 bsGreeks.ts 模块]
    CalGreeks --> UpdateChart[重绘 GexChart 虚线]
    UpdateChart --> RiskFree[100% 局限在前端内存: 不发 WS 写入 / 不触发后端 DuckDB / 微信通道零风险]
```

### 4.1 数据的隔离边界 (Isolation Barrier)
1.  **实线数据 (Live Path)**：`useWebSocket` 返回的 `gexProfile` 是从富途 API 获悉的真实做市商持仓分布，该数据在 React 中是只读（Read-Only）的，一律使用 `Solid Line` 进行渲染，绝对不允许受到滑动条值的影响。
2.  **虚线数据 (Simulated Path)**：当用户操作股价或 IV 偏移条时，前端实时基于 Greeks TS 算子自发对每个行权价进行“影子 Gamma 折算”，利用 `Dashed Line` 渲染。
3.  **阻断逻辑 (Barrier Logic)**：滑动滑块时，组件不得向 `sendMessage` 发送任何控制同步指令，将状态更新限缩于 React 组件层级的生命周期中，绝对隔绝生产事故。

---

## 五、 手动与自动化验收检查清单 (Checklist)

开发完成后，必须逐项进行以下验收测试，由开发人员手动或配合自动化脚本完成，证明功能可用性后方可宣布该模块验收完成：

### 5.1 自动化单元测试验收 (bsGreeks.ts)
*   [ ] 编写单元测试用例，将 `utils/bsGreeks.ts` 的计算数值与 Python 常规 scipy / py_black_scholes 算值对齐。
*   [ ] **偏离值验收**：输入 QQQ 行情典型状态（$S=450, K=450, T=0.0016, r=0.045, \sigma=25\%$），验证其输出的 Gamma 与 scipy 标准输出误差必须小于 $10^{-6}$。
*   [ ] **极值截断验收**：当传入 $T = 0$ 时，验证函数是否能优雅降级并输出 `0.0` 或安全的常数，不得返回 `NaN`、`Infinity` 或导致页面白屏崩溃。

### 5.2 状态同步与重连状态机手动验收
*   [ ] **网络断开红灯响应**：
    *   **测试方法**：手动断开局域网 Wi-Fi，或在本地后端命令行终端强制 `Ctrl+C` 杀死 FastAPI 进程。
    *   **期望效果**：FutuStatus 状态指示灯应在 4s 内从 `🟢在线` 秒级降级并闪烁 `🔴断开`，滚动日志终端中同步追加一行红色级别 `[Timestamp] [ERROR] [SYSTEM] WebSocket disconnected. Retrying...` 错误日志。
*   [ ] **自动退避补连验证**：
    *   **测试方法**：保持后端处于断开状态。
    *   **期望效果**：检查浏览器调试器 (F12) Network 选项卡，验证前端 WebSocket 重试间隔是否按照 `1s -> 1.5s -> 2.25s -> 3.3s` 的指数曲线不断增大，并没有高频爆破本机 CPU。
*   [ ] **重连绿灯恢复**：
    *   **测试方法**：重新启动后端 FastAPI 服务。
    *   **期望效果**：前端在下一个退避重试周期内秒级连入，FutuStatus 指示灯瞬间恢复为 `🟢在线`，未平仓合约量 GexChart 重新稳定接收广播数据。

### 5.3 模拟调参零风险手动验收
*   [ ] **双线联动测试**：
    *   **测试方法**：打开控制台，在 GEX 图表顶部拖动 "Spot Shift" 股价滑动条。
    *   **期望效果**：图表上原本重合的绿色实线与黄色虚线瞬间分道扬镳。黄色虚线（模拟线）随滑动方向产生流畅平滑的平移，绿色实线保持在原地巍然不动。
*   [ ] **数据纯净度自检**：
    *   **测试方法**：拖动滑块至少 30 次，然后重启网页。
    *   **期望效果**：打开 ConsoleLog 过滤 `[DUCKDB]` 模块，检查 DuckDB 数据库文件。验证数据库中没有产生任何因为前端滑块改动而触发的历史数据记录写入，彻底证实本地安全隔离机制的有效性。

### 5.5 异步步进器与子日志窗手动验收
*   [ ] **强启测试流联动**：
    *   **测试方法**：点击右下角“强启盘后 AI 点评复盘”按钮。
    *   **期望效果**：页面中瞬间显式弹出 StepperPanel，状态高亮为第一步。
*   [ ] **流式文本滚屏自检**：
    *   **测试方法**：观察 Stepper 下方的子日志诊断窗。
    *   **期望效果**：子日志窗口应该像打字机一样，随着后台任务进度的执行（例如 Playwright 浏览器开启），一行一行地流式向下追滚并吐出原始提示。当新日志填满一屏幕时，日志窗自动平滑向底端追滚（Auto scroll to bottom），无须操盘手手动向下拨动。

### 5.6 交互式通讯探针验收
*   [ ] **探针点击弹出**：
    *   **测试方法**：在 ConsoleLog 通道 2 过滤 `[LLM]`，找到含有 AI Prompt 发包的一行，点击行末的 `[🔍 调试探针]`。
    *   **期望效果**：页面瞬间弹出高亮磨砂 Modal 框，完整、格式化地吐出发送给 DeepSeek/Gemini 的完整 System Prompt 和 User Payload。
*   [ ] **剪贴板物理复制验证**：
    *   **测试方法**：在模态框顶部点击“一键复制”按钮，在本地电脑建一个空白的 `.txt`，执行 `Ctrl+V`。
    *   **期望效果**：文本内容完美呈现，没有任何跨行腰斩或字符缺失。
