import React, { useState, useEffect } from 'react';
import {
  CandlestickChart, Activity, Zap, SkipBack, SkipForward,
  Calendar,
} from 'lucide-react';
import {
  Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, BarChart, Bar, ComposedChart, ReferenceLine,
} from 'recharts';
import * as api from '../api/charts';
import type {
  KlineBar, MicroMetricsPoint, GexProfileSnapshot,
} from '../types/charts';

// ═══════════════════════════════════════════
// 常量
// ═══════════════════════════════════════════

const TICKER_OPTIONS = ['US.QQQ', 'US.SPY', 'US.AAPL'];

const PERIOD_OPTIONS: { label: string; ktype: string }[] = [
  { label: '1分', ktype: 'K_1M' },
  { label: '5分', ktype: 'K_5M' },
  { label: '15分', ktype: 'K_15M' },
  { label: '60分', ktype: 'K_60M' },
  { label: '日线', ktype: 'K_DAY' },
];

const TAB_KEYS = ['kline', 'micro', 'gex'] as const;
type TabKey = (typeof TAB_KEYS)[number];

const TAB_LABELS: Record<TabKey, string> = {
  kline: 'K线图',
  micro: '微结构指标',
  gex: 'GEX剖面回放',
};

const GEX_GREEN = '#10b981';
const GEX_RED = '#ef4444';
const VPIN_REFERENCE = 0.8;

const formatTime = (t: string): string => {
  if (!t) return '-';
  return t.slice(5, 16).replace('T', ' ');
};

// ═══════════════════════════════════════════
// 子组件: 加载态 & 空态
// ═══════════════════════════════════════════

const LoadingSpinner: React.FC<{ text?: string }> = ({ text = '加载中...' }) => (
  <div className="flex flex-col items-center justify-center gap-3 min-h-[300px]">
    <Activity className="h-8 w-8 text-emerald-400 animate-pulse" />
    <span className="text-sm text-zinc-500">{text}</span>
  </div>
);

const EmptyState: React.FC<{ text?: string }> = ({ text = '暂无数据' }) => (
  <div className="glass-panel p-6 flex items-center justify-center text-zinc-500 text-sm min-h-[300px]">
    {text}
  </div>
);

// ═══════════════════════════════════════════
// Recharts 通用 Tooltip 样式
// ═══════════════════════════════════════════

const tooltipStyle: React.CSSProperties = {
  backgroundColor: '#18181b',
  border: '1px solid rgba(255,255,255,0.1)',
  borderRadius: '8px',
  fontSize: '11px',
  color: '#e4e4e7',
};

// ═══════════════════════════════════════════
// Tab: K线图
// ═══════════════════════════════════════════

const KlineTab: React.FC<{
  ticker: string;
  dateStart: string;
  dateEnd: string;
}> = ({ ticker, dateStart, dateEnd }) => {
  const [period, setPeriod] = useState('K_1M');
  const [bars, setBars] = useState<KlineBar[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api.fetchKline({
      code: ticker,
      ktype: period,
      start: dateStart ? `${dateStart}T00:00:00` : undefined,
      end: dateEnd ? `${dateEnd}T23:59:59` : undefined,
      limit: 1000,
    }).then((res) => {
      if (!cancelled) setBars(res.bars);
    }).catch((err) => {
      console.error('Failed to load kline:', err);
      if (!cancelled) setBars([]);
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => { cancelled = true; };
  }, [ticker, period, dateStart, dateEnd]);

  if (loading) return <LoadingSpinner text="加载K线数据..." />;
  if (!bars.length) return <EmptyState text="暂无K线数据，请检查日期范围或标的" />;

  // 构建图表数据：用于 ComposedChart（volume bar + close line + high/low band）
  const chartData = bars.map((b) => ({
    time: formatTime(b.time),
    timeFull: b.time,
    open: b.open,
    high: b.high,
    low: b.low,
    close: b.close,
    volume: b.volume,
    // high-low band
    highRange: [b.low, b.high],
  }));

  return (
    <div className="space-y-3">
      {/* Period selector */}
      <div className="flex items-center gap-1">
        {PERIOD_OPTIONS.map((opt) => (
          <button
            key={opt.ktype}
            onClick={() => setPeriod(opt.ktype)}
            className={`px-3 py-1 rounded text-[11px] font-bold transition-colors ${
              period === opt.ktype
                ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
            }`}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {/* Chart */}
      <div className="glass-panel p-4">
        <ResponsiveContainer width="100%" height={420}>
          <ComposedChart data={chartData}>
            <defs>
              <linearGradient id="volumeGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#10b981" stopOpacity={0.4} />
                <stop offset="100%" stopColor="#10b981" stopOpacity={0.05} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis
              dataKey="time"
              tick={{ fontSize: 10, fill: '#71717a' }}
              axisLine={{ stroke: 'rgba(255,255,255,0.06)' }}
              tickLine={false}
              interval="preserveStartEnd"
            />
            <YAxis
              yAxisId="price"
              orientation="right"
              tick={{ fontSize: 10, fill: '#71717a' }}
              tickFormatter={(v: number) => `$${v.toFixed(1)}`}
              axisLine={false}
              tickLine={false}
              domain={['auto', 'auto']}
            />
            <YAxis
              yAxisId="volume"
              orientation="left"
              tick={{ fontSize: 10, fill: '#71717a' }}
              tickFormatter={(v: number) => v >= 1000 ? `${(v / 1000).toFixed(0)}K` : String(v)}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              contentStyle={tooltipStyle}
              formatter={(value: number, name: string) => {
                if (name === 'volume') return [value.toLocaleString(), '成交量'];
                return [`$${value.toFixed(2)}`, name];
              }}
              labelFormatter={(label) => `时间: ${label}`}
            />
            {/* Volume bars */}
            <Bar
              yAxisId="volume"
              dataKey="volume"
              fill="url(#volumeGrad)"
              opacity={0.5}
              maxBarSize={20}
            />
            {/* Close price line */}
            <Line
              yAxisId="price"
              type="monotone"
              dataKey="close"
              stroke="#10b981"
              strokeWidth={1.5}
              dot={false}
              name="close"
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// Tab: 微结构指标
// ═══════════════════════════════════════════

const MicroTab: React.FC<{
  ticker: string;
  dateStart: string;
  dateEnd: string;
}> = ({ ticker, dateStart, dateEnd }) => {
  const [points, setPoints] = useState<MicroMetricsPoint[]>([]);
  const [loading, setLoading] = useState(true);

  // Metric toggles
  const [showOfi, setShowOfi] = useState(true);
  const [showObi, setShowObi] = useState(true);
  const [showVpin, setShowVpin] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api.fetchMicroMetrics({
      ticker,
      start: dateStart ? `${dateStart}T00:00:00` : undefined,
      end: dateEnd ? `${dateEnd}T23:59:59` : undefined,
    }).then((res) => {
      if (!cancelled) setPoints(res.points);
    }).catch((err) => {
      console.error('Failed to load micro metrics:', err);
      if (!cancelled) setPoints([]);
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => { cancelled = true; };
  }, [ticker, dateStart, dateEnd]);

  if (loading) return <LoadingSpinner text="加载微结构指标..." />;
  if (!points.length) return <EmptyState text="暂无微结构数据，请检查日期范围或标的" />;

  const chartData = points.map((p) => ({
    time: formatTime(p.timestamp),
    timeFull: p.timestamp,
    ofi: p.ofi,
    obi: p.obi,
    vpin: p.vpin,
  }));

  // OFI uses left Y-axis (volume scale)
  // OBI and VPIN use right Y-axis (normalized scale -1..1 / 0..1)

  return (
    <div className="space-y-3">
      {/* Metric toggles */}
      <div className="flex items-center gap-2">
        <span className="text-[10px] text-zinc-500 mr-1">指标:</span>
        {([
          { key: 'ofi', label: 'OFI', state: showOfi, setter: setShowOfi, color: '#3b82f6' },
          { key: 'obi', label: 'OBI', state: showObi, setter: setShowObi, color: '#f59e0b' },
          { key: 'vpin', label: 'VPIN', state: showVpin, setter: setShowVpin, color: '#ef4444' },
        ] as const).map(({ key, label, state, setter, color }) => (
          <button
            key={key}
            onClick={() => setter(!state)}
            className={`px-2 py-0.5 rounded text-[10px] font-bold transition-colors border ${
              state
                ? 'border-current opacity-100'
                : 'border-transparent text-zinc-600'
            }`}
            style={state ? { color, backgroundColor: `${color}15` } : undefined}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Chart */}
      <div className="glass-panel p-4">
        <ResponsiveContainer width="100%" height={380}>
          <ComposedChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis
              dataKey="time"
              tick={{ fontSize: 10, fill: '#71717a' }}
              axisLine={{ stroke: 'rgba(255,255,255,0.06)' }}
              tickLine={false}
              interval="preserveStartEnd"
            />
            {/* Left Y: OFI (order flow imbalance, can be large numbers) */}
            <YAxis
              yAxisId="ofi"
              orientation="left"
              tick={{ fontSize: 10, fill: '#71717a' }}
              axisLine={false}
              tickLine={false}
              hide={!showOfi}
            />
            {/* Right Y: OBI / VPIN normalized scale */}
            <YAxis
              yAxisId="norm"
              orientation="right"
              domain={showVpin ? [0, 1] : [-1, 1]}
              tick={{ fontSize: 10, fill: '#71717a' }}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              contentStyle={tooltipStyle}
              formatter={(value: number, name: string) => {
                const labels: Record<string, string> = {
                  ofi: 'OFI', obi: 'OBI', vpin: 'VPIN',
                };
                return [typeof value === 'number' ? value.toFixed(4) : String(value), labels[name] || name];
              }}
              labelFormatter={(label) => `时间: ${label}`}
            />
            {/* VPIN high-risk reference line */}
            {showVpin && (
              <ReferenceLine
                yAxisId="norm"
                y={VPIN_REFERENCE}
                stroke="#ef4444"
                strokeDasharray="4 4"
                strokeWidth={1}
                label={{ value: 'VPIN 0.8 高风险', position: 'right', fill: '#ef4444', fontSize: 10 }}
              />
            )}
            {/* OFI line */}
            {showOfi && (
              <Line
                yAxisId="ofi"
                type="monotone"
                dataKey="ofi"
                stroke="#3b82f6"
                strokeWidth={1}
                dot={false}
                name="ofi"
              />
            )}
            {/* OBI line */}
            {showObi && (
              <Line
                yAxisId="norm"
                type="monotone"
                dataKey="obi"
                stroke="#f59e0b"
                strokeWidth={1}
                dot={false}
                name="obi"
              />
            )}
            {/* VPIN line */}
            {showVpin && (
              <Line
                yAxisId="norm"
                type="monotone"
                dataKey="vpin"
                stroke="#ef4444"
                strokeWidth={1.5}
                dot={false}
                name="vpin"
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// Tab: GEX 剖面回放
// ═══════════════════════════════════════════

const GexTab: React.FC<{
  ticker: string;
  dateStart: string;
  dateEnd: string;
}> = ({ ticker, dateStart, dateEnd }) => {
  const [snapshots, setSnapshots] = useState<GexProfileSnapshot[]>([]);
  const [loading, setLoading] = useState(true);
  const [idx, setIdx] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api.fetchGexProfile({
      ticker,
      start: dateStart ? `${dateStart}T00:00:00` : undefined,
      end: dateEnd ? `${dateEnd}T23:59:59` : undefined,
    }).then((res) => {
      if (!cancelled) {
        setSnapshots(res.snapshots);
        setIdx(0);
      }
    }).catch((err) => {
      console.error('Failed to load GEX profiles:', err);
      if (!cancelled) setSnapshots([]);
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => { cancelled = true; };
  }, [ticker, dateStart, dateEnd]);

  if (loading) return <LoadingSpinner text="加载GEX剖面数据..." />;
  if (!snapshots.length) return <EmptyState text="暂无GEX剖面数据，请检查日期范围或标的" />;

  const current = snapshots[idx];
  if (!current) return <EmptyState text="GEX数据异常" />;

  // Transform profile for BarChart: callGex -> positive right, putGex -> negative left
  const chartData = current.profile
    .slice()
    .sort((a, b) => a.strike - b.strike)
    .map((item) => ({
      strike: item.strike,
      callGex: item.callGex,
      putGex: -Math.abs(item.putGex), // negative for left side
      totalGex: item.totalGex,
    }));

  const totalSnapshots = snapshots.length;
  const tsOptions = snapshots.map((s, i) => ({
    value: String(i),
    label: formatTime(s.timestamp),
  }));

  return (
    <div className="space-y-3">
      {/* Playback controls */}
      <div className="flex items-center gap-3">
        <button
          onClick={() => setIdx(Math.max(0, idx - 1))}
          disabled={idx === 0}
          className="p-1.5 rounded hover:bg-white/5 disabled:opacity-30 text-zinc-400 transition-colors"
        >
          <SkipBack className="h-4 w-4" />
        </button>

        {/* Timestamp dropdown */}
        <select
          value={String(idx)}
          onChange={(e) => setIdx(Number(e.target.value))}
          className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                     focus:outline-none focus:border-emerald-500/50 flex-1 max-w-xs"
        >
          {tsOptions.map((opt) => (
            <option key={opt.value} value={opt.value}>{opt.label}</option>
          ))}
        </select>

        <button
          onClick={() => setIdx(Math.min(totalSnapshots - 1, idx + 1))}
          disabled={idx >= totalSnapshots - 1}
          className="p-1.5 rounded hover:bg-white/5 disabled:opacity-30 text-zinc-400 transition-colors"
        >
          <SkipForward className="h-4 w-4" />
        </button>

        <span className="text-[10px] text-zinc-500 font-mono ml-auto">
          {idx + 1} / {totalSnapshots}
        </span>
      </div>

      {/* Spot price info */}
      <div className="flex items-center gap-2 text-xs text-zinc-400">
        <span className="text-zinc-500">现货价格:</span>
        <span className="font-mono font-bold text-zinc-200">${current.spotPrice.toFixed(2)}</span>
      </div>

      {/* GEX BarChart */}
      <div className="glass-panel p-4">
        <ResponsiveContainer width="100%" height={380}>
          <BarChart data={chartData} barCategoryGap={1}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis
              dataKey="strike"
              tick={{ fontSize: 9, fill: '#71717a' }}
              axisLine={{ stroke: 'rgba(255,255,255,0.06)' }}
              tickLine={false}
              interval="preserveStartEnd"
              tickFormatter={(v: number) => `$${v}`}
            />
            <YAxis
              tick={{ fontSize: 10, fill: '#71717a' }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v: number) => v.toFixed(1)}
            />
            <Tooltip
              contentStyle={tooltipStyle}
              formatter={(value: number, name: string) => {
                const labels: Record<string, string> = {
                  callGex: 'Call GEX', putGex: 'Put GEX', totalGex: 'Total GEX',
                };
                return [value.toFixed(3), labels[name] || name];
              }}
              labelFormatter={(label: number) => `行权价: $${label}`}
            />
            {/* Spot price vertical reference line */}
            <ReferenceLine
              x={current.spotPrice}
              stroke="#fbbf24"
              strokeWidth={1.5}
              strokeDasharray="3 3"
              label={{ value: `$${current.spotPrice.toFixed(1)}`, position: 'top', fill: '#fbbf24', fontSize: 10 }}
            />
            {/* Call GEX (positive, green) */}
            <Bar dataKey="callGex" fill={GEX_GREEN} opacity={0.75} name="callGex" maxBarSize={12} />
            {/* Put GEX (negative, red) */}
            <Bar dataKey="putGex" fill={GEX_RED} opacity={0.75} name="putGex" maxBarSize={12} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// 主页面组件
// ═══════════════════════════════════════════

const ChartsPage: React.FC = () => {
  const today = new Date().toISOString().slice(0, 10);
  const sevenDaysAgo = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10);

  const [ticker, setTicker] = useState('US.QQQ');
  const [dateStart, setDateStart] = useState(sevenDaysAgo);
  const [dateEnd, setDateEnd] = useState(today);
  const [tab, setTab] = useState<TabKey>('kline');

  return (
    <div className="h-full overflow-y-auto p-4 space-y-4">
      {/* ── Header: title + ticker selector + date pickers ── */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <CandlestickChart className="h-5 w-5 text-emerald-400" />
          <h1 className="text-sm font-bold text-zinc-200">历史图表</h1>
        </div>

        <div className="flex items-center gap-2">
          {/* Ticker selector */}
          <select
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                       focus:outline-none focus:border-emerald-500/50"
          >
            {TICKER_OPTIONS.map((t) => (
              <option key={t} value={t}>{t}</option>
            ))}
          </select>

          {/* Date start */}
          <div className="flex items-center gap-1.5">
            <Calendar className="h-3 w-3 text-zinc-500" />
            <input
              type="date"
              value={dateStart}
              onChange={(e) => setDateStart(e.target.value)}
              className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                         focus:outline-none focus:border-emerald-500/50 w-32"
            />
          </div>
          <span className="text-zinc-600 text-xs">-</span>
          <input
            type="date"
            value={dateEnd}
            onChange={(e) => setDateEnd(e.target.value)}
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                       focus:outline-none focus:border-emerald-500/50 w-32"
          />
        </div>
      </div>

      {/* ── Tab bar ── */}
      <div className="flex items-center gap-1">
        {TAB_KEYS.map((key) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`flex items-center gap-1.5 px-3 py-1 rounded text-[11px] font-bold transition-colors ${
              tab === key
                ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
            }`}
          >
            {key === 'kline' && <CandlestickChart className="h-3 w-3" />}
            {key === 'micro' && <Activity className="h-3 w-3" />}
            {key === 'gex' && <Zap className="h-3 w-3" />}
            {TAB_LABELS[key]}
          </button>
        ))}
      </div>

      {/* ── Tab content ── */}
      {tab === 'kline' && (
        <KlineTab ticker={ticker} dateStart={dateStart} dateEnd={dateEnd} />
      )}
      {tab === 'micro' && (
        <MicroTab ticker={ticker} dateStart={dateStart} dateEnd={dateEnd} />
      )}
      {tab === 'gex' && (
        <GexTab ticker={ticker} dateStart={dateStart} dateEnd={dateEnd} />
      )}
    </div>
  );
};

export default ChartsPage;
