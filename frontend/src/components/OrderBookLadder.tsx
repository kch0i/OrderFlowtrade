import React from 'react';
import { OrderBookPayload } from '../hooks/useWebSocket';
import { MiniDepthChart } from './MiniDepthChart';

interface OrderBookLadderProps {
  data: OrderBookPayload | null;
  spotPrice?: number;
  obi?: number;
}

const bgIntensity = (vol: number, maxVol: number, isBid: boolean): string => {
  const pct = maxVol > 0 ? vol / maxVol : 0;
  const alpha = 0.08 + pct * 0.32;
  return isBid
    ? `rgba(16, 185, 129, ${alpha.toFixed(2)})`
    : `rgba(239, 68, 68, ${alpha.toFixed(2)})`;
};

const fmtVol = (v: number) => v > 999 ? `${(v / 1000).toFixed(1)}K` : v.toFixed(0);

export const OrderBookLadder: React.FC<OrderBookLadderProps> = ({ data, spotPrice, obi }) => {

  if (!data || (!data.bids.length && !data.asks.length)) {
    return (
      <div className="h-full flex items-center justify-center text-[13px] text-zinc-500 font-mono">
        等待盘口数据...
      </div>
    );
  }

  // Sort: bids high→low, asks low→high. Show more levels since ticker moved out.
  const bids = [...data.bids].sort((a, b) => b.price - a.price).slice(0, 25);
  const asks = [...data.asks].sort((a, b) => a.price - b.price).slice(0, 25);

  const rows = Math.max(bids.length, asks.length);
  const allVols = [...bids.map(b => b.volume), ...asks.map(a => a.volume)];
  const maxVol = Math.max(...allVols, 1);

  // BBO
  const bestBid = bids[0];
  const bestAsk = asks[0];
  const spread = bestBid && bestAsk ? bestAsk.price - bestBid.price : 0;
  const midPrice = bestBid && bestAsk ? (bestBid.price + bestAsk.price) / 2 : 0;

  // Long/short distribution from OBI
  const obiVal = obi ?? 0;
  const longPct = Math.max(0, Math.min(100, 50 + obiVal * 50));

  return (
    <div className="flex flex-col h-full gap-0 font-mono">

      {/* ── A-1: BBO (larger font) + thin long/short bar ── */}
      <div className="shrink-0 px-2 pt-2 pb-1.5 border-b border-white/5">
        {/* BBO prices row */}
        <div className="flex items-end justify-between gap-1">
          <div className="text-right flex-1">
            <div className="text-[11px] text-zinc-500 leading-none">Bid</div>
            <div className="text-2xl font-bold text-emerald-400 leading-tight">
              ${bestBid?.price.toFixed(2) ?? '--'}
            </div>
            <div className="text-[11px] text-emerald-400/60 leading-none">
              {bestBid ? fmtVol(bestBid.volume) : '--'}
            </div>
          </div>

          <div className="text-center px-1 pb-0.5">
            <div className="text-[11px] text-zinc-500 leading-none">价差</div>
            <div className="text-[14px] text-zinc-300 font-bold leading-tight">
              ${spread.toFixed(2)}
            </div>
            <div className="text-[10px] text-zinc-500 leading-none">
              {spotPrice ? `${spotPrice > midPrice ? '↑' : '↓'}${Math.abs(spotPrice - midPrice).toFixed(2)}` : ''}
            </div>
          </div>

          <div className="text-left flex-1">
            <div className="text-[11px] text-zinc-500 leading-none">Ask</div>
            <div className="text-2xl font-bold text-rose-400 leading-tight">
              ${bestAsk?.price.toFixed(2) ?? '--'}
            </div>
            <div className="text-[11px] text-rose-400/60 leading-none">
              {bestAsk ? fmtVol(bestAsk.volume) : '--'}
            </div>
          </div>
        </div>

        {/* Thin long/short ratio bar */}
        <div className="mt-1.5">
          <div className="flex justify-between text-[10px] text-zinc-500 mb-0.5">
            <span className="text-emerald-400">买 {longPct.toFixed(0)}%</span>
            <span className="text-rose-400">卖 {(100 - longPct).toFixed(0)}%</span>
          </div>
          <div className="h-1 w-full bg-zinc-800 rounded-full overflow-hidden flex">
            <div
              className="h-full bg-emerald-500/50 transition-all duration-300"
              style={{ width: `${longPct}%` }}
            />
            <div
              className="h-full bg-rose-500/50 transition-all duration-300"
              style={{ width: `${100 - longPct}%` }}
            />
          </div>
        </div>
      </div>

      {/* ── A-2: Mini Depth Chart (60-80px) ── */}
      <div className="shrink-0 px-2 border-b border-white/5" style={{ height: 70 }}>
        <MiniDepthChart bids={bids} asks={asks} />
      </div>

      {/* ── A-3: DOM depth table (extended levels) ── */}
      <div className="flex-1 flex border-b border-white/5 min-h-0 overflow-hidden">
        {/* Bid column (left) */}
        <div className="flex-1 flex flex-col border-r border-white/5">
          <div className="flex justify-between px-2 py-0.5 text-[10px] text-zinc-500 bg-zinc-900/40 shrink-0">
            <span>买量</span>
            <span>Bid</span>
          </div>
          <div className="flex-1 overflow-y-auto flex flex-col">
            {Array.from({ length: rows }).map((_, i) => {
              const b = bids[i];
              if (!b) return <div key={`be-${i}`} className="flex-1" />;
              return (
                <div key={`b-${i}`}
                  className="flex items-center justify-between px-2 flex-1 transition-colors"
                  style={{ backgroundColor: bgIntensity(b.volume, maxVol, true), minHeight: 16 }}>
                  <span className="text-emerald-400/80 text-[12px]">{fmtVol(b.volume)}</span>
                  <span className="text-emerald-400 font-bold text-[13px]">${b.price.toFixed(2)}</span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Ask column (right) */}
        <div className="flex-1 flex flex-col">
          <div className="flex justify-between px-2 py-0.5 text-[10px] text-zinc-500 bg-zinc-900/40 shrink-0">
            <span>Ask</span>
            <span>卖量</span>
          </div>
          <div className="flex-1 overflow-y-auto flex flex-col">
            {Array.from({ length: rows }).map((_, i) => {
              const a = asks[i];
              if (!a) return <div key={`ae-${i}`} className="flex-1" />;
              return (
                <div key={`a-${i}`}
                  className="flex items-center justify-between px-2 flex-1 transition-colors"
                  style={{ backgroundColor: bgIntensity(a.volume, maxVol, false), minHeight: 16 }}>
                  <span className="text-rose-400 font-bold text-[13px]">${a.price.toFixed(2)}</span>
                  <span className="text-rose-400/80 text-[12px]">{fmtVol(a.volume)}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
