import React from 'react';
import { MicroMetricsPayload } from '../hooks/useWebSocket';
import { ShieldAlert, TrendingUp, Zap, HelpCircle } from 'lucide-react';

interface MicroMetricsProps {
  metrics: MicroMetricsPayload | null;
}

export const MicroMetrics: React.FC<MicroMetricsProps> = ({ metrics }) => {
  const getStyleForPercentile = (q: number, isVpin = false) => {
    // VPIN only represents danger at high values (informed order flow eating liquidity)
    if (isVpin) {
      if (q >= 0.90) return { border: 'border-rose-500/40 shadow-[0_0_15px_rgba(239,68,68,0.2)] bg-rose-950/10', text: 'text-rose-400', label: '极度毒性(机构抢跑吃单)' };
      if (q >= 0.70) return { border: 'border-amber-500/40 shadow-[0_0_15px_rgba(245,158,11,0.2)] bg-amber-950/10', text: 'text-amber-400', label: '高度毒性(大单拆单博弈)' };
      return { border: 'border-emerald-500/30 shadow-[0_0_15px_rgba(16,185,129,0.1)] bg-emerald-950/10', text: 'text-emerald-400', label: '安全常态(散户博弈)' };
    }

    // OFI/OBI: Extreme values in both directions represent alerts (heavy institutional sweep/cancel)
    if (q >= 0.90) return { border: 'border-rose-500/40 shadow-[0_0_15px_rgba(239,68,68,0.2)] bg-rose-950/10', text: 'text-rose-400', label: '向上买盘突破极值' };
    if (q <= 0.10) return { border: 'border-rose-500/40 shadow-[0_0_15px_rgba(239,68,68,0.2)] bg-rose-950/10', text: 'text-rose-400', label: '向下空单砸盘极值' };
    if (q >= 0.70) return { border: 'border-amber-500/40 shadow-[0_0_15px_rgba(245,158,11,0.2)] bg-amber-950/10', text: 'text-amber-400', label: '机构扫货蓄势' };
    if (q <= 0.30) return { border: 'border-amber-500/40 shadow-[0_0_15px_rgba(245,158,11,0.2)] bg-amber-950/10', text: 'text-amber-400', label: '机构抛压加重' };
    
    return { border: 'border-emerald-500/30 shadow-[0_0_15px_rgba(16,185,129,0.1)] bg-emerald-950/10', text: 'text-emerald-400', label: '多空均衡震荡' };
  };

  const getMetricIcon = (title: string, colorClass: string) => {
    switch (title) {
      case 'OFI':
        return <Zap className={`h-4 w-4 ${colorClass}`} />;
      case 'OBI':
        return <TrendingUp className={`h-4 w-4 ${colorClass}`} />;
      case 'VPIN':
        return <ShieldAlert className={`h-4 w-4 ${colorClass}`} />;
      default:
        return <HelpCircle className={`h-4 w-4 ${colorClass}`} />;
    }
  };

  const renderCard = (title: string, fullTitle: string, value: number, percentile: number, isVpin = false) => {
    const config = getStyleForPercentile(percentile, isVpin);
    const percentage = (percentile * 100).toFixed(1);
    
    return (
      <div className={`flex-1 bg-zinc-950/45 border p-4 rounded-xl backdrop-blur-md flex flex-col justify-between transition-all duration-500 hover:scale-[1.01] ${config.border}`}>
        <div className="flex justify-between items-start gap-1">
          <div className="flex items-center gap-1.5">
            {getMetricIcon(title, config.text)}
            <span className="text-zinc-300 text-sm font-bold font-outfit">{title}</span>
          </div>
          <span className={`text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full border bg-zinc-900/60 transition-all duration-300 border-white/5 ${config.text}`}>
            {config.label}
          </span>
        </div>
        
        <div className="my-3.5 flex items-baseline gap-1.5">
          <span className="text-2xl font-black font-mono text-zinc-100 tracking-tight">{value.toFixed(2)}</span>
          <span className="text-zinc-500 text-[11px] font-mono font-semibold">abs</span>
        </div>

        {/* 30-day Rolling Percentile Tracker */}
        <div className="flex flex-col gap-1.5 font-mono text-[11px]">
          <div className="flex justify-between text-zinc-400">
            <span className="text-zinc-500 text-[10px]">{fullTitle}</span>
            <span className={`font-bold ${config.text}`}>{percentage}%</span>
          </div>
          <div className="h-1.5 w-full bg-zinc-900 rounded-full overflow-hidden relative border border-white/5">
            <div 
              className={`h-full rounded-full transition-all duration-500 ease-out ${
                percentile >= 0.9 || percentile <= 0.1 
                  ? 'bg-rose-500 shadow-[0_0_8px_rgba(239,68,68,0.5)]' 
                  : percentile >= 0.7 || percentile <= 0.3 
                    ? 'bg-amber-500 shadow-[0_0_8px_rgba(245,158,11,0.5)]' 
                    : 'bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.5)]'
              }`}
              style={{ width: `${percentile * 100}%` }}
            />
          </div>
        </div>
      </div>
    );
  };

  if (!metrics) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 h-[135px]">
        {[1, 2, 3].map(i => (
          <div key={i} className="bg-zinc-950/20 backdrop-blur-md rounded-xl border border-white/5 animate-pulse flex flex-col justify-between p-4">
            <div className="flex justify-between items-center">
              <div className="h-4 bg-zinc-800 rounded w-16" />
              <div className="h-4 bg-zinc-800 rounded-full w-24" />
            </div>
            <div className="h-7 bg-zinc-800 rounded w-20 my-2" />
            <div className="space-y-1">
              <div className="h-2 bg-zinc-800 rounded w-full" />
              <div className="h-1.5 bg-zinc-800 rounded w-full" />
            </div>
          </div>
        ))}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
      {renderCard('OFI', '订单挂单流不平衡度', metrics.ofi, metrics.ofiPercentile)}
      {renderCard('OBI', '盘口委比不平衡度', metrics.obi, metrics.obiPercentile)}
      {renderCard('VPIN', '知情交易者成交毒性', metrics.vpin, metrics.vpinPercentile, true)}
    </div>
  );
};
