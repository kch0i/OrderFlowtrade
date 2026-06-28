import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  TrendingUp, Target, Activity,
  Calendar, CheckCircle2, XCircle, Zap, BarChart3,
} from 'lucide-react';
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell, Scatter,
  LineChart, Line, ComposedChart, Legend, ReferenceLine,
} from 'recharts';
import * as api from '../api/backtest';
import type {
  SignalItem, SignalAccuracy, StrategyItem,
} from '../types/backtest';

// ═══════════════════════════════════════════
// 常量
// ═══════════════════════════════════════════

const COLORS = ['#10b981', '#3b82f6', '#f59e0b', '#8b5cf6', '#ec4899', '#06b6d4', '#f97316', '#84cc16'];
const TABS = [
  { key: 'signals' as const, label: '信号分析' },
  { key: 'strategies' as const, label: '策略绩效' },
];

const formatPct = (v: number | null | undefined): string => {
  if (v == null) return '-';
  return `${(v * 100).toFixed(1)}%`;
};

// ═══════════════════════════════════════════
// 子组件: 统计卡片
// ═══════════════════════════════════════════

const StatCard: React.FC<{
  label: string;
  value: string;
  sub?: string;
  icon: React.ReactNode;
  accent: 'emerald' | 'amber' | 'rose' | 'blue';
}> = ({ label, value, sub, icon, accent }) => {
  const borders: Record<string, string> = {
    emerald: 'border-emerald-500/20',
    amber: 'border-amber-500/20',
    rose: 'border-rose-500/20',
    blue: 'border-blue-500/20',
  };
  const icons: Record<string, string> = {
    emerald: 'text-emerald-400',
    amber: 'text-amber-400',
    rose: 'text-rose-400',
    blue: 'text-blue-400',
  };
  return (
    <div className={`glass-panel p-3 flex items-center gap-3 ${borders[accent]}`}>
      <div className={icons[accent]}>{icon}</div>
      <div className="flex-1 min-w-0">
        <div className="text-[10px] text-zinc-500 truncate">{label}</div>
        <div className="text-base font-bold text-zinc-100 font-mono truncate">{value}</div>
        {sub && <div className="text-[10px] text-zinc-500 mt-0.5">{sub}</div>}
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// 子组件: 信号准确率柱状图
// ═══════════════════════════════════════════

const SignalAccuracyChart: React.FC<{ data: SignalAccuracy[] }> = ({ data }) => {
  if (!data.length) {
    return (
      <div className="glass-panel p-6 flex items-center justify-center text-zinc-500 text-sm min-h-[240px]">
        暂无信号准确率数据
      </div>
    );
  }

  const chartData = data.map((d) => ({
    name: d.signalName,
    accuracy: +(d.accuracy * 100).toFixed(1),
    total: d.total,
    correct: d.correct,
  }));

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <Target className="h-3.5 w-3.5 text-emerald-400" />
        信号类型准确率
      </h3>
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={chartData} margin={{ top: 4, right: 16, left: 0, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
          <XAxis
            dataKey="name"
            tick={{ fontSize: 10, fill: '#71717a' }}
            axisLine={{ stroke: 'rgba(255,255,255,0.06)' }}
            tickLine={false}
            interval={0}
          />
          <YAxis
            domain={[0, 100]}
            tick={{ fontSize: 10, fill: '#71717a' }}
            tickFormatter={(v) => `${v}%`}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: '#18181b',
              border: '1px solid rgba(255,255,255,0.1)',
              borderRadius: '8px',
              fontSize: '11px',
              color: '#e4e4e7',
            }}
            formatter={(_value: number, _name: string, item: unknown) => {
              const p = (item as { payload: typeof chartData[0] }).payload;
              return [`${p.accuracy}% (${p.correct}/${p.total})`, '准确率'];
            }}
          />
          <Bar dataKey="accuracy" radius={[4, 4, 0, 0]} maxBarSize={48}>
            {chartData.map((entry, i) => (
              <Cell key={i} fill={entry.accuracy >= 60 ? '#10b981' : entry.accuracy >= 40 ? '#f59e0b' : '#ef4444'} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
};

// ═══════════════════════════════════════════
// 子组件: 信号时间线散点图
// ═══════════════════════════════════════════

const SignalTimelineChart: React.FC<{ signals: SignalItem[] }> = ({ signals }) => {
  // 构建价格线 + 信号标记
  const validSignals = signals.filter((s) => s.spotPrice != null);

  if (!validSignals.length) {
    return (
      <div className="glass-panel p-6 flex items-center justify-center text-zinc-500 text-sm min-h-[280px]">
        暂无信号数据
      </div>
    );
  }

  // 按时间排序
  const sorted = [...validSignals].sort(
    (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime()
  );

  const avgPrice = sorted.reduce((sum, s) => sum + (s.spotPrice ?? 0), 0) / sorted.length;

  // 价格线数据
  const lineData = sorted.map((s, i) => ({
    index: i,
    time: s.timestamp.slice(11, 16),
    price: +(s.spotPrice ?? 0).toFixed(2),
  }));

  // 信号散点数据：正确/错误分开
  const correctPoints = sorted
    .map((s, i) => ({ index: i, time: s.timestamp.slice(11, 16), price: +(s.spotPrice ?? 0).toFixed(2) }))
    .filter((_, i) => sorted[i].correct === true);

  const wrongPoints = sorted
    .map((s, i) => ({ index: i, time: s.timestamp.slice(11, 16), price: +(s.spotPrice ?? 0).toFixed(2) }))
    .filter((_, i) => sorted[i].correct === false);

  const unknownPoints = sorted
    .map((s, i) => ({ index: i, time: s.timestamp.slice(11, 16), price: +(s.spotPrice ?? 0).toFixed(2) }))
    .filter((_, i) => sorted[i].correct === null);

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <Activity className="h-3.5 w-3.5 text-blue-400" />
        信号时间线
        <span className="text-[10px] text-zinc-500 font-normal ml-1">
          (绿=正确 红=错误 灰=未知)
        </span>
      </h3>
      <ResponsiveContainer width="100%" height={280}>
        <ComposedChart data={lineData} margin={{ top: 4, right: 16, left: 0, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
          <XAxis
            dataKey="index"
            tick={{ fontSize: 10, fill: '#71717a' }}
            tickFormatter={(v) => lineData[v]?.time ?? ''}
            axisLine={{ stroke: 'rgba(255,255,255,0.06)' }}
            tickLine={false}
            interval="preserveStartEnd"
          />
          <YAxis
            domain={['auto', 'auto']}
            tick={{ fontSize: 10, fill: '#71717a' }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: '#18181b',
              border: '1px solid rgba(255,255,255,0.1)',
              borderRadius: '8px',
              fontSize: '11px',
              color: '#e4e4e7',
            }}
          />
          <ReferenceLine y={avgPrice} stroke="#71717a" strokeDasharray="4 4" strokeWidth={0.5} />
          <Line
            type="monotone"
            dataKey="price"
            stroke="#3b82f6"
            strokeWidth={1}
            dot={false}
            name="价格"
          />
          {correctPoints.length > 0 && (
            <Scatter data={correctPoints} fill="#10b981" name="正确" legendType="circle" />
          )}
          {wrongPoints.length > 0 && (
            <Scatter data={wrongPoints} fill="#ef4444" name="错误" legendType="circle" />
          )}
          {unknownPoints.length > 0 && (
            <Scatter data={unknownPoints} fill="#71717a" name="未知" legendType="circle" />
          )}
          <Legend
            wrapperStyle={{ fontSize: '10px', color: '#a1a1aa' }}
            iconSize={8}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
};

// ═══════════════════════════════════════════
// 子组件: 策略累计收益率曲线
// ═══════════════════════════════════════════

const StrategyReturnChart: React.FC<{ strategies: StrategyItem[] }> = ({ strategies }) => {
  const validStrategies = strategies.filter(
    (s) => s.spotPrice != null && s.forwardPrice != null && s.action !== 'HOLD'
  );

  if (!validStrategies.length) {
    return (
      <div className="glass-panel p-6 flex items-center justify-center text-zinc-500 text-sm min-h-[260px]">
        暂无策略绩效数据
      </div>
    );
  }

  // 按策略名分组，计算每组的累计模拟收益
  // 假设每笔交易投入 $100，正确则收益 = |priceChange|/spotPrice * 100，错误则亏损相同金额
  const tradeSize = 100;
  const byStrategy = new Map<string, { time: string; cumulative: number }[]>();

  const sorted = [...validStrategies].sort(
    (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime()
  );

  for (const s of sorted) {
    const name = s.strategyName;
    if (!byStrategy.has(name)) byStrategy.set(name, []);

    const prev = byStrategy.get(name)!;
    const lastCum = prev.length > 0 ? prev[prev.length - 1].cumulative : 0;
    const pctChange = Math.abs(s.priceChange!) / s.spotPrice!;
    const tradePnL = s.correct ? tradeSize * pctChange : -tradeSize * pctChange;

    prev.push({
      time: s.timestamp.slice(5, 16),
      cumulative: +(lastCum + tradePnL).toFixed(2),
    });
  }

  // 找出最大序列长度并对齐
  const maxLen = Math.max(...Array.from(byStrategy.values()).map((arr) => arr.length));
  const chartData: Record<string, unknown>[] = [];
  for (let i = 0; i < maxLen; i++) {
    const point: Record<string, unknown> = { index: i };
    for (const [name, arr] of byStrategy) {
      point[name] = i < arr.length ? arr[i].cumulative : null;
    }
    chartData.push(point);
  }

  const strategyNames = Array.from(byStrategy.keys());

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <TrendingUp className="h-3.5 w-3.5 text-emerald-400" />
        累计模拟收益曲线 (每笔$100)
      </h3>
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={chartData} margin={{ top: 4, right: 16, left: 0, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
          <XAxis
            dataKey="index"
            tick={{ fontSize: 10, fill: '#71717a' }}
            axisLine={{ stroke: 'rgba(255,255,255,0.06)' }}
            tickLine={false}
            tickFormatter={() => ''}
          />
          <YAxis
            tick={{ fontSize: 10, fill: '#71717a' }}
            tickFormatter={(v) => `$${v}`}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: '#18181b',
              border: '1px solid rgba(255,255,255,0.1)',
              borderRadius: '8px',
              fontSize: '11px',
              color: '#e4e4e7',
            }}
          />
          <ReferenceLine y={0} stroke="#71717a" strokeWidth={0.5} />
          {strategyNames.map((name, i) => (
            <Line
              key={name}
              type="monotone"
              dataKey={name}
              stroke={COLORS[i % COLORS.length]}
              strokeWidth={1.5}
              dot={false}
              connectNulls
              name={name}
            />
          ))}
          <Legend
            wrapperStyle={{ fontSize: '10px', color: '#a1a1aa' }}
            iconSize={8}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
};

// ═══════════════════════════════════════════
// 子组件: 策略明细表格
// ═══════════════════════════════════════════

const StrategyDetailTable: React.FC<{
  strategies: StrategyItem[];
}> = ({ strategies }) => {
  // 按策略名分组统计
  const byName = new Map<string, StrategyItem[]>();
  for (const s of strategies) {
    if (s.action === 'HOLD') continue;
    const name = s.strategyName;
    if (!byName.has(name)) byName.set(name, []);
    byName.get(name)!.push(s);
  }

  const rows = Array.from(byName.entries()).map(([name, items]) => {
    const total = items.length;
    const correctCount = items.filter((s) => s.correct === true).length;
    const accuracy = total > 0 ? correctCount / total : 0;
    const avgConfidence = items.reduce((sum, s) => sum + (s.confidence ?? 0), 0) / total;

    const tradeSize = 100;
    let totalPnL = 0;
    for (const s of items) {
      if (s.spotPrice && s.priceChange != null && s.action !== 'HOLD') {
        const pctChange = Math.abs(s.priceChange) / s.spotPrice;
        totalPnL += s.correct ? tradeSize * pctChange : -tradeSize * pctChange;
      }
    }

    return {
      name,
      total,
      correct: correctCount,
      accuracy: +(accuracy * 100).toFixed(1),
      avgConfidence: +(avgConfidence * 100).toFixed(1),
      totalPnL: +totalPnL.toFixed(2),
    };
  });

  rows.sort((a, b) => b.totalPnL - a.totalPnL);

  if (!rows.length) {
    return (
      <div className="glass-panel p-6 flex items-center justify-center text-zinc-500 text-sm min-h-[160px]">
        暂无策略明细数据
      </div>
    );
  }

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <BarChart3 className="h-3.5 w-3.5 text-amber-400" />
        策略明细
        <span className="text-[10px] text-zinc-500 font-normal ml-1">({rows.length} 项)</span>
      </h3>
      <div className="overflow-x-auto">
        <table className="w-full text-[11px]">
          <thead>
            <tr className="text-zinc-500 border-b border-white/5">
              <th className="text-left py-2 px-3 font-normal">策略名称</th>
              <th className="text-right py-2 px-3 font-normal">信号数</th>
              <th className="text-right py-2 px-3 font-normal">准确率</th>
              <th className="text-right py-2 px-3 font-normal">平均置信度</th>
              <th className="text-right py-2 px-3 font-normal">总P&L</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr
                key={r.name}
                className="border-b border-white/[0.02] hover:bg-white/[0.02] transition-colors"
              >
                <td className="py-2 px-3 font-mono text-zinc-300">{r.name}</td>
                <td className="py-2 px-3 text-right font-mono text-zinc-400">{r.total}</td>
                <td className={`py-2 px-3 text-right font-mono font-bold ${
                  r.accuracy >= 60 ? 'text-emerald-400' : r.accuracy >= 40 ? 'text-amber-400' : 'text-rose-400'
                }`}>
                  {r.accuracy}%
                </td>
                <td className="py-2 px-3 text-right font-mono text-zinc-400">
                  {r.avgConfidence}%
                </td>
                <td className={`py-2 px-3 text-right font-mono font-bold ${
                  r.totalPnL >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}>
                  {r.totalPnL >= 0 ? '+' : ''}${r.totalPnL.toFixed(2)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// 主页面组件
// ═══════════════════════════════════════════

const BacktestPage: React.FC = () => {
  const today = new Date().toISOString().slice(0, 10);
  const thirtyDaysAgo = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10);

  const [dateStart, setDateStart] = useState(thirtyDaysAgo);
  const [dateEnd, setDateEnd] = useState(today);
  const [ticker, setTicker] = useState('US.QQQ');
  const [activeTab, setActiveTab] = useState<'signals' | 'strategies'>('signals');

  const [signals, setSignals] = useState<SignalItem[]>([]);
  const [accuracyData, setAccuracyData] = useState<SignalAccuracy[]>([]);
  const [strategies, setStrategies] = useState<StrategyItem[]>([]);

  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    setLoading(true);
    const params = {
      ticker: ticker || undefined,
      start: dateStart || undefined,
      end: dateEnd || undefined,
    };

    try {
      const [sigRes, accRes, stratRes] = await Promise.all([
        api.fetchSignals(params),
        api.fetchSignalAccuracy(params),
        api.fetchStrategies(params),
      ]);
      setSignals(sigRes.signals);
      setAccuracyData(accRes.accuracy);
      setStrategies(stratRes.strategies);
    } catch (err) {
      console.error('Failed to load backtest data:', err);
    }

    setLoading(false);
  }, [ticker, dateStart, dateEnd]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // ═══ 汇总计算 ═══

  const summaryStats = useMemo(() => {
    const validSignals = signals.filter((s) => s.correct !== null);
    const totalValid = validSignals.length;
    const correctCount = validSignals.filter((s) => s.correct).length;
    const accuracyRate = totalValid > 0 ? correctCount / totalValid : 0;

    let bestSignal = { name: '-', accuracy: 0 };
    let worstSignal = { name: '-', accuracy: 1 };
    for (const a of accuracyData) {
      if (a.total >= 3 && a.accuracy > bestSignal.accuracy) {
        bestSignal = { name: a.signalName, accuracy: a.accuracy };
      }
      if (a.total >= 3 && a.accuracy < worstSignal.accuracy) {
        worstSignal = { name: a.signalName, accuracy: a.accuracy };
      }
    }

    const validStrats = strategies.filter((s) => s.correct !== null);
    const stratTotal = validStrats.length;
    const stratCorrect = validStrats.filter((s) => s.correct).length;
    const stratAccuracy = stratTotal > 0 ? stratCorrect / stratTotal : 0;

    return {
      totalSignals: signals.length,
      totalStrategies: strategies.length,
      accuracyRate,
      bestSignal,
      worstSignal,
      stratAccuracy,
    };
  }, [signals, strategies, accuracyData]);

  // ═══ Render ═══

  if (loading && !signals.length && !strategies.length) {
    return (
      <div className="h-full flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <Activity className="h-8 w-8 text-emerald-400 animate-pulse" />
          <span className="text-sm text-zinc-500">加载回测数据...</span>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-4 space-y-4">
      {/* ── Header: 标题 + 筛选器 ── */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Zap className="h-5 w-5 text-amber-400" />
          <h1 className="text-sm font-bold text-zinc-200">回测验证</h1>
        </div>

        <div className="flex items-center gap-2">
          <input
            type="text"
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
            placeholder="标的代码..."
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                       focus:outline-none focus:border-amber-500/50 w-28"
          />
          <div className="flex items-center gap-1.5">
            <Calendar className="h-3 w-3 text-zinc-500" />
            <input
              type="date"
              value={dateStart}
              onChange={(e) => setDateStart(e.target.value)}
              className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                         focus:outline-none focus:border-amber-500/50 w-32"
            />
          </div>
          <span className="text-zinc-600 text-xs">→</span>
          <input
            type="date"
            value={dateEnd}
            onChange={(e) => setDateEnd(e.target.value)}
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                       focus:outline-none focus:border-amber-500/50 w-32"
          />

          <button
            onClick={loadData}
            className="ml-2 px-3 py-1 rounded bg-amber-500/10 border border-amber-500/20
                       text-[11px] text-amber-400 font-bold hover:bg-amber-500/20 transition-colors"
          >
            查询
          </button>
        </div>
      </div>

      {/* ── 统计卡片行 ── */}
      <div className="grid grid-cols-4 gap-3">
        <StatCard
          label="总信号数"
          value={`${summaryStats.totalSignals}`}
          sub={`策略信号 ${summaryStats.totalStrategies} 条`}
          icon={<Zap className="h-5 w-5" />}
          accent="blue"
        />
        <StatCard
          label="信号准确率"
          value={formatPct(summaryStats.accuracyRate)}
          sub={signals.filter((s) => s.correct !== null).length > 0
            ? `${signals.filter((s) => s.correct).length}/${signals.filter((s) => s.correct !== null).length}`
            : '无有效信号'}
          icon={<Target className="h-5 w-5" />}
          accent={summaryStats.accuracyRate >= 0.6 ? 'emerald' : 'amber'}
        />
        <StatCard
          label="最佳信号"
          value={summaryStats.bestSignal.accuracy > 0
            ? `${summaryStats.bestSignal.name} ${formatPct(summaryStats.bestSignal.accuracy)}`
            : '-'}
          icon={<CheckCircle2 className="h-5 w-5" />}
          accent="emerald"
        />
        <StatCard
          label="最差信号"
          value={summaryStats.worstSignal.name !== '-'
            ? `${summaryStats.worstSignal.name} ${formatPct(summaryStats.worstSignal.accuracy)}`
            : '-'}
          icon={<XCircle className="h-5 w-5" />}
          accent="rose"
        />
      </div>

      {/* ── 标签页切换 ── */}
      <div className="flex items-center gap-1">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`px-4 py-1.5 rounded text-[11px] font-bold transition-colors ${
              activeTab === tab.key
                ? 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
                : 'text-zinc-500 hover:text-zinc-300 border border-transparent'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* ── 信号分析 Tab 内容 ── */}
      {activeTab === 'signals' && (
        <div className="space-y-4">
          <SignalAccuracyChart data={accuracyData} />
          <SignalTimelineChart signals={signals} />
        </div>
      )}

      {/* ── 策略绩效 Tab 内容 ── */}
      {activeTab === 'strategies' && (
        <div className="space-y-4">
          <StrategyReturnChart strategies={strategies} />
          <StrategyDetailTable strategies={strategies} />
        </div>
      )}
    </div>
  );
};

export default BacktestPage;
