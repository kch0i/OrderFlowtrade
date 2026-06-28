import React, { useState, useEffect, useRef } from 'react';
import { useWS } from '../contexts/WebSocketContext';
import { GexChart } from '../components/GexChart';
import { StepperPanel } from '../components/StepperPanel';
import { CVDChart } from '../components/CVDChart';
import { TickerColumn } from '../components/TickerColumn';
import { OrderBookLadder } from '../components/OrderBookLadder';
import { ServiceControl } from '../components/ServiceControl';
import { ConsoleLog } from '../components/ConsoleLog';
import {
  Settings, Sliders, Play, Bot, Plus, Trash2, X, CalendarDays,
  ChevronDown, ChevronUp, Zap
} from 'lucide-react';

// 美东当天日期
const getTodayET = (): string =>
  new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' });

// 判断当前美东时间是否为周末
const isWeekend = (): boolean => {
  const etString = new Date().toLocaleString('en-US', { timeZone: 'America/New_York' });
  const day = new Date(etString).getDay();
  return day === 0 || day === 6;
};

// 根据日期字符串 (YYYY-MM-DD) 安全判断该日期是否为周末
const isWeekendStr = (dateStr: string): boolean => {
  if (!dateStr) return false;
  const [year, month, day] = dateStr.split('-').map(Number);
  const d = new Date(year, month - 1, day);
  const dayOfWeek = d.getDay();
  return dayOfWeek === 0 || dayOfWeek === 6;
};

// ── 信号摘要迷你卡 ──
const MiniSignal: React.FC<{ label: string; value: string; color: string }> = ({ label, value, color }) => (
  <div className={`flex items-center justify-between px-2.5 py-1.5 rounded-md border ${color} bg-zinc-900/60`}>
    <span className="text-[11px] text-zinc-400 font-mono">{label}</span>
    <span className="text-[11px] font-bold font-mono">{value}</span>
  </div>
);

const DashboardPage: React.FC = () => {
  const ws = useWS();
  const { activeTicker, setActiveTicker } = ws;

  const [subLogs, setSubLogs] = useState<string[]>([]);
  const [bottomOpen, setBottomOpen] = useState(true);

  // Drawer
  const [isDrawerOpen, setIsDrawerOpen] = useState(false);
  const [ivInterval, setIvInterval] = useState(900);
  const [vpinBucketSize, setVpinBucketSize] = useState(50000);
  // 标的列表 — 从 localStorage 恢复，默认 QQQ
  const [tickers, setTickers] = useState<string[]>(() => {
    try {
      const saved = localStorage.getItem('oft_tickers');
      if (saved) {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed) && parsed.length > 0) return parsed;
      }
    } catch {}
    return ['US.QQQ'];
  });
  const [newTicker, setNewTicker] = useState('');
  const [reviewDate, setReviewDate] = useState(getTodayET());

  const prevIvInterval = useRef(ivInterval);
  const prevVpinBucketSize = useRef(vpinBucketSize);

  useEffect(() => {
    if (prevIvInterval.current !== ivInterval) {
      ws.sendMessage('UPDATE_CONFIG', { IV_SAMPLING_INTERVAL_SEC: ivInterval });
      prevIvInterval.current = ivInterval;
    }
  }, [ivInterval, ws]);

  useEffect(() => {
    if (prevVpinBucketSize.current !== vpinBucketSize) {
      ws.sendMessage('UPDATE_CONFIG', { VPIN_BUCKET_VOLUME: vpinBucketSize });
      ws.sendMessage('RESET_VPIN', {});
      prevVpinBucketSize.current = vpinBucketSize;
    }
  }, [vpinBucketSize, ws]);

  const handleAddTicker = (e: React.FormEvent) => {
    e.preventDefault();
    const clean = newTicker.trim().toUpperCase();
    if (clean && !tickers.includes(clean)) {
      setTickers([...tickers, clean]);
      ws.sendMessage('UPDATE_TICKERS', { action: 'add', code: clean });
      setNewTicker('');
    }
  };

  // 标的列表变更时持久化到 localStorage
  useEffect(() => {
    localStorage.setItem('oft_tickers', JSON.stringify(tickers));
  }, [tickers]);

  // WebSocket 连接后恢复标的订阅
  const prevConnStatusRef = useRef(ws.status);
  useEffect(() => {
    if (ws.status === 'CONNECTED' && prevConnStatusRef.current !== 'CONNECTED') {
      tickers.forEach(t => {
        if (t !== 'US.QQQ') {
          ws.sendMessage('UPDATE_TICKERS', { action: 'add', code: t });
        }
      });
    }
    prevConnStatusRef.current = ws.status;
  }, [ws.status, tickers]);

  const handleDeleteTicker = (tickerToDelete: string) => {
    if (tickerToDelete === 'US.QQQ') {
      alert("US.QQQ is the system-wide core benchmark and cannot be deleted.");
      return;
    }
    setTickers(tickers.filter(t => t !== tickerToDelete));
    ws.sendMessage('UPDATE_TICKERS', { action: 'remove', code: tickerToDelete });
  };

  useEffect(() => {
    if (ws.stepper) {
      if (ws.stepper.status === 'PENDING') {
        setSubLogs([]);
      } else if (ws.stepper.subLogLine) {
        setSubLogs(prev => {
          if (prev.length > 0 && prev[prev.length - 1] === ws.stepper!.subLogLine) return prev;
          return [...prev, ws.stepper!.subLogLine!];
        });
      }
    }
  }, [ws.stepper]);

  // ── 信号摘要数据 ──
  const strat = ws.strategy;
  const matrix = strat?.matrix;
  const gex = matrix?.gex;

  // ── 服务开关控制 ──
  const handleStartService = (serviceId: string) => {
    ws.sendMessage('START_SERVICE', { service_id: serviceId });
  };
  const handleStopService = (serviceId: string) => {
    ws.sendMessage('STOP_SERVICE', { service_id: serviceId });
  };

  // 初次连接后自动同步服务状态
  const prevStatusRef = useRef(ws.status);
  useEffect(() => {
    if (ws.status === 'CONNECTED' && prevStatusRef.current !== 'CONNECTED') {
      ws.sendMessage('GET_SERVICE_STATUS', {});
    }
    prevStatusRef.current = ws.status;
  }, [ws.status]);

  return (
    <div className="h-full bg-slate-950 text-zinc-100 flex flex-col overflow-hidden">
      {/* ═══ Header ═══ */}
      <header className="shrink-0 flex items-center justify-between h-10 px-4 border-b border-white/5 bg-zinc-950/80 backdrop-blur-md">
        <div className="flex items-center gap-2">
          {isWeekend() && (
            <span className="px-2 py-0.5 rounded-full bg-amber-500/10 border border-amber-500/20 text-[9px] font-bold text-amber-400 flex items-center gap-1 shadow-[0_0_10px_rgba(245,158,11,0.1)] select-none">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-400 animate-pulse" />
              🌙 美东闭市 (Market Closed)
            </span>
          )}
        </div>

        <div className="flex items-center gap-3">
          {/* Ticker tabs */}
          <div className="flex items-center gap-0.5">
            {tickers.map((t) => (
              <button
                key={t}
                onClick={() => setActiveTicker(t)}
                className={`px-2 py-0.5 rounded text-[10px] font-bold font-mono transition-colors ${
                  activeTicker === t
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                    : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
                }`}
              >
                {t.replace('US.', '')}
              </button>
            ))}
            <button
              onClick={() => setIsDrawerOpen(true)}
              className="px-1.5 py-0.5 rounded text-[10px] font-bold text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent"
              title="管理标的"
            >
              +
            </button>
          </div>

          {/* Spot ticker */}
          <span className="text-[12px] font-mono text-zinc-300">
            SPOT <span className="text-emerald-400 font-bold">${(ws.microMetrics?.spotPrice ?? ws.gexProfile?.spotPrice ?? 0).toFixed(2)}</span>
          </span>
          {gex && (
            <span className={`text-[11px] font-mono px-1.5 py-0.5 rounded ${
              gex.regime === 'positive' ? 'text-emerald-400 bg-emerald-500/10' : 'text-rose-400 bg-rose-500/10'
            }`}>
              {gex.regime === 'positive' ? '正γ' : '负γ'} Flip ${gex.flip_level.toFixed(0)}
            </span>
          )}
          <button onClick={() => setIsDrawerOpen(true)}
            aria-label="打开系统参数调优面板"
            title="系统参数微调"
            className="p-1.5 hover:bg-white/5 rounded text-zinc-400 hover:text-white transition-colors">
            <Sliders className="h-3.5 w-3.5" />
          </button>
        </div>
      </header>

      {/* ═══ Body: 3-column ═══ */}
      <div className="flex-1 flex overflow-hidden">

        {/* ── Left Sidebar (w-64) ── */}
        <aside className="w-64 shrink-0 border-r border-white/5 bg-zinc-950/60 flex flex-col overflow-y-auto p-3 gap-3">

          {/* Strategy signals */}
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center gap-1.5 text-[11px] text-zinc-500 font-mono mb-0.5">
              <Zap className="h-3 w-3 text-amber-400" /> 策略信号
            </div>
            {strat?.recommendations && strat.recommendations.length > 0 ? (
              strat.recommendations.slice(0, 3).map((r, i) => {
                const dc = r.direction === 'long' ? 'border-emerald-500/20 text-emerald-400'
                  : r.direction === 'short' ? 'border-rose-500/20 text-rose-400'
                  : 'border-amber-500/20 text-amber-400';
                return (
                  <div key={i} className={`border rounded p-2 bg-zinc-900/60 ${dc}`}>
                    <div className="flex items-center justify-between mb-0.5">
                      <span className="text-[11px] font-bold">{r.rule_name}</span>
                      <span className="text-[9px] font-mono opacity-70">{`${(r.confidence * 100).toFixed(0)}%`}</span>
                    </div>
                    <div className="text-[10px] opacity-70">{r.instrument} {r.expiry}</div>
                  </div>
                );
              })
            ) : (
              <div className="text-[10px] text-zinc-500 text-center py-4 border border-dashed border-zinc-800 rounded-lg">
                等待信号...
              </div>
            )}
          </div>

          <hr className="border-white/5" />

          {/* Micro metrics */}
          <div className="flex flex-col gap-1.5">
            <div className="text-[11px] text-zinc-500 font-mono">微结构</div>
            {ws.microMetrics ? (
              <>
                <MiniSignal label="OFI" value={ws.microMetrics.ofi > 1000 ? `+${(ws.microMetrics.ofi/1000).toFixed(0)}K` : ws.microMetrics.ofi.toFixed(0)} color={ws.microMetrics.ofi > 0 ? 'border-emerald-500/20' : 'border-rose-500/20'} />
                <MiniSignal label="OBI" value={ws.microMetrics.obi.toFixed(2)} color={ws.microMetrics.obi > 0 ? 'border-emerald-500/20' : 'border-rose-500/20'} />
                <MiniSignal label="VPIN" value={ws.microMetrics.vpin.toFixed(3)} color={ws.microMetrics.vpin > 0.65 ? 'border-rose-500/20' : 'border-zinc-700/50'} />
                <MiniSignal label="CVD" value={ws.microMetrics.cvd ? `${((ws.microMetrics.cvd)/1000).toFixed(0)}K` : '--'} color={ws.microMetrics.cvd && ws.microMetrics.cvd > 0 ? 'border-emerald-500/20' : 'border-rose-500/20'} />
              </>
            ) : (
              <div className="text-[10px] text-zinc-600 py-2">等待中...</div>
            )}
          </div>

          <hr className="border-white/5" />

          {/* GEX levels */}
          {gex && (
            <div className="flex flex-col gap-1.5">
              <div className="text-[11px] text-zinc-500 font-mono">GEX 关键位</div>
              <MiniSignal label="支撑" value={`$${gex.strongest_support.toFixed(0)}`} color="border-emerald-500/20" />
              <MiniSignal label="阻力" value={`$${gex.strongest_resistance.toFixed(0)}`} color="border-rose-500/20" />
              <MiniSignal label="Net GEX" value={`${gex.net_gex_m > 0 ? '+' : ''}${gex.net_gex_m.toFixed(0)}M`} color="border-zinc-700/50" />
            </div>
          )}

          <hr className="border-white/5" />

          {/* Service control toggles */}
          <ServiceControl
            status={ws.serviceStatus}
            onStart={handleStartService}
            onStop={handleStopService}
          />

          <hr className="border-white/5" />

          {/* Quick actions */}
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center gap-1 text-[10px] text-zinc-500">
              <CalendarDays className="h-3 w-3" />
              <span>复盘日</span>
            </div>
            <input type="date" value={reviewDate} onChange={(e) => setReviewDate(e.target.value)}
              className="w-full bg-zinc-900 border border-white/10 px-2 py-1 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-amber-500/30" />
            {isWeekendStr(reviewDate) && (
              <span className="text-[9px] text-amber-400 font-bold leading-normal border border-amber-500/10 bg-amber-500/5 px-2 py-1 rounded select-none">
                ⚠️ 选定日期为周末非交易日，可能无法成功加载复盘数据
              </span>
            )}
            <button onClick={() => ws.sendMessage('TRIGGER_LLM_REVIEW', { date: reviewDate })}
              disabled={ws.status !== 'CONNECTED'}
              className="w-full bg-amber-500/10 hover:bg-amber-500/20 disabled:opacity-30 text-amber-400 border border-amber-500/20 py-1.5 rounded text-[11px] font-bold transition-all active:scale-[0.98] flex items-center justify-center gap-1">
              <Bot className="h-3 w-3" /> AI 复盘
            </button>
            <button onClick={() => ws.sendMessage('TRIGGER_WECHAT_TEST', {})}
              disabled={ws.status !== 'CONNECTED'}
              className="w-full bg-emerald-500/10 hover:bg-emerald-500/20 disabled:opacity-30 text-emerald-400 border border-emerald-500/20 py-1.5 rounded text-[11px] font-bold transition-all active:scale-[0.98] flex items-center justify-center gap-1">
              <Play className="h-3 w-3" /> 企微测试
            </button>
          </div>

          {/* Stepper — 仅在任务活跃时显示 */}
          {ws.stepper && ws.stepper.status !== 'PENDING' && (
            <div className="shrink-0 border-t border-white/5 pt-2">
              <div className="text-[10px] text-zinc-500 font-mono mb-1">任务步进</div>
              <StepperPanel stepper={ws.stepper} subLogs={subLogs} compact />
            </div>
          )}

        </aside>

        {/* ── Center: GEX + CVD 一列 ── */}
        <main className="flex-1 flex flex-col overflow-hidden min-w-0 p-2 gap-2">
          <div className="flex-1 min-h-0">
            <GexChart data={ws.gexProfile} />
          </div>
          <div className="shrink-0" style={{ height: '25%' }}>
            <CVDChart cvd={ws.microMetrics?.cvd ?? null} />
          </div>
        </main>

        {/* ── B Column: Ticker 成交区 ── */}
        <div className="w-[247px] shrink-0 border-l border-white/5">
          <TickerColumn ticks={ws.ticker?.ticks ?? null} tickerCode={activeTicker} />
        </div>

        {/* ── A Column: 盘口核心区 (w-80) ── */}
        <div className="w-80 shrink-0 border-l border-white/5 bg-zinc-950/60 overflow-hidden">
          <OrderBookLadder
            data={ws.orderBook}
            spotPrice={ws.gexProfile?.spotPrice}
            obi={ws.microMetrics?.obi}
          />
        </div>
      </div>

      {/* ═══ Bottom: Collapsible console + stepper ═══ */}
      <footer className="shrink-0 border-t border-white/5 bg-zinc-950/80 flex flex-col">
        <button onClick={() => setBottomOpen(!bottomOpen)}
          className="flex items-center justify-center gap-1 py-1 text-[10px] text-zinc-500 hover:text-zinc-300 font-mono transition-colors">
          {bottomOpen ? <ChevronDown className="h-3 w-3" /> : <ChevronUp className="h-3 w-3" />}
          {bottomOpen ? '收起' : '展开'} 日志
        </button>

        {bottomOpen && (
          <div className="px-2 pb-2" style={{ height: '200px' }}>
            <ConsoleLog logs={ws.logs} onClear={ws.clearLogs} />
          </div>
        )}
      </footer>

      {/* ═══ Parameter Drawer (overlay) ═══ */}
      {isDrawerOpen && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-[100]"
          onClick={() => setIsDrawerOpen(false)} />
      )}
      <div className={`fixed right-0 top-0 bottom-0 w-80 bg-zinc-950/95 border-l border-white/10 p-6 shadow-2xl backdrop-blur-xl z-[101] transition-transform duration-300 ${
        isDrawerOpen ? 'translate-x-0' : 'translate-x-full'
      } flex flex-col justify-between overflow-y-auto`}>
        <div className="flex flex-col gap-6">
          <div className="flex justify-between items-center border-b border-white/5 pb-3">
            <div className="flex items-center gap-2">
              <Settings className="h-5 w-5 text-emerald-400" />
              <h3 className="text-zinc-100 font-bold text-base">系统微观参数调优</h3>
            </div>
            <button onClick={() => setIsDrawerOpen(false)}
              aria-label="关闭参数面板"
              className="p-1 text-zinc-400 hover:text-white hover:bg-white/5 rounded-md">
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="flex flex-col gap-5 font-mono text-[12px]">
            <div className="flex flex-col gap-2">
              <div className="flex justify-between">
                <span className="text-zinc-400 font-bold">IV 采样频次区间</span>
                <span className="text-emerald-400">{ivInterval >= 60 ? `${Math.floor(ivInterval / 60)}min` : `${ivInterval}s`}</span>
              </div>
              <input type="range" min="60" max="3600" step="60" value={ivInterval}
                onChange={(e) => setIvInterval(parseInt(e.target.value))}
                className="w-full accent-emerald-500 h-1 bg-zinc-800 rounded-lg cursor-pointer" />
              <span className="text-[10px] text-zinc-600">后端轮询市场微观指标的间隔秒数，变更即时生效。</span>
            </div>

            <div className="flex flex-col gap-2">
              <div className="flex justify-between">
                <span className="text-zinc-400 font-bold">VPIN 交易量分桶大小</span>
                <span className="text-amber-400">{vpinBucketSize.toLocaleString()} 股</span>
              </div>
              <input type="range" min="10000" max="200000" step="5000" value={vpinBucketSize}
                onChange={(e) => setVpinBucketSize(parseInt(e.target.value))}
                className="w-full accent-amber-500 h-1 bg-zinc-800 rounded-lg cursor-pointer" />
              <span className="text-[10px] text-zinc-600">变更后自动重置 VPIN 分桶状态。</span>
            </div>

            <div className="flex flex-col gap-3 border-t border-white/5 pt-4">
              <span className="text-zinc-400 font-bold">多代码监控管理</span>
              <form onSubmit={handleAddTicker} className="flex gap-2">
                <input type="text" placeholder="E.g. US.TSLA, US.AAPL" value={newTicker}
                  onChange={(e) => setNewTicker(e.target.value)}
                  className="flex-1 bg-zinc-900 border border-white/10 px-2.5 py-1.5 rounded-lg text-zinc-300 placeholder-zinc-600 outline-none text-[11px]" />
                <button type="submit"
                  aria-label="添加新交易标的"
                  className="p-1.5 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 border border-emerald-500/20 rounded-lg transition-all active:scale-95">
                  <Plus className="h-4 w-4" />
                </button>
              </form>
              <div className="flex flex-col gap-1.5 max-h-44 overflow-y-auto pr-1">
                {tickers.map((t) => (
                  <div key={t} className="flex justify-between items-center bg-white/5 py-1.5 px-2.5 rounded-lg border border-white/5">
                    <span className="font-bold text-zinc-300">{t}</span>
                    {t !== 'US.QQQ' && (
                      <button onClick={() => handleDeleteTicker(t)}
                        className="text-zinc-500 hover:text-rose-400 p-0.5 rounded">
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                    {t === 'US.QQQ' && (
                      <span className="text-[10px] text-zinc-600 font-bold border border-zinc-800 px-1 py-0.2 rounded bg-black/20">CORE</span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
        <div className="border-t border-white/5 pt-4 mt-6">
          <p className="text-[10px] text-zinc-500 text-center">* 100% 局限前端沙盒，无生产数据库写入污染。</p>
        </div>
      </div>
    </div>
  );
};

export default DashboardPage;
