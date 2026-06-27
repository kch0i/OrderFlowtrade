import React from 'react';
import { Layers } from 'lucide-react';
import { OrderBookPayload } from '../hooks/useWebSocket';

interface OrderBookDepthProps {
  data: OrderBookPayload | null;
  spotPrice?: number;
}

export const OrderBookDepth: React.FC<OrderBookDepthProps> = ({ data, spotPrice }) => {

  if (!data || (!data.bids.length && !data.asks.length)) {
    return (
      <div className="bg-zinc-950/40 border border-white/10 p-4 rounded-xl backdrop-blur-md flex flex-col gap-2">
        <div className="flex items-center gap-2">
          <Layers className="h-3.5 w-3.5 text-zinc-400" />
          <h4 className="text-zinc-300 font-bold text-[12px]">买卖盘口深度</h4>
        </div>
        <div className="h-16 flex items-center justify-center text-[10px] text-zinc-500 font-mono">
          等待盘口数据...
        </div>
      </div>
    );
  }

  // 取前 10 档，反转买单（最高价在上）
  const bids10 = [...data.bids].slice(0, 10).reverse();
  const asks10 = data.asks.slice(0, 10);

  // 最大成交量用于比例尺
  const allVols = [...bids10.map(b => b.volume), ...asks10.map(a => a.volume)];
  const maxVol = Math.max(...allVols, 1);

  const rowH = 14;
  const gap = 2;
  const chartH = (bids10.length + asks10.length) * rowH + gap * 2;

  return (
    <div className="bg-zinc-950/40 border border-white/10 p-4 rounded-xl backdrop-blur-md flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <Layers className="h-3.5 w-3.5 text-zinc-400" />
        <h4 className="text-zinc-300 font-bold text-[12px]">买卖盘口深度 (前10档)</h4>
        {spotPrice && (
          <span className="text-[10px] text-zinc-400 font-mono ml-auto">
            Spot ${spotPrice.toFixed(2)}
          </span>
        )}
      </div>

      <div className="flex text-[9px] text-zinc-500 font-mono px-1">
        <span className="w-16 text-right">BidVol</span>
        <span className="w-16 text-center">Price</span>
        <span className="w-16 text-left">AskVol</span>
      </div>

      <div className="relative font-mono text-[11px]" style={{ height: chartH }}>
        {bids10.map((item, i) => {
          const wPct = (item.volume / maxVol) * 100;
          return (
            <div key={`bid-${i}`} className="flex items-center" style={{ height: rowH }}>
              <span className="w-16 text-right pr-2 text-emerald-400/70 z-10">
                {item.volume > 999 ? `${(item.volume / 1000).toFixed(0)}K` : item.volume}
              </span>
              <span className="w-16 text-center font-bold text-emerald-400 z-10">${item.price.toFixed(2)}</span>
              <div className="flex-1 relative">
                <div
                  className="absolute right-0 top-0 h-full bg-emerald-500/15 rounded-sm"
                  style={{ width: `${wPct}%` }}
                />
              </div>
            </div>
          );
        })}

        {/* 价差分隔线 */}
        <div className="flex items-center border-t border-b border-zinc-700/50 py-0.5 my-0.5" style={{ height: rowH }}>
          <span className="w-16 text-right pr-2 text-zinc-500">--</span>
          <span className="w-16 text-center text-zinc-300 font-bold">
            ${((bids10[0]?.price ?? 0) + (asks10[0]?.price ?? 0)) / 2 > 0
              ? ((bids10[0]?.price ?? 0) + (asks10[0]?.price ?? 0)) / 2 > 0
                ? `${(((asks10[0]?.price ?? 0) - (bids10[0]?.price ?? 0))).toFixed(2)}`
                : ''
              : ''}
          </span>
        </div>

        {asks10.map((item, i) => {
          const wPct = (item.volume / maxVol) * 100;
          return (
            <div key={`ask-${i}`} className="flex items-center" style={{ height: rowH }}>
              <div className="flex-1 relative flex justify-end">
                <div
                  className="absolute left-0 top-0 h-full bg-rose-500/15 rounded-sm"
                  style={{ width: `${wPct}%` }}
                />
              </div>
              <span className="w-16 text-center font-bold text-rose-400 z-10">${item.price.toFixed(2)}</span>
              <span className="w-16 text-left pl-2 text-rose-400/70 z-10">
                {item.volume > 999 ? `${(item.volume / 1000).toFixed(0)}K` : item.volume}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
