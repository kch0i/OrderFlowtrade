import { useEffect, useRef, useState, useCallback } from 'react';
import { SignalPayload } from '../components/DecisionPanel';
import { StrategyPayload } from '../components/StrategyPanel';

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
  | 'SYSTEM_LOG_EVENT'
  | 'SIGNAL_UPDATE'
  | 'STRATEGY_UPDATE'
  | 'SERVICE_STATUS_UPDATE';

export interface WSPacket<T = any> {
  type: PacketType;
  timestamp: string; // ISO 8601 格式
  payload: T;
}

// TICKER_BROADCAST 包 (批量推送)
export interface TickerBroadcastPayload {
  code: string;
  ticks: TickerTick[];
  cvd: number;
}

// 单笔逐笔成交
export interface TickerTick {
  code?: string;
  sequence: number;
  time: string;
  price: number;
  volume: number;
  ticker_direction?: string;
  direction?: string;
}

// 逐笔明细 payload (兼容旧类型)
export interface TickerPayload {
  code: string;
  sequence: number;
  time: string;
  price: number;
  volume: number;
  direction: 'BUY' | 'SELL' | 'NEUTRAL';
}

// 摆盘 payload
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
  ticker?: string;
  timestamp: string;
  spotPrice?: number;  // 标的最新价（来自实时报价回调，收盘后为最后一笔价）
  ofi: number;
  ofiPercentile: number; // 0.00 ~ 1.00
  obi: number;
  obiPercentile: number;
  vpin: number;
  vpinPercentile: number;
  ivShift: number;
  cvd?: number; // 累计成交量偏差 (Cumulative Volume Delta)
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

// 服务开关状态
export interface ServiceStatusMap {
  [serviceId: string]: 'stopped' | 'starting' | 'running' | 'stopping' | 'error';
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
  activeTicker: string;
  setActiveTicker: (code: string) => void;
  ticker: TickerBroadcastPayload | null;
  orderBook: OrderBookPayload | null;
  gexProfile: GexProfilePayload | null;
  microMetrics: MicroMetricsPayload | null;
  positions: any[];
  stepper: StepperPayload | null;
  signals: SignalPayload | null;
  strategy: StrategyPayload | null;
  serviceStatus: ServiceStatusMap | null;
  logs: LogPayload[];
  sendMessage: (action: string, data: any) => void;
  clearLogs: () => void;
}

export function useWebSocket(url: string): UseWebSocketReturn {
  const [status, setStatus] = useState<ConnectionStatus>('DISCONNECTED');
  const [activeTicker, setActiveTicker] = useState<string>('US.QQQ');
  // Per-ticker data stores
  const [tickerByCode, setTickerByCode] = useState<Record<string, TickerBroadcastPayload>>({});
  const [orderBookByCode, setOrderBookByCode] = useState<Record<string, OrderBookPayload>>({});
  const [gexByCode, setGexByCode] = useState<Record<string, GexProfilePayload>>({});
  const [microByCode, setMicroByCode] = useState<Record<string, MicroMetricsPayload>>({});
  // Derived: active ticker's data
  const ticker = tickerByCode[activeTicker] ?? null;
  const orderBook = orderBookByCode[activeTicker] ?? null;
  const gexProfile = gexByCode[activeTicker] ?? null;
  const microMetrics = microByCode[activeTicker] ?? null;
  // Shared state (not per-ticker)
  const [positions, setPositions] = useState<any[]>([]);
  const [stepper, setStepper] = useState<StepperPayload | null>(null);
  const [signals, setSignals] = useState<SignalPayload | null>(null);
  const [strategy, setStrategy] = useState<StrategyPayload | null>(null);
  const [serviceStatus, setServiceStatus] = useState<ServiceStatusMap | null>(null);
  const [logs, setLogs] = useState<LogPayload[]>([]);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectDelayRef = useRef<number>(1000);
  const pingTimerRef = useRef<number | null>(null);
  const pongTimerRef = useRef<number | null>(null);
  const isComponentMounted = useRef<boolean>(true);

  // Stop heartbeat timer
  const stopHeartbeat = useCallback(() => {
    if (pingTimerRef.current) {
      clearInterval(pingTimerRef.current);
      pingTimerRef.current = null;
    }
    if (pongTimerRef.current) {
      clearTimeout(pongTimerRef.current);
      pongTimerRef.current = null;
    }
  }, []);

  // Heartbeat keep-alive machine
  const startHeartbeat = useCallback(() => {
    stopHeartbeat();
    pingTimerRef.current = window.setInterval(() => {
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'PING' }));
        // Start Pong judgment timeout timer
        pongTimerRef.current = window.setTimeout(() => {
          console.warn("Heartbeat pong missing. Resetting connection...");
          if (isComponentMounted.current) {
            setStatus('RECONNECTING');
          }
          wsRef.current?.close();
        }, 4000);
      }
    }, 5000);
  }, [stopHeartbeat]);

  const handlePacket = useCallback((packet: WSPacket) => {
    switch (packet.type) {
      case 'HEARTBEAT_PONG':
        if (pongTimerRef.current) {
          clearTimeout(pongTimerRef.current);
          pongTimerRef.current = null; // Received response, safely clear timeout
        }
        break;
      case 'TICKER_BROADCAST': {
        const tCode = packet.payload.code || 'US.QQQ';
        setTickerByCode(prev => ({ ...prev, [tCode]: packet.payload }));
        break;
      }
      case 'ORDERBOOK_BROADCAST': {
        const obCode = packet.payload.code || 'US.QQQ';
        setOrderBookByCode(prev => ({ ...prev, [obCode]: packet.payload }));
        break;
      }
      case 'GEX_PROFILE_BROADCAST': {
        const gexTicker = packet.payload.ticker || 'US.QQQ';
        setGexByCode(prev => ({ ...prev, [gexTicker]: packet.payload }));
        break;
      }
      case 'MICRO_METRICS_BROADCAST': {
        const mmTicker = packet.payload.ticker || 'US.QQQ';
        setMicroByCode(prev => ({ ...prev, [mmTicker]: packet.payload }));
        break;
      }
      case 'POSITION_INVENTORY_BROADCAST':
        setPositions(packet.payload);
        break;
      case 'STEPPER_EVENT':
        setStepper(packet.payload);
        break;
      case 'SIGNAL_UPDATE':
        setSignals(packet.payload);
        break;
      case 'STRATEGY_UPDATE':
        setStrategy(packet.payload);
        break;
      case 'SERVICE_STATUS_UPDATE':
        setServiceStatus(packet.payload);
        break;
      case 'SYSTEM_LOG_EVENT':
        setLogs(prev => {
          const updated = [...prev, packet.payload];
          return updated.slice(-300); // cap at 300 logs
        });
        break;
      default:
        console.warn("Unknown packet type:", packet.type);
    }
  }, []);

  const connect = useCallback(() => {
    if (!isComponentMounted.current) return;
    setStatus('RECONNECTING');
    
    // Add local logger entry for reconnection attempts
    const reconnectLog: LogPayload = {
      id: `local-reconnect-${Date.now()}-${Math.random()}`,
      timestamp: new Date().toISOString(),
      level: 'WARN',
      module: 'SYSTEM',
      message: `Connecting to Server WebSocket at ${url}...`
    };
    setLogs(prev => [...prev, reconnectLog].slice(-300));

    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => {
      if (!isComponentMounted.current) return;
      setStatus('CONNECTED');
      reconnectDelayRef.current = 1000; // Reset delay on success
      
      const successLog: LogPayload = {
        id: `local-success-${Date.now()}`,
        timestamp: new Date().toISOString(),
        level: 'INFO',
        module: 'SYSTEM',
        message: `Successfully established WebSocket tunnel connection.`
      };
      setLogs(prev => [...prev, successLog].slice(-300));
      startHeartbeat();
    };

    ws.onmessage = (event) => {
      if (!isComponentMounted.current) return;
      try {
        const packet: WSPacket = JSON.parse(event.data);
        handlePacket(packet);
      } catch (err) {
        console.error("Packet parse failed:", err);
      }
    };

    ws.onclose = () => {
      if (!isComponentMounted.current) return;
      setStatus('DISCONNECTED');
      stopHeartbeat();
      
      const closedLog: LogPayload = {
        id: `local-closed-${Date.now()}`,
        timestamp: new Date().toISOString(),
        level: 'ERROR',
        module: 'SYSTEM',
        message: `WebSocket disconnected. Retrying in ${(reconnectDelayRef.current / 1000).toFixed(1)}s...`
      };
      setLogs(prev => [...prev, closedLog].slice(-300));

      // Exponential backoff with jitter
      const delay = reconnectDelayRef.current;
      reconnectDelayRef.current = Math.min(30000, delay * 1.5) + (Math.random() * 500);
      
      setTimeout(() => {
        if (isComponentMounted.current) {
          connect();
        }
      }, delay);
    };

    ws.onerror = () => {
      ws.close();
    };
  }, [url, handlePacket, startHeartbeat, stopHeartbeat]);

  const sendMessage = useCallback((action: string, data: any) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ action, payload: data }));
    } else {
      console.warn("Cannot send message, WebSocket is not open.");
    }
  }, []);

  const clearLogs = useCallback(() => {
    setLogs([]);
  }, []);

  useEffect(() => {
    isComponentMounted.current = true;
    connect();
    
    return () => {
      isComponentMounted.current = false;
      stopHeartbeat();
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [connect, stopHeartbeat]);

  return {
    status,
    activeTicker,
    setActiveTicker,
    ticker,
    orderBook,
    gexProfile,
    microMetrics,
    positions,
    stepper,
    signals,
    strategy,
    serviceStatus,
    logs,
    sendMessage,
    clearLogs
  };
}
