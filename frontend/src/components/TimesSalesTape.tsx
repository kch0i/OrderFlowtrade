import React, { useRef, useEffect } from 'react';
import { ArrowDownToLine } from 'lucide-react';
import { TickerTick } from '../hooks/useWebSocket';

interface TimesSalesTapeProps {
  ticks: TickerTick[] | null;
  compact?: boolean;
}

const MAX_TAPE_ITEMS = 200;

export const TimesSalesTape: React.FC<TimesSalesTapeProps> = ({ ticks, compact }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const prevCountRef = useRef(0);

  useEffect(() => {
    // 新数据进来 → 滚回顶部展示最新逐笔
    if (containerRef.current && ticks && ticks.length > prevCountRef.current) {
      containerRef.current.scrollTop = 0;
    }
    prevCountRef.current = ticks?.length ?? 0;
  }, [ticks]);

  if (!ticks || ticks.length === 0) {
    const emptyContent = (
      <div className="flex-1 flex items-center justify-center text-[12px] text-zinc-500 font-mono">
        等待逐笔数据...
      </div>
    );
    if (compact) {
      return <div className="flex-1 flex flex-col">{emptyContent}</div>;
    }
    return (
      <div className="bg-zinc-950/40 border border-white/10 p-4 rounded-xl backdrop-blur-md flex flex-col gap-2">
        <div className="flex items-center gap-2">
          <ArrowDownToLine className="h-3.5 w-3.5 text-zinc-400" />
          <h4 className="text-zinc-300 font-bold text-[14px]">逐笔成交 (Time & Sales)</h4>
        </div>
        {emptyContent}
      </div>
    );
  }

  // 接收到的数据已经是新→旧排序（父组件已 reverse），直接取前 MAX_TAPE_ITEMS
  const displayTicks = ticks.slice(0, MAX_TAPE_ITEMS);
  const vols = displayTicks.map(t => t.volume);
  const avgVol = vols.reduce((a, b) => a + b, 0) / (vols.length || 1);

  const headerRow = (
    <div className="flex text-[11px] text-zinc-500 font-mono px-1 border-b border-zinc-800/50 pb-1 shrink-0">
      <span className="w-16">时间</span>
      <span className="w-[52px] text-right">价格</span>
      <span className="w-[44px] text-right">量</span>
      <span className="flex-1 text-right">方向</span>
    </div>
  );

  const tapeList = (
    <div ref={containerRef} className="flex flex-col overflow-y-auto flex-1 font-mono text-[13px] gap-0.5">
      {displayTicks.map((t, i) => {
          const dir = t.ticker_direction || t.direction || 'NEUTRAL';
          const isBuy = dir === 'BUY';
          const isLarge = t.volume > avgVol * 3;
          const timeStr = String(t.time || '').slice(-12) || '--:--:--';

          return (
            <div
              key={`${t.sequence || i}-${i}`}
              className={`flex items-center py-0.5 px-1 rounded hover:bg-white/5 transition-colors ${
                isLarge ? 'bg-white/[0.03]' : ''
              }`}
            >
              <span className="w-16 text-zinc-500">{timeStr.slice(0, 8)}</span>
              <span className={`w-[52px] text-right font-bold ${
                isBuy ? 'text-emerald-400' : 'text-rose-400'
              }`}>
                ${typeof t.price === 'number' ? t.price.toFixed(2) : t.price}
              </span>
              <span className={`w-[44px] text-right ${isLarge ? 'font-bold text-zinc-200' : 'text-zinc-400'}`}>
                {t.volume > 999 ? `${(t.volume / 1000).toFixed(0)}K` : t.volume}
              </span>
              <span className={`flex-1 text-right text-[11px] font-bold px-1 py-0.1 rounded ${
                dir === 'BUY'
                  ? 'text-emerald-400 bg-emerald-500/10'
                  : dir === 'SELL'
                    ? 'text-rose-400 bg-rose-500/10'
                    : 'text-zinc-500 bg-zinc-500/10'
              }`}>
                {dir === 'BUY' ? 'BUY ▲' : dir === 'SELL' ? 'SELL ▼' : 'NEUT'}
              </span>
              {isLarge && <span className="text-[10px] text-amber-400 ml-1">大单</span>}
            </div>
          );
        })}
      </div>
  );

  if (compact) {
    return (
      <div className="flex-1 flex flex-col overflow-hidden">
        {headerRow}
        {tapeList}
      </div>
    );
  }

  return (
    <div className="bg-zinc-950/40 border border-white/10 p-4 rounded-xl backdrop-blur-md flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <ArrowDownToLine className="h-3.5 w-3.5 text-zinc-400" />
        <h4 className="text-zinc-300 font-bold text-[14px]">逐笔成交</h4>
        <span className="text-[12px] text-zinc-500 font-mono ml-auto">{ticks.length} ticks</span>
      </div>
      {headerRow}
      {tapeList}
    </div>
  );
};
