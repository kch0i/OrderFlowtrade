import React, { useState, useRef } from 'react';
import { ArrowDownToLine, BarChart3 } from 'lucide-react';
import { TickerTick } from '../hooks/useWebSocket';
import { TimesSalesTape } from './TimesSalesTape';
import { DailyTradeStats } from './DailyTradeStats';

interface TickerColumnProps {
  ticks: TickerTick[] | null;
  tickerCode?: string;  // 当前活跃标的代码，切换时重置累计数据
}

type TabId = 'tape' | 'stats';

export const TickerColumn: React.FC<TickerColumnProps> = ({ ticks, tickerCode }) => {
  const [activeTab, setActiveTab] = useState<TabId>('tape');
  const accumulatedRef = useRef<TickerTick[]>([]);
  const seenRef = useRef<Set<number>>(new Set());
  const lastSeqRef = useRef<number>(0);
  const lastTickerRef = useRef<string>('');

  // 标的切换时清空累计数据，避免新旧标的的数据混合
  if (tickerCode && tickerCode !== lastTickerRef.current) {
    accumulatedRef.current = [];
    seenRef.current = new Set();
    lastSeqRef.current = 0;
    lastTickerRef.current = tickerCode;
  }

  // Accumulate ticks for daily stats (deduplicate by sequence)
  if (ticks && ticks.length > 0) {
    const lastSeq = lastSeqRef.current;
    const newTicks = ticks.filter(t => {
      if (t.sequence > lastSeq && !seenRef.current.has(t.sequence)) {
        seenRef.current.add(t.sequence);
        return true;
      }
      return false;
    });
    if (newTicks.length > 0) {
      accumulatedRef.current = [...accumulatedRef.current, ...newTicks].slice(-5000);
      lastSeqRef.current = Math.max(lastSeq, ...newTicks.map(t => t.sequence));
    }
  }

  const accumulated = accumulatedRef.current;

  return (
    <div className="h-full flex flex-col bg-zinc-950/40 border border-white/10 rounded-xl backdrop-blur-md overflow-hidden">
      {/* Tab bar */}
      <div className="shrink-0 flex border-b border-white/5">
        <button
          onClick={() => setActiveTab('tape')}
          className={`flex-1 flex items-center justify-center gap-1.5 py-2 text-[13px] font-mono font-bold transition-colors ${
            activeTab === 'tape'
              ? 'text-zinc-200 bg-white/[0.03] border-b border-emerald-500/50'
              : 'text-zinc-500 hover:text-zinc-300'
          }`}
        >
          <ArrowDownToLine className="h-3 w-3" />
          逐笔
        </button>
        <button
          onClick={() => setActiveTab('stats')}
          className={`flex-1 flex items-center justify-center gap-1.5 py-2 text-[13px] font-mono font-bold transition-colors ${
            activeTab === 'stats'
              ? 'text-zinc-200 bg-white/[0.03] border-b border-amber-500/50'
              : 'text-zinc-500 hover:text-zinc-300'
          }`}
        >
          <BarChart3 className="h-3 w-3" />
          统计
        </button>
      </div>

      {/* Content area */}
      <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
        {activeTab === 'tape' ? (
          <TimesSalesTape ticks={ticks} compact />
        ) : (
          <DailyTradeStats ticks={accumulated} />
        )}
      </div>
    </div>
  );
};
