import React, { useState, useEffect, useCallback } from 'react';
import {
  TrendingUp, TrendingDown, DollarSign, Percent,
  Target, Activity, ChevronLeft, ChevronRight,
  Calendar, BarChart3, PieChart, List,
  ArrowUpRight, ArrowDownRight,
} from 'lucide-react';
import {
  AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, PieChart as RePieChart, Pie, Cell, Legend,
} from 'recharts';
import * as api from '../api/analytics';
import type {
  PnlSummary, PnlPoint, TradeRecord, OrderQuality, TickerPnl,
} from '../types/analytics';

// ═══════════════════════════════════════════
// 常量
// ═══════════════════════════════════════════

const PAGE_SIZE = 30;

const COLORS = ['#10b981', '#f59e0b', '#ef4444', '#3b82f6', '#8b5cf6', '#ec4899', '#06b6d4', '#f97316'];

const formatCurrency = (v: number | null | undefined): string => {
  if (v == null) return '-';
  const abs = Math.abs(v);
  const sign = v >= 0 ? '+' : '-';
  return `${sign}$${abs.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};

const formatPct = (v: number | null | undefined): string => {
  if (v == null) return '-';
  return `${(v * 100).toFixed(1)}%`;
};

const formatNumber = (v: number | null | undefined): string => {
  if (v == null) return '-';
  return v.toLocaleString();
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
// 子组件: P&L 曲线图
// ═══════════════════════════════════════════

const PnlChart: React.FC<{ data: PnlPoint[] }> = ({ data }) => {
  if (!data.length) {
    return (
      <div className="glass-panel p-6 flex items-center justify-center text-zinc-500 text-sm min-h-[300px]">
        暂无 P&L 数据
      </div>
    );
  }

  return (
    <div className="glass-panel p-4">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2">
          <Activity className="h-3.5 w-3.5 text-emerald-400" />
          P&L 累计曲线
        </h3>
        <span className="text-[10px] text-zinc-500 font-mono">
          {data[0]?.date?.slice(0, 10)} → {data[data.length - 1]?.date?.slice(0, 10)}
        </span>
      </div>
      <ResponsiveContainer width="100%" height={280}>
        <AreaChart data={data}>
          <defs>
            <linearGradient id="pnlGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#10b981" stopOpacity={0.3} />
              <stop offset="100%" stopColor="#10b981" stopOpacity={0.0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
          <XAxis
            dataKey="date"
            tick={{ fontSize: 10, fill: '#71717a' }}
            tickFormatter={(v) => v?.slice(5, 10) ?? ''}
            axisLine={{ stroke: 'rgba(255,255,255,0.06)' }}
            tickLine={false}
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
            formatter={(value: number) => [formatCurrency(value), 'P&L']}
            labelFormatter={(label) => `日期: ${label?.slice(0, 10)}`}
          />
          <Area
            type="monotone"
            dataKey="cumulativePnl"
            stroke="#10b981"
            strokeWidth={1.5}
            fill="url(#pnlGradient)"
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
};

// ═══════════════════════════════════════════
// 子组件: 按标的盈亏饼图
// ═══════════════════════════════════════════

const TickerPieChart: React.FC<{ data: TickerPnl[] }> = ({ data }) => {
  if (!data.length) {
    return (
      <div className="glass-panel p-6 flex items-center justify-center text-zinc-500 text-sm min-h-[280px]">
        暂无数据
      </div>
    );
  }

  // 只显示前 6 个，其余合并为 "其他"
  const top6 = data.slice(0, 6);
  const othersPnl = data.slice(6).reduce((sum, d) => sum + d.pnl, 0);
  const chartData = othersPnl > 0
    ? [...top6, { code: '其他', pnl: othersPnl, trades: 0 }]
    : top6;

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <PieChart className="h-3.5 w-3.5 text-emerald-400" />
        按标的盈亏分布
      </h3>
      <ResponsiveContainer width="100%" height={220}>
        <RePieChart>
          <Pie
            data={chartData}
            cx="50%"
            cy="50%"
            innerRadius={50}
            outerRadius={80}
            dataKey="pnl"
            nameKey="code"
            paddingAngle={2}
          >
            {chartData.map((_, i) => (
              <Cell key={i} fill={COLORS[i % COLORS.length]} />
            ))}
          </Pie>
          <Tooltip
            contentStyle={{
              backgroundColor: '#18181b',
              border: '1px solid rgba(255,255,255,0.1)',
              borderRadius: '8px',
              fontSize: '11px',
              color: '#e4e4e7',
            }}
            formatter={(value: number) => [formatCurrency(value), 'P&L']}
          />
          <Legend
            wrapperStyle={{ fontSize: '10px', color: '#a1a1aa' }}
          />
        </RePieChart>
      </ResponsiveContainer>
    </div>
  );
};

// ═══════════════════════════════════════════
// 子组件: 订单质量面板
// ═══════════════════════════════════════════

const OrderQualityPanel: React.FC<{ data: OrderQuality | null }> = ({ data }) => {
  if (!data) return null;

  const barSegments = [
    { label: '已成交', count: data.filledOrders, pct: data.fillRate * 100, color: 'bg-emerald-500' },
    { label: '部分成交', count: data.partialOrders, pct: data.totalOrders ? (data.partialOrders / data.totalOrders * 100) : 0, color: 'bg-amber-500' },
    { label: '已撤单', count: data.cancelledOrders, pct: data.totalOrders ? (data.cancelledOrders / data.totalOrders * 100) : 0, color: 'bg-rose-500' },
  ];

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <Target className="h-3.5 w-3.5 text-amber-400" />
        订单质量
      </h3>

      {/* 订单状态条 */}
      <div className="flex h-5 rounded-full overflow-hidden mb-3">
        {barSegments.map((seg, i) =>
          seg.count > 0 ? (
            <div
              key={i}
              className={`${seg.color} flex items-center justify-center`}
              style={{ width: `${Math.max(seg.pct, 2)}%` }}
            />
          ) : null
        )}
      </div>

      {/* 统计数字 */}
      <div className="grid grid-cols-2 gap-2">
        <div className="text-center p-2 rounded bg-zinc-900/50">
          <div className="text-[10px] text-zinc-500">总订单</div>
          <div className="text-sm font-bold text-zinc-200 font-mono">{formatNumber(data.totalOrders)}</div>
        </div>
        <div className="text-center p-2 rounded bg-zinc-900/50">
          <div className="text-[10px] text-zinc-500">成交率</div>
          <div className="text-sm font-bold text-emerald-400 font-mono">{formatPct(data.fillRate)}</div>
        </div>
        <div className="text-center p-2 rounded bg-zinc-900/50">
          <div className="text-[10px] text-zinc-500">已成交</div>
          <div className="text-sm font-bold text-emerald-400 font-mono">{data.filledOrders}</div>
        </div>
        <div className="text-center p-2 rounded bg-zinc-900/50">
          <div className="text-[10px] text-zinc-500">平均成交比</div>
          <div className="text-sm font-bold text-zinc-200 font-mono">{formatPct(data.avgFillPct)}</div>
        </div>
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// 子组件: 成交记录表格
// ═══════════════════════════════════════════

const TradeTable: React.FC<{
  trades: TradeRecord[];
  totalCount: number;
  offset: number;
  onPageChange: (offset: number) => void;
}> = ({ trades, totalCount, offset, onPageChange }) => {
  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  if (!trades.length) {
    return (
      <div className="glass-panel p-6">
        <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
          <List className="h-3.5 w-3.5 text-emerald-400" />
          成交记录
        </h3>
        <div className="text-center text-zinc-500 text-sm py-8">暂无成交记录</div>
      </div>
    );
  }

  return (
    <div className="glass-panel p-4">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2">
          <List className="h-3.5 w-3.5 text-emerald-400" />
          成交记录
          <span className="text-[10px] text-zinc-500 font-normal ml-1">({totalCount} 笔)</span>
        </h3>
        <div className="flex items-center gap-1">
          <button
            onClick={() => onPageChange(Math.max(0, offset - PAGE_SIZE))}
            disabled={offset === 0}
            className="p-1 rounded hover:bg-white/5 disabled:opacity-30 text-zinc-400"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <span className="text-[10px] text-zinc-500 font-mono px-1">
            {currentPage}/{totalPages}
          </span>
          <button
            onClick={() => onPageChange(offset + PAGE_SIZE)}
            disabled={offset + PAGE_SIZE >= totalCount}
            className="p-1 rounded hover:bg-white/5 disabled:opacity-30 text-zinc-400"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-[11px]">
          <thead>
            <tr className="text-zinc-500 border-b border-white/5">
              <th className="text-left py-2 px-2 font-normal">标的</th>
              <th className="text-left py-2 px-2 font-normal">方向</th>
              <th className="text-right py-2 px-2 font-normal">开仓价</th>
              <th className="text-right py-2 px-2 font-normal">平仓价</th>
              <th className="text-right py-2 px-2 font-normal">P&L</th>
              <th className="text-right py-2 px-2 font-normal">收益率</th>
              <th className="text-right py-2 px-2 font-normal">持仓</th>
              <th className="text-right py-2 px-2 font-normal">开仓时间</th>
            </tr>
          </thead>
          <tbody>
            {trades.map((t, i) => (
              <tr
                key={`${t.openTime}-${i}`}
                className="border-b border-white/[0.02] hover:bg-white/[0.02] transition-colors"
              >
                <td className="py-2 px-2 font-mono text-zinc-300">{t.code}</td>
                <td className="py-2 px-2">
                  <span className={`inline-flex items-center gap-1 font-mono font-bold ${
                    t.direction === 'LONG' ? 'text-emerald-400' : 'text-rose-400'
                  }`}>
                    {t.direction === 'LONG'
                      ? <ArrowUpRight className="h-3 w-3" />
                      : <ArrowDownRight className="h-3 w-3" />
                    }
                    {t.direction === 'LONG' ? '做多' : '做空'}
                  </span>
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-400">
                  ${t.openPrice?.toFixed(2) ?? '-'}
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-400">
                  ${t.closePrice?.toFixed(2) ?? '-'}
                </td>
                <td className={`py-2 px-2 text-right font-mono font-bold ${
                  (t.pnl ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}>
                  {formatCurrency(t.pnl)}
                </td>
                <td className={`py-2 px-2 text-right font-mono ${
                  (t.pnlPct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}>
                  {t.pnlPct != null ? `${t.pnlPct >= 0 ? '+' : ''}${t.pnlPct.toFixed(1)}%` : '-'}
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-500">
                  {t.holdingMinutes != null ? `${t.holdingMinutes}分` : '-'}
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-500 text-[10px]">
                  {t.openTime?.slice(5, 16)}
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

const AnalyticsPage: React.FC = () => {
  const today = new Date().toISOString().slice(0, 10);
  const thirtyDaysAgo = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10);

  const [dateStart, setDateStart] = useState(thirtyDaysAgo);
  const [dateEnd, setDateEnd] = useState(today);
  const [codeFilter, setCodeFilter] = useState('');

  const [summary, setSummary] = useState<PnlSummary | null>(null);
  const [timeseries, setTimeseries] = useState<PnlPoint[]>([]);
  const [trades, setTrades] = useState<TradeRecord[]>([]);
  const [tradeCount, setTradeCount] = useState(0);
  const [tradeOffset, setTradeOffset] = useState(0);
  const [orderQuality, setOrderQuality] = useState<OrderQuality | null>(null);
  const [tickerPnl, setTickerPnl] = useState<TickerPnl[]>([]);

  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    setLoading(true);
    const params = {
      start: dateStart || undefined,
      end: dateEnd || undefined,
      code: codeFilter || undefined,
    };

    try {
      const [summaryData, tsData, tickerData, oqData] = await Promise.all([
        api.fetchPnlSummary(params),
        api.fetchPnlTimeseries({ ...params, granularity: 'daily' }),
        api.fetchPnlByTicker(params),
        api.fetchOrderQuality({ start: dateStart, end: dateEnd }),
      ]);
      setSummary(summaryData);
      setTimeseries(tsData.points);
      setTickerPnl(tickerData.breakdown);
      setOrderQuality(oqData);
    } catch (err) {
      console.error('Failed to load analytics:', err);
    }

    setLoading(false);
  }, [dateStart, dateEnd, codeFilter]);

  const loadTrades = useCallback(async () => {
    try {
      const data = await api.fetchTrades({
        start: dateStart || undefined,
        end: dateEnd || undefined,
        code: codeFilter || undefined,
        limit: PAGE_SIZE,
        offset: tradeOffset,
      });
      setTrades(data.trades);
      setTradeCount(data.totalCount);
    } catch (err) {
      console.error('Failed to load trades:', err);
    }
  }, [dateStart, dateEnd, codeFilter, tradeOffset]);

  useEffect(() => { loadData(); }, [loadData]);
  useEffect(() => { loadTrades(); }, [loadTrades]);

  // ═══ Render ═══

  if (loading && !summary) {
    return (
      <div className="h-full flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <Activity className="h-8 w-8 text-emerald-400 animate-pulse" />
          <span className="text-sm text-zinc-500">加载交易数据...</span>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-4 space-y-4">
      {/* ── Header: 标题 + 日期选择器 ── */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <BarChart3 className="h-5 w-5 text-emerald-400" />
          <h1 className="text-sm font-bold text-zinc-200">交易绩效分析</h1>
        </div>

        <div className="flex items-center gap-2">
          <input
            type="text"
            value={codeFilter}
            onChange={(e) => setCodeFilter(e.target.value)}
            placeholder="标的代码..."
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                       focus:outline-none focus:border-emerald-500/50 w-28"
          />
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
          <span className="text-zinc-600 text-xs">→</span>
          <input
            type="date"
            value={dateEnd}
            onChange={(e) => setDateEnd(e.target.value)}
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                       focus:outline-none focus:border-emerald-500/50 w-32"
          />

          <button
            onClick={loadData}
            className="ml-2 px-3 py-1 rounded bg-emerald-500/10 border border-emerald-500/20
                       text-[11px] text-emerald-400 font-bold hover:bg-emerald-500/20 transition-colors"
          >
            查询
          </button>
        </div>
      </div>

      {/* ── 统计卡片行 ── */}
      <div className="grid grid-cols-5 gap-3">
        <StatCard
          label="累计 P&L"
          value={formatCurrency(summary?.totalPnl)}
          sub={`${summary?.totalTrades ?? 0} 笔交易`}
          icon={<DollarSign className="h-5 w-5" />}
          accent={(summary?.totalPnl ?? 0) >= 0 ? 'emerald' : 'rose'}
        />
        <StatCard
          label="胜率"
          value={formatPct(summary?.winRate)}
          sub={`${summary?.winningTrades ?? 0}W / ${summary?.losingTrades ?? 0}L`}
          icon={<TrendingUp className="h-5 w-5" />}
          accent="emerald"
        />
        <StatCard
          label="盈亏比"
          value={summary?.profitFactor != null ? summary.profitFactor.toFixed(2) : '-'}
          sub={`均盈 $${summary?.avgWin?.toFixed(0) ?? '-'} / 均亏 $${Math.abs(summary?.avgLoss ?? 0).toFixed(0)}`}
          icon={<Percent className="h-5 w-5" />}
          accent={summary?.profitFactor != null && summary.profitFactor >= 1.5 ? 'emerald' : 'amber'}
        />
        <StatCard
          label="最大回撤"
          value={formatCurrency(summary?.maxDrawdown)}
          icon={<TrendingDown className="h-5 w-5" />}
          accent="rose"
        />
        <StatCard
          label="夏普比率"
          value={summary?.sharpeRatio != null ? summary.sharpeRatio.toFixed(2) : '-'}
          icon={<Activity className="h-5 w-5" />}
          accent="blue"
        />
      </div>

      {/* ── P&L 曲线 ── */}
      <PnlChart data={timeseries} />

      {/* ── 成交记录表格 ── */}
      <TradeTable
        trades={trades}
        totalCount={tradeCount}
        offset={tradeOffset}
        onPageChange={setTradeOffset}
      />

      {/* ── 底部行: 饼图 + 订单质量 ── */}
      <div className="grid grid-cols-2 gap-4">
        <TickerPieChart data={tickerPnl} />
        <OrderQualityPanel data={orderQuality} />
      </div>
    </div>
  );
};

export default AnalyticsPage;
