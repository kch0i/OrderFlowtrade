import React, { useState, useRef } from 'react';
import { ArrowDownToLine, BarChart3 } from 'lucide-react';
import { TickerTick } from '../hooks/useWebSocket';
import { TimesSalesTape } from './TimesSalesTape';
import { DailyTradeStats } from './DailyTradeStats';

interface TickerColumnProps {
  ticks: TickerTick[] | null;
  tickerCode?: string;
}

type TabId = 'tape' | 'stats';

/** 获取美东当日日期字符串 YYYY-MM-DD（兼容夏令时 EDT/EST） */
const getTodayET = (): string =>
  new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' });

interface TickerBucket {
  accumulated: TickerTick[];
  seen: Set<number>;
  lastSeq: number;
  lastDate: string;
}

export const TickerColumn: React.FC<TickerColumnProps> = ({ ticks, tickerCode }) => {
  const [activeTab, setActiveTab] = useState<TabId>('tape');

  // 按标的独立维护累加桶：切换标的时缓存保留，切回时数据仍在
  const bucketsRef = useRef<Record<string, TickerBucket>>({});

  const code = tickerCode || 'UNKNOWN';

  // 获取或创建当前标的的桶
  const getBucket = (): TickerBucket => {
    const b = bucketsRef.current;
    if (!b[code]) {
      b[code] = { accumulated: [], seen: new Set(), lastSeq: 0, lastDate: getTodayET() };
    }
    return b[code];
  };

  // 跨日自动清空（遍历所有标的的桶）
  const todayET = getTodayET();
  for (const key of Object.keys(bucketsRef.current)) {
    const bucket = bucketsRef.current[key];
    if (bucket.lastDate !== todayET) {
      bucket.accumulated = [];
      bucket.seen = new Set();
      bucket.lastSeq = 0;
      bucket.lastDate = todayET;
    }
  }

  // Accumulate ticks for the current ticker (deduplicate by sequence)
  if (ticks && ticks.length > 0) {
    const bucket = getBucket();
    const newTicks = ticks.filter(t => {
      if (t.sequence > bucket.lastSeq && !bucket.seen.has(t.sequence)) {
        bucket.seen.add(t.sequence);
        return true;
      }
      return false;
    });
    if (newTicks.length > 0) {
      bucket.accumulated = [...bucket.accumulated, ...newTicks].slice(-10000);
      bucket.lastSeq = Math.max(bucket.lastSeq, ...newTicks.map(t => t.sequence));
    }
  }

  const accumulated = getBucket().accumulated;

  // Tape: 最近 500 条，新 → 旧（最新从顶部滚入）
  const tapeTicks = accumulated.slice(-500).reverse();

  // Stats: 仅保留当日（美东）成交记录
  const todayTicks = accumulated.filter(t => {
    const ts = String(t.time || '');
    const datePart = ts.slice(0, 10);
    return datePart === todayET;
  });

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
          <TimesSalesTape ticks={tapeTicks} compact />
        ) : (
          <DailyTradeStats ticks={todayTicks} />
        )}
      </div>
    </div>
  );
};
