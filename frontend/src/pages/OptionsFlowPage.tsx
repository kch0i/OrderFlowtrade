import React, { useState, useEffect, useCallback } from 'react';
import {
  Zap, Activity, TrendingUp,
  Calendar, AlertTriangle, BarChart3, Loader2,
} from 'lucide-react';
import * as api from '../api/options_flow';
import type {
  UnusualOptionItem, IvRankPoint, VolumeSpikeItem,
} from '../types/options_flow';

// ═══════════════════════════════════════════
// 常量
// ═══════════════════════════════════════════

const formatPct = (v: number | null | undefined): string => {
  if (v == null) return '-';
  const pct = v * 100;
  const sign = pct >= 0 ? '+' : '';
  return `${sign}${pct.toFixed(1)}%`;
};

const formatIv = (v: number | null | undefined): string => {
  if (v == null) return '-';
  return `${(v * 100).toFixed(1)}%`;
};

const formatStrike = (v: number): string => {
  return `$${v.toFixed(1)}`;
};

const formatPrice = (v: number | null | undefined): string => {
  if (v == null) return '-';
  return `$${v.toFixed(2)}`;
};

// ═══════════════════════════════════════════
// 颜色标记工具
// ═══════════════════════════════════════════

const ivChangeColor = (pct: number): string => {
  if (pct > 0.30) return 'text-rose-400';
  if (pct > 0.15) return 'text-amber-400';
  return 'text-emerald-400';
};

const oiChangeColor = (pct: number): string => {
  if (pct > 0.30) return 'text-rose-400';
  if (pct > 0.15) return 'text-amber-400';
  return 'text-emerald-400';
};

const ivRankColor = (rank: number): { bg: string; text: string } => {
  if (rank >= 80) return { bg: 'bg-rose-900/70 border-rose-500/40', text: 'text-rose-300' };
  if (rank >= 50) return { bg: 'bg-amber-900/50 border-amber-500/30', text: 'text-amber-300' };
  return { bg: 'bg-emerald-900/30 border-emerald-500/20', text: 'text-emerald-300' };
};

// ═══════════════════════════════════════════
// 子组件: IV 异常飙升表格
// ═══════════════════════════════════════════

const IvSpikeTable: React.FC<{ items: UnusualOptionItem[] }> = ({ items }) => {
  const ivUnusual = items.filter((i) => i.ivUnusual);
  if (!ivUnusual.length) {
    return (
      <div className="glass-panel p-4">
        <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
          <Zap className="h-3.5 w-3.5 text-rose-400" />
          IV 异常飙升
        </h3>
        <div className="text-center text-zinc-500 text-xs py-8">暂无 IV 异动数据</div>
      </div>
    );
  }

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <Zap className="h-3.5 w-3.5 text-rose-400" />
        IV 异常飙升
        <span className="text-[10px] text-zinc-500 font-normal ml-1">({ivUnusual.length})</span>
      </h3>
      <div className="overflow-x-auto max-h-[340px] overflow-y-auto scrollbar-thin">
        <table className="w-full text-[11px]">
          <thead className="sticky top-0 bg-[#0a0f1a]/95">
            <tr className="text-zinc-500 border-b border-white/5">
              <th className="text-left py-2 px-2 font-normal">合约</th>
              <th className="text-center py-2 px-2 font-normal">类型</th>
              <th className="text-right py-2 px-2 font-normal">IV 当前</th>
              <th className="text-right py-2 px-2 font-normal">IV 前日</th>
              <th className="text-right py-2 px-2 font-normal">IV 变化</th>
              <th className="text-right py-2 px-2 font-normal">最新价</th>
            </tr>
          </thead>
          <tbody>
            {ivUnusual.map((r, i) => (
              <tr
                key={`${r.code}-${i}`}
                className="border-b border-white/[0.02] hover:bg-white/[0.02] transition-colors"
              >
                <td className="py-2 px-2 font-mono text-zinc-300 text-[10px]">
                  <div>{r.strike != null ? formatStrike(r.strike) : r.code}</div>
                  <div className="text-zinc-600 text-[9px]">{r.expiry}</div>
                </td>
                <td className="py-2 px-2 text-center">
                  <span
                    className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-bold font-mono ${
                      r.type === 'CALL'
                        ? 'text-emerald-400 bg-emerald-500/10'
                        : 'text-rose-400 bg-rose-500/10'
                    }`}
                  >
                    {r.type === 'CALL' ? 'CALL' : 'PUT'}
                  </span>
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-300">
                  {formatIv(r.currentIv)}
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-500">
                  {formatIv(r.prevIv)}
                </td>
                <td className={`py-2 px-2 text-right font-mono font-bold ${ivChangeColor(r.ivChangePct)}`}>
                  {formatPct(r.ivChangePct)}
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-400">
                  {formatPrice(r.lastPrice)}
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
// 子组件: OI 大幅变化表格
// ═══════════════════════════════════════════

const OiChangeTable: React.FC<{ items: UnusualOptionItem[] }> = ({ items }) => {
  const oiUnusual = items.filter((i) => i.oiUnusual);
  if (!oiUnusual.length) {
    return (
      <div className="glass-panel p-4">
        <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
          <TrendingUp className="h-3.5 w-3.5 text-amber-400" />
          OI 大幅变化
        </h3>
        <div className="text-center text-zinc-500 text-xs py-8">暂无 OI 异动数据</div>
      </div>
    );
  }

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <TrendingUp className="h-3.5 w-3.5 text-amber-400" />
        OI 大幅变化
        <span className="text-[10px] text-zinc-500 font-normal ml-1">({oiUnusual.length})</span>
      </h3>
      <div className="overflow-x-auto max-h-[340px] overflow-y-auto scrollbar-thin">
        <table className="w-full text-[11px]">
          <thead className="sticky top-0 bg-[#0a0f1a]/95">
            <tr className="text-zinc-500 border-b border-white/5">
              <th className="text-left py-2 px-2 font-normal">合约</th>
              <th className="text-center py-2 px-2 font-normal">类型</th>
              <th className="text-right py-2 px-2 font-normal">OI 当前</th>
              <th className="text-right py-2 px-2 font-normal">OI 前日</th>
              <th className="text-right py-2 px-2 font-normal">OI 变化</th>
            </tr>
          </thead>
          <tbody>
            {oiUnusual.map((r, i) => (
              <tr
                key={`${r.code}-${i}`}
                className="border-b border-white/[0.02] hover:bg-white/[0.02] transition-colors"
              >
                <td className="py-2 px-2 font-mono text-zinc-300 text-[10px]">
                  <div>{r.strike != null ? formatStrike(r.strike) : r.code}</div>
                  <div className="text-zinc-600 text-[9px]">{r.expiry}</div>
                </td>
                <td className="py-2 px-2 text-center">
                  <span
                    className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-bold font-mono ${
                      r.type === 'CALL'
                        ? 'text-emerald-400 bg-emerald-500/10'
                        : 'text-rose-400 bg-rose-500/10'
                    }`}
                  >
                    {r.type === 'CALL' ? 'CALL' : 'PUT'}
                  </span>
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-300">
                  {r.currentOi.toLocaleString()}
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-500">
                  {r.prevOi.toLocaleString()}
                </td>
                <td className={`py-2 px-2 text-right font-mono font-bold ${oiChangeColor(r.oiChangePct)}`}>
                  {formatPct(r.oiChangePct)}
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
// 子组件: IV Rank 热度图
// ═══════════════════════════════════════════

const IvRankHeatmap: React.FC<{ points: IvRankPoint[] }> = ({ points }) => {
  if (!points.length) {
    return (
      <div className="glass-panel p-6 flex items-center justify-center text-zinc-500 text-xs min-h-[280px]">
        暂无 IV Rank 数据
      </div>
    );
  }

  // 提取所有唯一的 expiry 和 strike
  const expirySet = new Set<string>();
  const strikeSet = new Set<number>();
  for (const p of points) {
    expirySet.add(p.expiry);
    strikeSet.add(p.strike);
  }

  const expiries = Array.from(expirySet).sort();
  const strikes = Array.from(strikeSet).sort((a, b) => a - b);

  // 构建查找表: key = "expiry|strike|type"
  const lookup = new Map<string, IvRankPoint>();
  for (const p of points) {
    lookup.set(`${p.expiry}|${p.strike}|${p.type}`, p);
  }

  // 只展示前 12 个 expiry 和前 20 个 strike，避免无限大
  const maxExp = expiries.slice(0, 12);
  const maxStrikes = strikes.slice(0, 20);

  const cellSize = 36;

  return (
    <div className="glass-panel p-4">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2">
          <BarChart3 className="h-3.5 w-3.5 text-blue-400" />
          IV Rank 热度图
        </h3>
        <div className="flex items-center gap-2 text-[10px]">
          <span className="text-zinc-500">IV Rank:</span>
          <span className="flex items-center gap-1">
            <span className="inline-block w-2.5 h-2.5 rounded-sm bg-emerald-900/60 border border-emerald-500/30" />
            <span className="text-emerald-400">低</span>
          </span>
          <span className="flex items-center gap-1">
            <span className="inline-block w-2.5 h-2.5 rounded-sm bg-amber-900/50 border border-amber-500/30" />
            <span className="text-amber-400">中</span>
          </span>
          <span className="flex items-center gap-1">
            <span className="inline-block w-2.5 h-2.5 rounded-sm bg-rose-900/70 border border-rose-500/40" />
            <span className="text-rose-400">高</span>
          </span>
        </div>
      </div>

      {/* CALL 热力图 */}
      <div className="mb-4">
        <div className="text-[10px] font-bold text-emerald-400 mb-1.5">CALL IV Rank</div>
        <div className="overflow-x-auto scrollbar-thin">
          <div className="inline-block min-w-full">
            {/* 表头: Strike */}
            <div className="flex" style={{ marginLeft: '80px' }}>
              {maxStrikes.map((s) => (
                <div
                  key={s}
                  className="text-[9px] text-zinc-500 font-mono text-center"
                  style={{ width: cellSize, flexShrink: 0 }}
                >
                  {s.toFixed(0)}
                </div>
              ))}
            </div>
            {/* 行 */}
            {maxExp.map((exp) => (
              <div key={exp} className="flex items-center" style={{ height: cellSize }}>
                <div
                  className="text-[9px] text-zinc-400 font-mono text-right pr-2 flex-shrink-0"
                  style={{ width: 80 }}
                >
                  {exp.slice(5)}
                </div>
                {maxStrikes.map((s) => {
                  const pt = lookup.get(`${exp}|${s}|CALL`);
                  const rank = pt?.ivRank ?? 0;
                  const colors = ivRankColor(rank);
                  const hasData = pt != null;
                  return (
                    <div
                      key={`${exp}-${s}-C`}
                      className={`flex items-center justify-center text-[8px] font-mono border border-white/[0.02] ${colors.bg}`}
                      style={{ width: cellSize, height: cellSize, flexShrink: 0 }}
                      title={hasData ? `${s.toFixed(1)} / ${exp}: IV Rank ${rank.toFixed(0)}%, IV ${(pt.currentIv * 100).toFixed(1)}%` : '无数据'}
                    >
                      {hasData ? rank.toFixed(0) : ''}
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* PUT 热力图 */}
      <div>
        <div className="text-[10px] font-bold text-rose-400 mb-1.5">PUT IV Rank</div>
        <div className="overflow-x-auto scrollbar-thin">
          <div className="inline-block min-w-full">
            {/* 表头: Strike */}
            <div className="flex" style={{ marginLeft: '80px' }}>
              {maxStrikes.map((s) => (
                <div
                  key={s}
                  className="text-[9px] text-zinc-500 font-mono text-center"
                  style={{ width: cellSize, flexShrink: 0 }}
                >
                  {s.toFixed(0)}
                </div>
              ))}
            </div>
            {maxExp.map((exp) => (
              <div key={exp} className="flex items-center" style={{ height: cellSize }}>
                <div
                  className="text-[9px] text-zinc-400 font-mono text-right pr-2 flex-shrink-0"
                  style={{ width: 80 }}
                >
                  {exp.slice(5)}
                </div>
                {maxStrikes.map((s) => {
                  const pt = lookup.get(`${exp}|${s}|PUT`);
                  const rank = pt?.ivRank ?? 0;
                  const colors = ivRankColor(rank);
                  const hasData = pt != null;
                  return (
                    <div
                      key={`${exp}-${s}-P`}
                      className={`flex items-center justify-center text-[8px] font-mono border border-white/[0.02] ${colors.bg}`}
                      style={{ width: cellSize, height: cellSize, flexShrink: 0 }}
                      title={hasData ? `${s.toFixed(1)} / ${exp}: IV Rank ${rank.toFixed(0)}%, IV ${(pt.currentIv * 100).toFixed(1)}%` : '无数据'}
                    >
                      {hasData ? rank.toFixed(0) : ''}
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// 子组件: 成交量异动表格
// ═══════════════════════════════════════════

const VolumeSpikeTable: React.FC<{ items: VolumeSpikeItem[] }> = ({ items }) => {
  if (!items.length) {
    return (
      <div className="glass-panel p-4">
        <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
          <Activity className="h-3.5 w-3.5 text-blue-400" />
          成交量异动
        </h3>
        <div className="text-center text-zinc-500 text-xs py-8">暂无成交量异动数据</div>
      </div>
    );
  }

  const volColor = (ratio: number): string => {
    if (ratio >= 5) return 'text-rose-400';
    if (ratio >= 3) return 'text-amber-400';
    return 'text-emerald-400';
  };

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <Activity className="h-3.5 w-3.5 text-blue-400" />
        成交量异动
        <span className="text-[10px] text-zinc-500 font-normal ml-1">({items.length})</span>
      </h3>
      <div className="overflow-x-auto max-h-[340px] overflow-y-auto scrollbar-thin">
        <table className="w-full text-[11px]">
          <thead className="sticky top-0 bg-[#0a0f1a]/95">
            <tr className="text-zinc-500 border-b border-white/5">
              <th className="text-left py-2 px-2 font-normal">合约</th>
              <th className="text-center py-2 px-2 font-normal">类型</th>
              <th className="text-right py-2 px-2 font-normal">当前量</th>
              <th className="text-right py-2 px-2 font-normal">均量</th>
              <th className="text-right py-2 px-2 font-normal">量比</th>
              <th className="text-right py-2 px-2 font-normal">最新价</th>
              <th className="text-right py-2 px-2 font-normal">OI</th>
            </tr>
          </thead>
          <tbody>
            {items.map((r, i) => (
              <tr
                key={`${r.code}-${i}`}
                className="border-b border-white/[0.02] hover:bg-white/[0.02] transition-colors"
              >
                <td className="py-2 px-2 font-mono text-zinc-300 text-[10px]">
                  <div>{formatStrike(r.strike)}</div>
                  <div className="text-zinc-600 text-[9px]">{r.expiry}</div>
                </td>
                <td className="py-2 px-2 text-center">
                  <span
                    className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-bold font-mono ${
                      r.type === 'CALL'
                        ? 'text-emerald-400 bg-emerald-500/10'
                        : 'text-rose-400 bg-rose-500/10'
                    }`}
                  >
                    {r.type === 'CALL' ? 'CALL' : 'PUT'}
                  </span>
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-300">
                  {r.currentVolume.toLocaleString()}
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-500">
                  {r.avgVolume.toLocaleString()}
                </td>
                <td className={`py-2 px-2 text-right font-mono font-bold ${volColor(r.volumeRatio)}`}>
                  {r.volumeRatio.toFixed(1)}x
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-400">
                  {formatPrice(r.lastPrice)}
                </td>
                <td className="py-2 px-2 text-right font-mono text-zinc-500">
                  {r.openInterest.toLocaleString()}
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

const OptionsFlowPage: React.FC = () => {
  const [date, setDate] = useState('');
  const [tickerFilter, setTickerFilter] = useState('US.QQQ');
  const [minIvChange, setMinIvChange] = useState(0.1);
  const [minOiChange, setMinOiChange] = useState(0.2);
  const [ivRankDays, setIvRankDays] = useState(30);

  const [unusual, setUnusual] = useState<UnusualOptionItem[]>([]);
  const [ivRankPoints, setIvRankPoints] = useState<IvRankPoint[]>([]);
  const [volumeSpikes, setVolumeSpikes] = useState<VolumeSpikeItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeDate, setActiveDate] = useState<string | null>(null);

  const effectiveDate = date || undefined;

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [unusualRes, ivRankRes, volumeRes] = await Promise.all([
        api.fetchUnusualActivity({
          date: effectiveDate,
          min_iv_change: minIvChange,
          min_oi_change: minOiChange,
          limit: 100,
        }),
        api.fetchIvRank({
          ticker_prefix: tickerFilter || undefined,
          days: ivRankDays,
        }),
        api.fetchVolumeSpike({
          date: effectiveDate,
          min_volume_ratio: 2.0,
          limit: 50,
        }),
      ]);
      setUnusual(unusualRes.unusual);
      setActiveDate(unusualRes.date);
      setIvRankPoints(ivRankRes.points);
      setVolumeSpikes(volumeRes.spikes);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setError(msg);
      console.error('Options flow load failed:', err);
    }
    setLoading(false);
  }, [effectiveDate, minIvChange, minOiChange, tickerFilter, ivRankDays]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // ═══ Render ═══

  if (loading && !unusual.length) {
    return (
      <div className="h-full flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <Loader2 className="h-8 w-8 text-emerald-400 animate-spin" />
          <span className="text-sm text-zinc-500">加载期权异动数据...</span>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-4 space-y-4">
      {/* ── Header: 标题 + 筛选器 ── */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <AlertTriangle className="h-5 w-5 text-rose-400" />
          <h1 className="text-sm font-bold text-zinc-200">期权异动监控</h1>
          {activeDate && (
            <span className="text-[10px] text-zinc-500 font-mono">
              分析日: {activeDate}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <input
            type="text"
            value={tickerFilter}
            onChange={(e) => setTickerFilter(e.target.value)}
            placeholder="标的前缀..."
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                       focus:outline-none focus:border-emerald-500/50 w-28"
          />
          <div className="flex items-center gap-1.5">
            <Calendar className="h-3 w-3 text-zinc-500" />
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                         focus:outline-none focus:border-emerald-500/50 w-32"
            />
          </div>
          <button
            onClick={loadData}
            className="px-3 py-1 rounded bg-emerald-500/10 border border-emerald-500/20
                       text-[11px] text-emerald-400 font-bold hover:bg-emerald-500/20 transition-colors"
          >
            查询
          </button>
        </div>
      </div>

      {/* ── 筛选阈值行 ── */}
      <div className="flex items-center gap-4 text-[11px] text-zinc-500">
        <div className="flex items-center gap-1.5">
          <span>IV 变化阈值:</span>
          <input
            type="number"
            step="0.01"
            min="0"
            value={minIvChange}
            onChange={(e) => setMinIvChange(parseFloat(e.target.value) || 0)}
            className="bg-zinc-900 border border-white/10 rounded px-1.5 py-0.5 w-16 text-zinc-300 font-mono
                       focus:outline-none focus:border-amber-500/50"
          />
        </div>
        <div className="flex items-center gap-1.5">
          <span>OI 变化阈值:</span>
          <input
            type="number"
            step="0.01"
            min="0"
            value={minOiChange}
            onChange={(e) => setMinOiChange(parseFloat(e.target.value) || 0)}
            className="bg-zinc-900 border border-white/10 rounded px-1.5 py-0.5 w-16 text-zinc-300 font-mono
                       focus:outline-none focus:border-amber-500/50"
          />
        </div>
        <div className="flex items-center gap-1.5">
          <span>IV Rank 回顾天数:</span>
          <input
            type="number"
            step="1"
            min="1"
            max="90"
            value={ivRankDays}
            onChange={(e) => setIvRankDays(parseInt(e.target.value) || 30)}
            className="bg-zinc-900 border border-white/10 rounded px-1.5 py-0.5 w-14 text-zinc-300 font-mono
                       focus:outline-none focus:border-amber-500/50"
          />
        </div>
      </div>

      {/* ── 错误提示 ── */}
      {error && (
        <div className="glass-panel-glow-rose p-3 text-xs text-rose-400 flex items-center gap-2">
          <AlertTriangle className="h-3.5 w-3.5 flex-shrink-0" />
          <span>{error}</span>
          <button
            onClick={loadData}
            className="ml-auto px-2 py-0.5 rounded bg-rose-500/10 border border-rose-500/20 text-[10px] hover:bg-rose-500/20"
          >
            重试
          </button>
        </div>
      )}

      {/* ── 两列表格: IV 异常 / OI 变化 ── */}
      <div className="grid grid-cols-2 gap-4">
        <IvSpikeTable items={unusual} />
        <OiChangeTable items={unusual} />
      </div>

      {/* ── IV Rank 热度图 ── */}
      <IvRankHeatmap points={ivRankPoints} />

      {/* ── 成交量异动表格 ── */}
      <VolumeSpikeTable items={volumeSpikes} />
    </div>
  );
};

export default OptionsFlowPage;
