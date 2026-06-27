import React from 'react';
import {
  Zap, Activity, Minus, CheckCircle, XCircle, ArrowUp, ArrowDown
} from 'lucide-react';

// ── Types ──

export interface FeatureMatrix {
  timestamp: string;
  spot: { price: number };
  gex: {
    regime: 'positive' | 'negative';
    flip_level: number;
    flip_distance_pct: number;
    net_gex_m: number;
    strongest_support: number;
    strongest_resistance: number;
    spot_near_wall: boolean;
    wall_type: 'support' | 'resistance' | null;
  };
  microstructure: {
    ofi: number;
    ofi_percentile: number;
    ofi_trend: 'rising' | 'falling' | 'stable';
    obi: number;
    obi_percentile: number;
    vpin: number;
    vpin_percentile: number;
    vpin_trend: 'rising' | 'falling' | 'stable';
    cvd: number;
    cvd_trend: 'accumulating_long' | 'distributing' | 'neutral';
  };
}

export interface StrategyRecommendation {
  rule_id: string;
  rule_name: string;
  direction: 'long' | 'short' | 'neutral';
  confidence: number;
  instrument: string;
  strike_guidance: string;
  strike_price: number;
  expiry: string;
  size: string;
  reasoning: string;
  conditions_met: string[];
  ai_approved?: boolean;
  ai_feedback?: string;
}

export interface StrategyPayload {
  matrix: FeatureMatrix;
  recommendations: StrategyRecommendation[];
}

// ── Helpers ──

const pct = (v: number) => `${(v * 100).toFixed(0)}%`;
const trendIcon = (t: string, cls: string) => {
  if (t === 'rising' || t === 'accumulating_long') return <ArrowUp className={`h-3 w-3 ${cls || 'text-emerald-400'}`} />;
  if (t === 'falling' || t === 'distributing') return <ArrowDown className={`h-3 w-3 ${cls || 'text-rose-400'}`} />;
  return <Minus className={`h-3 w-3 ${cls || 'text-zinc-500'}`} />;
};

const dirConfig = {
  long:  { bg: 'bg-emerald-500/10', border: 'border-emerald-500/20', text: 'text-emerald-400', label: '做多' },
  short: { bg: 'bg-rose-500/10', border: 'border-rose-500/20', text: 'text-rose-400', label: '做空' },
  neutral: { bg: 'bg-amber-500/10', border: 'border-amber-500/20', text: 'text-amber-400', label: '观望' },
};

// ── Component ──

export const StrategyPanel: React.FC<{ data: StrategyPayload | null }> = ({ data }) => {

  if (!data) {
    return (
      <div className="bg-zinc-950/40 border border-white/10 p-5 rounded-xl backdrop-blur-md flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <Zap className="h-4 w-4 text-zinc-500" />
          <h4 className="text-zinc-300 font-bold text-sm">策略信号中心</h4>
        </div>
        <div className="flex items-center justify-center h-16 text-[11px] text-zinc-500 font-mono">
          等待特征矩阵数据...
        </div>
      </div>
    );
  }

  const { matrix, recommendations } = data;
  const { microstructure: m, gex: g } = matrix;

  return (
    <div className="bg-zinc-950/40 border border-white/10 p-5 rounded-xl backdrop-blur-md flex flex-col gap-4 shadow-lg">

      {/* ── Header ── */}
      <div className="flex items-center justify-between border-b border-white/5 pb-3">
        <div className="flex items-center gap-2">
          <Zap className="h-4 w-4 text-amber-400" />
          <h4 className="text-zinc-300 font-bold text-sm">策略信号中心</h4>
        </div>
        <span className="text-[10px] text-zinc-500 font-mono">{matrix.timestamp}</span>
      </div>

      {/* ── Feature Matrix Row (4 cols) ── */}
      <div className="grid grid-cols-4 gap-2">
        {/* Spot */}
        <div className="bg-zinc-900/60 border border-white/5 rounded-lg p-2 text-center">
          <div className="text-[9px] text-zinc-500 font-mono mb-0.5">Spot</div>
          <div className="text-sm font-bold font-mono text-zinc-100">${matrix.spot.price.toFixed(2)}</div>
        </div>

        {/* GEX Regime */}
        <div className={`bg-zinc-900/60 border rounded-lg p-2 text-center ${
          g.regime === 'positive' ? 'border-emerald-500/20' : 'border-rose-500/20'
        }`}>
          <div className="text-[9px] text-zinc-500 font-mono mb-0.5">GEX</div>
          <div className={`text-[11px] font-bold font-mono ${
            g.regime === 'positive' ? 'text-emerald-400' : 'text-rose-400'
          }`}>
            {g.regime === 'positive' ? '正γ(减震)' : '负γ(助推)'}
          </div>
          <div className="text-[9px] text-zinc-500 font-mono">
            Flip ${g.flip_level} | Net {g.net_gex_m > 0 ? '+' : ''}{g.net_gex_m}M
          </div>
        </div>

        {/* Walls */}
        <div className="bg-zinc-900/60 border border-white/5 rounded-lg p-2 text-center">
          <div className="text-[9px] text-zinc-500 font-mono mb-0.5">GEX 墙</div>
          <div className="flex justify-center gap-2 text-[10px] font-mono">
            <span className="text-emerald-400">S${g.strongest_support.toFixed(0)}</span>
            <span className="text-zinc-600">|</span>
            <span className="text-rose-400">R${g.strongest_resistance.toFixed(0)}</span>
          </div>
          {g.spot_near_wall && (
            <div className={`text-[9px] font-mono font-bold mt-0.5 ${
              g.wall_type === 'support' ? 'text-emerald-400' : 'text-rose-400'
            }`}>
              贴近{g.wall_type === 'support' ? '支撑' : '阻力'}!
            </div>
          )}
        </div>

        {/* Micro */}
        <div className="bg-zinc-900/60 border border-white/5 rounded-lg p-2 text-center">
          <div className="text-[9px] text-zinc-500 font-mono mb-0.5">微结构</div>
          <div className="flex justify-center gap-2 text-[10px] font-mono">
            <span className={m.ofi > 0 ? 'text-emerald-400' : 'text-rose-400'}>
              OFI {pct(m.ofi_percentile)}
              {trendIcon(m.ofi_trend, m.ofi_trend === 'rising' ? 'text-emerald-400' : m.ofi_trend === 'falling' ? 'text-rose-400' : 'text-zinc-500')}
            </span>
            <span className="text-zinc-600">|</span>
            <span className={m.vpin_percentile > 0.7 ? 'text-rose-400' : 'text-zinc-300'}>
              VPIN {pct(m.vpin_percentile)}
              {trendIcon(m.vpin_trend, m.vpin_trend === 'rising' ? 'text-rose-400' : m.vpin_trend === 'falling' ? 'text-emerald-400' : 'text-zinc-500')}
            </span>
          </div>
        </div>
      </div>

      {/* ── Strategy Recommendations ── */}
      {recommendations.length === 0 ? (
        <div className="flex items-center justify-center h-12 text-[11px] text-zinc-500 font-mono border border-white/5 rounded-lg">
          <Activity className="h-3 w-3 mr-1.5" />
          当前无匹配策略信号，观望中...
        </div>
      ) : (
        <div className="flex flex-col gap-2 max-h-[320px] overflow-y-auto">
          {recommendations.map((rec, i) => {
            const dc = dirConfig[rec.direction];
            return (
              <div
                key={`${rec.rule_id}-${i}`}
                className={`${dc.bg} ${dc.border} border rounded-lg p-3 transition-all hover:brightness-110`}
              >
                {/* Top row: direction pill + instrument + confidence */}
                <div className="flex items-center gap-2 mb-1.5">
                  <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${dc.bg} ${dc.border} ${dc.text}`}>
                    {dc.label}
                  </span>
                  <span className="text-[11px] font-bold text-zinc-200">{rec.rule_name}</span>
                  <span className={`ml-auto text-[11px] font-bold font-mono ${
                    rec.confidence > 0.8 ? 'text-emerald-400' : rec.confidence > 0.6 ? 'text-amber-400' : 'text-zinc-400'
                  }`}>
                    {pct(rec.confidence)}
                  </span>
                </div>

                {/* Instrument */}
                <p className="text-[11px] text-zinc-300 mb-1">
                  {rec.instrument} · Strike ${rec.strike_price.toFixed(0)} · {rec.expiry} · {rec.size}
                </p>

                {/* Reasoning */}
                <p className="text-[10px] text-zinc-400 leading-relaxed mb-1.5">{rec.reasoning}</p>

                {/* Bottom row: conditions chips + AI badge */}
                <div className="flex items-center gap-1.5 flex-wrap">
                  {rec.conditions_met.map((c, ci) => (
                    <span key={ci} className="text-[8px] font-mono text-zinc-500 bg-zinc-800/60 px-1.5 py-0.5 rounded">
                      {c}
                    </span>
                  ))}
                  {rec.ai_approved !== undefined && (
                    <span className={`ml-auto text-[9px] font-bold flex items-center gap-0.5 px-1.5 py-0.5 rounded ${
                      rec.ai_approved
                        ? 'text-emerald-400 bg-emerald-500/10 border border-emerald-500/20'
                        : 'text-rose-400 bg-rose-500/10 border border-rose-500/20'
                    }`}>
                      {rec.ai_approved
                        ? <><CheckCircle className="h-3 w-3" /> AI 确认</>
                        : <><XCircle className="h-3 w-3" /> AI 否决</>
                      }
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
