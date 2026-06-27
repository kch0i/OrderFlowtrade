import React from 'react';
import { TrendingUp, TrendingDown, Minus, AlertTriangle, AlertCircle, Info, Lightbulb, BarChart3 } from 'lucide-react';

export interface SignalItem {
  id: string;
  level: 'red' | 'orange' | 'yellow' | 'green';
  title: string;
  desc: string;
  timestamp: string;
}

export interface SignalPayload {
  gammaRegime: 'positive' | 'negative';
  vpin: number;
  signals: SignalItem[];
}

interface DecisionPanelProps {
  signals: SignalPayload | null;
}

const levelConfig = {
  red:    { bg: 'bg-rose-500/10', border: 'border-rose-500/20', text: 'text-rose-400', icon: AlertCircle, label: '危险' },
  orange: { bg: 'bg-amber-500/10', border: 'border-amber-500/20', text: 'text-amber-400', icon: AlertTriangle, label: '警告' },
  yellow: { bg: 'bg-yellow-500/10', border: 'border-yellow-500/20', text: 'text-yellow-400', icon: Info, label: '注意' },
  green:  { bg: 'bg-emerald-500/10', border: 'border-emerald-500/20', text: 'text-emerald-400', icon: Lightbulb, label: '机会' },
};

export const DecisionPanel: React.FC<DecisionPanelProps> = ({ signals }) => {

  // Empty state
  if (!signals || signals.signals.length === 0) {
    return (
      <div className="bg-zinc-950/40 border border-white/10 p-5 rounded-xl backdrop-blur-md flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-zinc-500" />
          <h4 className="text-zinc-300 font-bold text-sm">多因子交易信号</h4>
        </div>
        <div className="flex items-center justify-center h-20 text-[11px] text-zinc-500 font-mono">
          等待市场数据... 信号引擎每轮扫描 GEX + VPIN + OFI/OBI
        </div>
      </div>
    );
  }

  const { gammaRegime, vpin, signals: signalList } = signals;

  return (
    <div className="bg-zinc-950/40 border border-white/10 p-5 rounded-xl backdrop-blur-md flex flex-col gap-4 shadow-lg">
      {/* Header with regime + VPIN gauge */}
      <div className="flex items-center justify-between border-b border-white/5 pb-3">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-amber-400" />
          <h4 className="text-zinc-300 font-bold text-sm">多因子交易信号</h4>
        </div>
        <div className="flex items-center gap-3">
          {/* Gamma Regime indicator */}
          <div className={`flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold font-mono ${
            gammaRegime === 'positive'
              ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
              : 'bg-rose-500/10 text-rose-400 border border-rose-500/20'
          }`}>
            {gammaRegime === 'positive'
              ? <><TrendingDown className="h-3 w-3" /> 正Gamma(减震)</>
              : <><TrendingUp className="h-3 w-3" /> 负Gamma(助推)</>
            }
          </div>
          {/* VPIN gauge */}
          <div className={`flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold font-mono ${
            vpin > 0.65
              ? 'bg-rose-500/10 text-rose-400 border border-rose-500/20'
              : vpin > 0.4
                ? 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
                : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
          }`}>
            <Minus className="h-3 w-3" /> VPIN {vpin.toFixed(2)}
          </div>
        </div>
      </div>

      {/* Signal cards */}
      <div className="flex flex-col gap-2 max-h-[340px] overflow-y-auto pr-1">
        {signalList.map((signal, idx) => {
          const cfg = levelConfig[signal.level];
          const Icon = cfg.icon;
          return (
            <div
              key={`${signal.id}-${idx}`}
              className={`${cfg.bg} ${cfg.border} border rounded-lg p-3 transition-all hover:brightness-110`}
            >
              <div className="flex items-start gap-2">
                <Icon className={`h-4 w-4 ${cfg.text} mt-0.5 shrink-0`} />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <span className={`text-[11px] font-bold ${cfg.text}`}>{signal.title}</span>
                    <span className="text-[9px] text-zinc-500 font-mono ml-auto">{signal.timestamp}</span>
                  </div>
                  <p className="text-[11px] text-zinc-300 leading-relaxed">{signal.desc}</p>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
