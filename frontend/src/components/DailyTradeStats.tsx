import React, { useMemo } from 'react';
import { TickerTick } from '../hooks/useWebSocket';

interface DailyTradeStatsProps {
  ticks: TickerTick[];
}

export const DailyTradeStats: React.FC<DailyTradeStatsProps> = ({ ticks }) => {
  const stats = useMemo(() => {
    if (!ticks || ticks.length === 0) return null;

    const totalTrades = ticks.length;
    const totalVolume = ticks.reduce((sum, t) => sum + t.volume, 0);
    const buyTrades = ticks.filter(t => (t.ticker_direction || t.direction) === 'BUY');
    const sellTrades = ticks.filter(t => (t.ticker_direction || t.direction) === 'SELL');
    const buyVolume = buyTrades.reduce((sum, t) => sum + t.volume, 0);
    const sellVolume = sellTrades.reduce((sum, t) => sum + t.volume, 0);
    const avgVol = totalTrades > 0 ? totalVolume / totalTrades : 0;
    const largeTrades = ticks.filter(t => t.volume > avgVol * 3);
    const maxTrade = ticks.reduce((max, t) => t.volume > max.volume ? t : max, ticks[0]);
    const vwap = totalVolume > 0
      ? ticks.reduce((sum, t) => sum + t.price * t.volume, 0) / totalVolume
      : 0;

    return {
      totalTrades,
      totalVolume,
      buyCount: buyTrades.length,
      sellCount: sellTrades.length,
      buyVolume,
      sellVolume,
      buyRatio: totalVolume > 0 ? (buyVolume / totalVolume * 100) : 0,
      avgTradeSize: avgVol,
      largeTradeCount: largeTrades.length,
      maxTradeVol: maxTrade?.volume ?? 0,
      maxTradePrice: maxTrade?.price ?? 0,
      vwap,
    };
  }, [ticks]);

  if (!stats) {
    return (
      <div className="flex-1 flex items-center justify-center text-[12px] text-zinc-500 font-mono">
        等待成交数据...
      </div>
    );
  }

  const StatRow: React.FC<{ label: string; value: string; color?: string }> =
    ({ label, value, color = 'text-zinc-300' }) => (
      <div className="flex justify-between items-center py-0.5">
        <span className="text-[12px] text-zinc-500 font-mono">{label}</span>
        <span className={`text-[12px] font-mono font-bold ${color}`}>{value}</span>
      </div>
    );

  return (
    <div className="flex-1 flex flex-col gap-1.5 overflow-y-auto px-1">
      {/* 成交概况 */}
      <div className="bg-white/[0.02] rounded p-2">
        <div className="text-[11px] text-zinc-500 font-mono mb-1.5 border-b border-white/5 pb-1">
          成交概况
        </div>
        <StatRow label="总笔数" value={stats.totalTrades.toLocaleString()} />
        <StatRow label="总成交量" value={stats.totalVolume > 999 ? `${(stats.totalVolume / 1000).toFixed(1)}K` : stats.totalVolume.toFixed(0)} />
        <StatRow label="均价(VWAP)" value={`$${stats.vwap.toFixed(2)}`} color="text-amber-400" />
        <StatRow label="均价" value={`${stats.avgTradeSize > 999 ? `${(stats.avgTradeSize / 1000).toFixed(1)}K` : stats.avgTradeSize.toFixed(0)} 股`} />
      </div>

      {/* 买卖分布 */}
      <div className="bg-white/[0.02] rounded p-2">
        <div className="text-[11px] text-zinc-500 font-mono mb-1.5 border-b border-white/5 pb-1">
          买卖分布
        </div>
        <StatRow label="主动买" value={`${stats.buyCount}笔 / ${stats.buyVolume > 999 ? `${(stats.buyVolume / 1000).toFixed(1)}K` : stats.buyVolume.toFixed(0)}`} color="text-emerald-400" />
        <StatRow label="主动卖" value={`${stats.sellCount}笔 / ${stats.sellVolume > 999 ? `${(stats.sellVolume / 1000).toFixed(1)}K` : stats.sellVolume.toFixed(0)}`} color="text-rose-400" />

        {/* 买卖比例条 */}
        <div className="mt-1.5">
          <div className="flex justify-between text-[11px] text-zinc-500 mb-0.5">
            <span className="text-emerald-400">买 {stats.buyRatio.toFixed(0)}%</span>
            <span className="text-rose-400">卖 {(100 - stats.buyRatio).toFixed(0)}%</span>
          </div>
          <div className="h-1.5 w-full bg-zinc-800 rounded-full overflow-hidden flex">
            <div
              className="h-full bg-emerald-500/50 transition-all duration-300"
              style={{ width: `${stats.buyRatio}%` }}
            />
            <div
              className="h-full bg-rose-500/50 transition-all duration-300"
              style={{ width: `${100 - stats.buyRatio}%` }}
            />
          </div>
        </div>
      </div>

      {/* 大单 & 极值 */}
      <div className="bg-white/[0.02] rounded p-2">
        <div className="text-[11px] text-zinc-500 font-mono mb-1.5 border-b border-white/5 pb-1">
          大单 & 极值
        </div>
        <StatRow label="大单笔数" value={`${stats.largeTradeCount} 笔`} color="text-amber-400" />
        <StatRow label="最大单量" value={stats.maxTradeVol > 999 ? `${(stats.maxTradeVol / 1000).toFixed(1)}K` : stats.maxTradeVol.toFixed(0)} />
        <StatRow label="最大单成交价" value={`$${stats.maxTradePrice.toFixed(2)}`} />
      </div>
    </div>
  );
};
