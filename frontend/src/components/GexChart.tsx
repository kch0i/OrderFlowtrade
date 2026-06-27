import React, { useMemo } from 'react';
import {
  ResponsiveContainer, ComposedChart, Bar, XAxis, YAxis, Tooltip,
  CartesianGrid, ReferenceLine, Cell
} from 'recharts';
import { GexProfilePayload, GexItem } from '../hooks/useWebSocket';
import { Activity, TrendingUp, TrendingDown } from 'lucide-react';

interface GexChartProps {
  data: GexProfilePayload | null;
}

export const GexChart: React.FC<GexChartProps> = ({ data }) => {

  const chartData = useMemo(() => {
    if (!data || !data.profile) return [];

    return data.profile
      .map((item: GexItem) => ({
        strike: item.strike,
        callGex: parseFloat((item.callGex / 1_000_000).toFixed(3)),
        putGex: parseFloat((item.putGex / 1_000_000).toFixed(3)),
        totalGex: parseFloat((item.totalGex / 1_000_000).toFixed(3)),
        oi: item.oi,
        iv: item.iv
      }))
      .sort((a, b) => a.strike - b.strike);
  }, [data]);

  // 汇总指标
  const summary = useMemo(() => {
    if (chartData.length === 0) return null;

    const netGex = chartData.reduce((sum, d) => sum + d.totalGex, 0);
    const totalCall = chartData.reduce((sum, d) => sum + d.callGex, 0);
    const totalPut = chartData.reduce((sum, d) => sum + Math.abs(d.putGex), 0);
    const dominance = netGex > 50 ? 'positive' : netGex < -50 ? 'negative' : 'neutral';

    // Gamma Flip: where totalGex crosses zero
    let flipLevel: number | null = null;
    for (let i = 0; i < chartData.length - 1; i++) {
      if (chartData[i].totalGex * chartData[i + 1].totalGex < 0) {
        const a = chartData[i], b = chartData[i + 1];
        flipLevel = a.strike - a.totalGex * ((b.strike - a.strike) / (b.totalGex - a.totalGex));
        break;
      }
    }

    return {
      netGex: parseFloat(netGex.toFixed(1)),
      totalCall: parseFloat(totalCall.toFixed(1)),
      totalPut: parseFloat(totalPut.toFixed(1)),
      dominance,
      flipLevel: flipLevel ? parseFloat(flipLevel.toFixed(2)) : null
    };
  }, [chartData]);

  if (!data) {
    return (
      <div className="h-full flex flex-col items-center justify-center bg-zinc-950/40 backdrop-blur-md rounded-xl border border-white/5 text-zinc-500 font-mono text-sm gap-3">
        <Activity className="h-5 w-5 animate-pulse text-emerald-500" />
        等待获取实时 0DTE 全链 GEX 剖面广播数据...
      </div>
    );
  }

  return (
    <div className="h-full bg-zinc-950/40 border border-white/10 p-5 rounded-xl backdrop-blur-md flex flex-col gap-4 shadow-[0_0_25px_rgba(0,0,0,0.5)]">

      {/* 顶部标题 + 汇总指标卡 */}
      <div className="flex flex-wrap justify-between items-start gap-4 border-b border-white/5 pb-4">
        <div>
          <h3 className="text-zinc-100 font-bold text-base">QQQ 0DTE GEX 做市商对冲分布</h3>
          <p className="text-[11px] text-zinc-400 font-mono mt-0.5">
            Live Spot: <span className="text-zinc-200 font-bold">${data.spotPrice.toFixed(2)}</span>
          </p>
        </div>

        {summary && (
          <div className="flex gap-3">
            {/* Net GEX */}
            <div className={`px-3 py-2 rounded-lg border text-center min-w-[80px] ${
              summary.dominance === 'positive'
                ? 'bg-emerald-500/10 border-emerald-500/20'
                : summary.dominance === 'negative'
                  ? 'bg-rose-500/10 border-rose-500/20'
                  : 'bg-zinc-800/50 border-zinc-700/50'
            }`}>
              <div className="text-[10px] text-zinc-400 font-mono mb-0.5">Net GEX</div>
              <div className={`text-base font-bold font-mono ${
                summary.netGex > 0 ? 'text-emerald-400' : 'text-rose-400'
              }`}>
                {summary.netGex > 0 ? '+' : ''}{summary.netGex}M
              </div>
            </div>

            {/* Flip Level */}
            <div className="px-3 py-2 rounded-lg border text-center min-w-[80px] bg-purple-500/10 border-purple-500/20">
              <div className="text-[10px] text-zinc-400 font-mono mb-0.5">Gamma Flip</div>
              <div className="text-base font-bold font-mono text-purple-400">
                {summary.flipLevel ? `$${summary.flipLevel}` : 'N/A'}
              </div>
            </div>

            {/* Gamma Regime */}
            <div className={`px-3 py-2 rounded-lg border text-center min-w-[80px] ${
              summary.dominance === 'positive'
                ? 'bg-emerald-500/10 border-emerald-500/20'
                : summary.dominance === 'negative'
                  ? 'bg-rose-500/10 border-rose-500/20'
                  : 'bg-zinc-800/50 border-zinc-700/50'
            }`}>
              <div className="text-[10px] text-zinc-400 font-mono mb-0.5">做市商角色</div>
              <div className="text-sm font-bold font-mono flex items-center justify-center gap-1">
                {summary.dominance === 'positive' ? (
                  <><TrendingDown className="h-3.5 w-3.5 text-emerald-400" /><span className="text-emerald-400">减震器</span></>
                ) : summary.dominance === 'negative' ? (
                  <><TrendingUp className="h-3.5 w-3.5 text-rose-400" /><span className="text-rose-400">助推器</span></>
                ) : (
                  <span className="text-zinc-400">中性</span>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* 图例 */}
      <div className="flex items-center gap-4 text-[11px] font-mono">
        <div className="flex items-center gap-1.5">
          <div className="w-3 h-3 rounded-sm bg-emerald-500/70" />
          <span className="text-zinc-400">CALL GEX</span>
          <span className="text-zinc-600">(正Gamma · 做市商高抛低吸)</span>
        </div>
        <div className="flex items-center gap-1.5">
          <div className="w-3 h-3 rounded-sm bg-rose-500/70" />
          <span className="text-zinc-400">PUT GEX</span>
          <span className="text-zinc-600">(负Gamma · 做市商追涨杀跌)</span>
        </div>
        <div className="flex items-center gap-1.5 ml-auto">
          <div className="w-4 h-0.5 bg-purple-500/60" />
          <span className="text-zinc-500">Gamma Flip 零线</span>
        </div>
        <div className="flex items-center gap-1.5">
          <div className="w-4 h-0.5 border-t border-dashed border-red-400/60" />
          <span className="text-zinc-500">现货价</span>
        </div>
      </div>

      {/* 热力柱状图 */}
      <div className="flex-1 w-full font-mono text-[11px]">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 5, right: 10, left: -15, bottom: 0 }}
            stackOffset="sign">
            <CartesianGrid strokeDasharray="3 3" stroke="#1f1f23" vertical={false} />
            <XAxis
              dataKey="strike"
              type="number"
              domain={['dataMin', 'dataMax']}
              stroke="#52525b"
              tickLine={false}
              tickFormatter={(val) => `$${val}`}
              tick={{ fontSize: 10 }}
            />
            <YAxis
              stroke="#52525b"
              tickLine={false}
              unit="M"
              axisLine={false}
              tick={{ fontSize: 10 }}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: 'rgba(9, 9, 11, 0.95)',
                border: '1px solid rgba(255, 255, 255, 0.1)',
                borderRadius: '12px',
                backdropFilter: 'blur(8px)'
              }}
              labelStyle={{ color: '#fff', fontSize: '11px', fontWeight: 'bold' }}
              itemStyle={{ fontSize: '11px', padding: '1px 0' }}
              formatter={(value: number, name: string) => {
                const abs = Math.abs(value);
                return [`${value >= 0 ? '+' : '-'}$${abs.toFixed(2)}M`, name === 'callGex' ? 'CALL GEX' : 'PUT GEX'];
              }}
              labelFormatter={(label) => `Strike: $${label}`}
            />

            {/* CALL GEX: 绿色柱，向上 */}
            <Bar dataKey="callGex" name="CALL GEX" fill="#10b981" radius={[1, 1, 0, 0]} maxBarSize={20}>
              {chartData.map((entry, idx) => (
                <Cell key={`call-${idx}`} fill={entry.callGex > 0 ? '#10b981' : 'transparent'} fillOpacity={0.75} />
              ))}
            </Bar>

            {/* PUT GEX: 红色柱，向下 */}
            <Bar dataKey="putGex" name="PUT GEX" fill="#ef4444" radius={[0, 0, 1, 1]} maxBarSize={20}>
              {chartData.map((entry, idx) => (
                <Cell key={`put-${idx}`} fill={entry.putGex < 0 ? '#ef4444' : 'transparent'} fillOpacity={0.75} />
              ))}
            </Bar>

            {/* 零线 */}
            <ReferenceLine y={0} stroke="#27272a" strokeWidth={1} />

            {/* Gamma Flip 零点竖线 */}
            {summary?.flipLevel && (
              <ReferenceLine
                x={summary.flipLevel}
                stroke="#a855f7"
                strokeWidth={1.5}
                label={{
                  value: `FLIP $${summary.flipLevel}`,
                  position: 'top',
                  fill: '#a855f7',
                  fontSize: 10,
                  fontWeight: 'bold'
                }}
              />
            )}

            {/* 现货价竖线 */}
            <ReferenceLine
              x={data.spotPrice}
              stroke="#ef4444"
              strokeWidth={1}
              strokeDasharray="4 3"
              label={{
                value: `$${data.spotPrice.toFixed(1)}`,
                position: 'insideTopRight',
                fill: '#ef4444',
                fontSize: 9
              }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {/* 底部说明 */}
      <div className="text-[10px] text-zinc-500 font-mono text-right">
        数据来源: GEX 官方 API &middot; 绿柱↑=做市商正Gamma(平抑波动) &middot; 红柱↓=做市商负Gamma(放大波动)
      </div>
    </div>
  );
};
