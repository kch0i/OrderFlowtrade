import React, { useState, useEffect, useCallback } from 'react';
import {
  Database, Table2, Search, Download, RefreshCw,
  ChevronLeft, ChevronRight, Clock, HardDrive, TrendingUp, BarChart3
} from 'lucide-react';
import * as api from '../api/dataManager';
import type {
  TableInfo, TableDataResponse, DbStatsResponse,
  KlineQuotaResponse, FetchTaskStatus,
} from '../types/dataManager';

// ═══════════════════════════════════════════
// 常量
// ═══════════════════════════════════════════

const TICKER_PRESETS = [
  'US.QQQ', 'US.SPY', 'US.IWM', 'US.AAPL',
  'US.TSLA', 'US.NVDA', 'US.MSFT', 'US.AMZN',
];

const KTYPE_OPTIONS = [
  { value: 'K_1M', label: '1分钟' },
  { value: 'K_5M', label: '5分钟' },
  { value: 'K_15M', label: '15分钟' },
  { value: 'K_30M', label: '30分钟' },
  { value: 'K_60M', label: '60分钟' },
  { value: 'K_DAY', label: '日线' },
];

const PAGE_SIZE = 50;

// ═══════════════════════════════════════════
// 子组件
// ═══════════════════════════════════════════

const Spinner: React.FC<{ size?: number }> = ({ size = 16 }) => (
  <div className="flex items-center justify-center">
    <RefreshCw className="animate-spin text-emerald-400" style={{ width: size, height: size }} />
  </div>
);

const Badge: React.FC<{ label: string; color?: string }> = ({ label, color = 'zinc' }) => {
  const colors: Record<string, string> = {
    emerald: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20',
    amber: 'bg-amber-500/10 text-amber-400 border-amber-500/20',
    rose: 'bg-rose-500/10 text-rose-400 border-rose-500/20',
    zinc: 'bg-zinc-500/10 text-zinc-400 border-zinc-500/20',
  };
  return (
    <span className={`px-1.5 py-0.5 rounded text-[9px] font-bold border ${colors[color] || colors.zinc}`}>
      {label}
    </span>
  );
};

// ═══════════════════════════════════════════
// Tab 1: 表概览
// ═══════════════════════════════════════════

const TableOverview: React.FC<{
  tables: TableInfo[];
  stats: DbStatsResponse | null;
  loading: boolean;
  onRefresh: () => void;
  onBrowse: (tableName: string) => void;
}> = ({ tables, stats, loading, onRefresh, onBrowse }) => (
  <div className="flex flex-col gap-4">
    {/* 统计卡片 */}
    {stats && (
      <div className="grid grid-cols-4 gap-3">
        <div className="glass-panel p-3 flex items-center gap-3">
          <Database className="h-5 w-5 text-emerald-400" />
          <div>
            <div className="text-[10px] text-zinc-500">{stats.totalTables} 张表</div>
            <div className="text-sm font-bold text-zinc-200">{stats.totalRows.toLocaleString()} 行</div>
          </div>
        </div>
        <div className="glass-panel p-3 flex items-center gap-3">
          <HardDrive className="h-5 w-5 text-amber-400" />
          <div>
            <div className="text-[10px] text-zinc-500">磁盘占用</div>
            <div className="text-sm font-bold text-zinc-200">{stats.dbSizeMb} MB</div>
          </div>
        </div>
        <div className="glass-panel p-3 flex items-center gap-3">
          <TrendingUp className="h-5 w-5 text-emerald-400" />
          <div>
            <div className="text-[10px] text-zinc-500">ticker_history</div>
            <div className="text-sm font-bold text-zinc-200">{(stats.tableCounts['ticker_history'] || 0).toLocaleString()} 行</div>
          </div>
        </div>
        <div className="glass-panel p-3 flex items-center gap-3">
          <BarChart3 className="h-5 w-5 text-emerald-400" />
          <div>
            <div className="text-[10px] text-zinc-500">gex_profiles</div>
            <div className="text-sm font-bold text-zinc-200">{(stats.tableCounts['gex_profiles'] || 0).toLocaleString()} 行</div>
          </div>
        </div>
      </div>
    )}

    {/* 刷新 + 表格 */}
    <div className="flex items-center justify-between">
      <span className="text-[11px] text-zinc-500 font-mono">数据表清单</span>
      <button onClick={onRefresh} disabled={loading}
        className="flex items-center gap-1 text-[10px] text-zinc-400 hover:text-white px-2 py-1 rounded hover:bg-white/5 transition-colors disabled:opacity-30">
        <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
        刷新
      </button>
    </div>

    <div className="overflow-auto border border-white/5 rounded-lg">
      <table className="w-full text-[11px]">
        <thead className="bg-zinc-900/60 text-zinc-400">
          <tr>
            <th className="text-left px-3 py-2 font-mono">表名</th>
            <th className="text-right px-3 py-2 font-mono">行数</th>
            <th className="text-left px-3 py-2 font-mono hidden md:table-cell">最早</th>
            <th className="text-left px-3 py-2 font-mono hidden md:table-cell">最新</th>
            <th className="text-center px-3 py-2 font-mono">保留</th>
            <th className="text-center px-3 py-2 font-mono w-16">操作</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-white/5">
          {tables.map((t) => (
            <tr key={t.name} className="hover:bg-white/5 transition-colors">
              <td className="px-3 py-2 font-mono text-zinc-300">{t.name}</td>
              <td className="px-3 py-2 text-right font-mono text-zinc-400">
                {t.error ? <Badge label="ERR" color="rose" /> : t.rowCount.toLocaleString()}
              </td>
              <td className="px-3 py-2 text-zinc-500 font-mono text-[10px] hidden md:table-cell">
                {t.earliestTs ? t.earliestTs.slice(0, 19) : '--'}
              </td>
              <td className="px-3 py-2 text-zinc-500 font-mono text-[10px] hidden md:table-cell">
                {t.latestTs ? t.latestTs.slice(0, 19) : '--'}
              </td>
              <td className="px-3 py-2 text-center">
                {t.retentionDays !== null ? (
                  <Badge label={`${t.retentionDays}天`} color={t.retentionDays <= 90 ? 'amber' : 'zinc'} />
                ) : (
                  <span className="text-zinc-600">--</span>
                )}
              </td>
              <td className="px-3 py-2 text-center">
                <button onClick={() => onBrowse(t.name)}
                  className="text-[10px] text-emerald-400 hover:text-emerald-300 hover:bg-emerald-500/10 px-1.5 py-0.5 rounded border border-emerald-500/20 transition-colors">
                  浏览
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </div>
);

// ═══════════════════════════════════════════
// Tab 2: 数据浏览
// ═══════════════════════════════════════════

const DataBrowser: React.FC<{
  tables: TableInfo[];
  selectedTable: string;
  onSelectTable: (name: string) => void;
}> = ({ tables, selectedTable, onSelectTable }) => {
  const [data, setData] = useState<TableDataResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [codeFilter, setCodeFilter] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');

  const fetchData = useCallback(async (newOffset?: number) => {
    if (!selectedTable) return;
    setLoading(true);
    setError(null);
    const off = newOffset !== undefined ? newOffset : offset;
    try {
      const result = await api.fetchTableData(selectedTable, {
        limit: PAGE_SIZE, offset: off,
        code: codeFilter || undefined,
        start: startDate || undefined,
        end: endDate || undefined,
      });
      setData(result);
      setOffset(off);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [selectedTable, offset, codeFilter, startDate, endDate]);

  useEffect(() => {
    setOffset(0);
    fetchData(0);
  }, [selectedTable]);

  const totalPages = data ? Math.ceil(data.totalCount / PAGE_SIZE) : 0;
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  return (
    <div className="flex flex-col gap-3">
      {/* 控制栏 */}
      <div className="flex items-center gap-2 flex-wrap">
        <select value={selectedTable} onChange={(e) => onSelectTable(e.target.value)}
          className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-emerald-500/30">
          <option value="">-- 选择表 --</option>
          {tables.map((t) => (
            <option key={t.name} value={t.name}>{t.name}</option>
          ))}
        </select>

        <input type="text" placeholder="标的代码过滤..." value={codeFilter}
          onChange={(e) => setCodeFilter(e.target.value)}
          className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-emerald-500/30 w-28" />

        <input type="datetime-local" value={startDate}
          onChange={(e) => setStartDate(e.target.value)}
          className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-emerald-500/30"
          title="开始时间" />

        <input type="datetime-local" value={endDate}
          onChange={(e) => setEndDate(e.target.value)}
          className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-emerald-500/30"
          title="结束时间" />

        <button onClick={() => { setOffset(0); fetchData(0); }}
          className="flex items-center gap-1 px-2 py-1.5 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 border border-emerald-500/20 rounded text-[10px] font-bold transition-colors">
          <Search className="h-3 w-3" /> 查询
        </button>
      </div>

      {/* 分页信息 */}
      {data && (
        <div className="flex items-center justify-between text-[10px] text-zinc-500 font-mono">
          <span>共 {data.totalCount.toLocaleString()} 行 | 第 {currentPage}/{totalPages || 1} 页</span>
          <div className="flex items-center gap-1">
            <button onClick={() => fetchData(Math.max(0, offset - PAGE_SIZE))}
              disabled={offset === 0 || loading}
              className="p-1 rounded hover:bg-white/5 disabled:opacity-30 transition-colors">
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <button onClick={() => fetchData(offset + PAGE_SIZE)}
              disabled={offset + PAGE_SIZE >= data.totalCount || loading}
              className="p-1 rounded hover:bg-white/5 disabled:opacity-30 transition-colors">
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* 错误 */}
      {error && (
        <div className="text-[11px] text-rose-400 bg-rose-500/10 border border-rose-500/20 p-2 rounded">{error}</div>
      )}

      {/* 数据表 */}
      <div className="overflow-auto border border-white/5 rounded-lg max-h-[55vh]">
        {loading ? (
          <div className="flex items-center justify-center py-12"><Spinner /></div>
        ) : data && data.rows.length > 0 ? (
          <table className="w-full text-[10px] font-mono">
            <thead className="bg-zinc-900/60 text-zinc-400 sticky top-0">
              <tr>
                {data.columns.map((col) => (
                  <th key={col} className="text-left px-2 py-1.5 whitespace-nowrap">{col}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {data.rows.map((row, i) => (
                <tr key={i} className="hover:bg-white/5 transition-colors">
                  {data.columns.map((col) => (
                    <td key={col} className="px-2 py-1 text-zinc-400 whitespace-nowrap max-w-xs truncate">
                      {String(row[col] ?? '')}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div className="flex items-center justify-center py-12 text-zinc-600 text-[11px]">
            {selectedTable ? '无数据' : '请选择一张表'}
          </div>
        )}
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// Tab 3: 历史数据拉取
// ═══════════════════════════════════════════

const HistoricalFetcher: React.FC = () => {
  // K线拉取表单
  const [klCode, setKlCode] = useState('US.QQQ');
  const [klCustomCode, setKlCustomCode] = useState('');
  const [klType, setKlType] = useState('K_1M');
  const [klStart, setKlStart] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() - 7);
    return d.toISOString().slice(0, 10);
  });
  const [klEnd, setKlEnd] = useState(() => new Date().toISOString().slice(0, 10));
  const [klSession, setKlSession] = useState('RTH');

  // 配额
  const [quota, setQuota] = useState<KlineQuotaResponse | null>(null);
  const [quotaLoading, setQuotaLoading] = useState(false);

  // 拉取状态
  const [task, setTask] = useState<FetchTaskStatus | null>(null);
  const [fetchLoading, setFetchLoading] = useState(false);
  const [pollTimer, setPollTimer] = useState<ReturnType<typeof setInterval> | null>(null);

  // 期权链
  const [ocCode, setOcCode] = useState('US.QQQ');
  const [ocLoading, setOcLoading] = useState(false);
  const [ocResult, setOcResult] = useState<string | null>(null);

  const actualCode = klCustomCode.trim() || klCode;

  // 查询配额
  const handleQueryQuota = async () => {
    setQuotaLoading(true);
    try {
      const result = await api.fetchKlineQuota();
      setQuota(result);
    } catch (e: any) {
      setQuota({ connected: false, error: e.message });
    } finally {
      setQuotaLoading(false);
    }
  };

  // 拉取 K线
  const handleFetchKline = async () => {
    setFetchLoading(true);
    setTask({ taskId: '', status: 'PENDING', code: actualCode, start: klStart, end: klEnd, ktype: klType, totalFetched: 0, message: '提交中...' });
    try {
      const result = await api.triggerFetchKline({
        code: actualCode,
        start: klStart,
        end: klEnd,
        ktype: klType,
        session: klSession,
      });
      setTask(result);

      // 轮询进度
      if (result.status === 'PENDING' || result.status === 'RUNNING') {
        const timer = setInterval(async () => {
          try {
            const status = await api.fetchKlineTaskStatus(result.taskId);
            setTask(status);
            if (status.status === 'SUCCESS' || status.status === 'FAILED') {
              clearInterval(timer);
              setPollTimer(null);
            }
          } catch {
            clearInterval(timer);
            setPollTimer(null);
          }
        }, 1500);
        setPollTimer(timer);
      }
    } catch (e: any) {
      setTask(prev => prev ? { ...prev, status: 'FAILED', message: e.message } : null);
    } finally {
      setFetchLoading(false);
    }
  };

  // 拉取期权链
  const handleFetchOptionChain = async () => {
    setOcLoading(true);
    setOcResult(null);
    try {
      const result = await api.triggerFetchOptionChain(ocCode);
      setOcResult(result.success
        ? `✅ 成功！拉取 ${result.contracts} 个合约，写入 ${result.inserted || 0} 条快照到 market_quotes_history`
        : `❌ ${result.message}`);
    } catch (e: any) {
      setOcResult(`❌ 错误: ${e.message}`);
    } finally {
      setOcLoading(false);
    }
  };

  // 清理定时器
  useEffect(() => {
    return () => {
      if (pollTimer) clearInterval(pollTimer);
    };
  }, [pollTimer]);

  return (
    <div className="flex flex-col gap-6">
      {/* ── K线拉取区域 ── */}
      <div className="glass-panel p-4">
        <h3 className="text-sm font-bold text-zinc-200 mb-4 flex items-center gap-2">
          <TrendingUp className="h-4 w-4 text-emerald-400" />
          历史 K 线拉取
        </h3>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-3">
          {/* 标的 */}
          <div className="flex flex-col gap-1">
            <label className="text-[10px] text-zinc-500 font-mono">标的</label>
            <select value={klCode} onChange={(e) => { setKlCode(e.target.value); setKlCustomCode(''); }}
              className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-emerald-500/30">
              {TICKER_PRESETS.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <input type="text" placeholder="或自定义 US.XXX" value={klCustomCode}
              onChange={(e) => setKlCustomCode(e.target.value)}
              className="bg-zinc-900 border border-white/10 px-2 py-1 rounded text-zinc-300 text-[10px] font-mono outline-none focus:border-emerald-500/30 mt-0.5" />
          </div>

          {/* K线周期 */}
          <div className="flex flex-col gap-1">
            <label className="text-[10px] text-zinc-500 font-mono">K 线周期</label>
            <select value={klType} onChange={(e) => setKlType(e.target.value)}
              className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-emerald-500/30">
              {KTYPE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </div>

          {/* 日期 */}
          <div className="flex flex-col gap-1">
            <label className="text-[10px] text-zinc-500 font-mono">开始日期</label>
            <input type="date" value={klStart} onChange={(e) => setKlStart(e.target.value)}
              className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-emerald-500/30" />
          </div>
          <div className="flex flex-col gap-1">
            <label className="text-[10px] text-zinc-500 font-mono">结束日期</label>
            <input type="date" value={klEnd} onChange={(e) => setKlEnd(e.target.value)}
              className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-emerald-500/30" />
          </div>
        </div>

        {/* 时段选择 + 按钮 */}
        <div className="flex items-center gap-3 mb-3">
          <div className="flex items-center gap-1 text-[10px] text-zinc-500">
            <Clock className="h-3 w-3" />
            交易时段:
          </div>
          <select value={klSession} onChange={(e) => setKlSession(e.target.value)}
            className="bg-zinc-900 border border-white/10 px-2 py-1 rounded text-zinc-300 text-[10px] font-mono outline-none focus:border-emerald-500/30">
            <option value="RTH">Regular (RTH)</option>
            <option value="ETH">Extended (ETH)</option>
            <option value="ALL">All</option>
          </select>

          <div className="flex items-center gap-1 ml-auto">
            <button onClick={handleQueryQuota} disabled={quotaLoading}
              className="px-2.5 py-1.5 bg-zinc-500/10 hover:bg-zinc-500/20 text-zinc-400 border border-zinc-500/20 rounded text-[10px] font-bold transition-colors disabled:opacity-30">
              {quotaLoading ? <Spinner size={12} /> : '配额'}
            </button>
            <button onClick={handleFetchKline} disabled={fetchLoading || !actualCode}
              className="px-3 py-1.5 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 border border-emerald-500/20 rounded text-[10px] font-bold transition-all active:scale-[0.98] disabled:opacity-30">
              {fetchLoading ? <Spinner size={12} /> : '拉取并入库'}
            </button>
          </div>
        </div>

        {/* 配额信息 */}
        {quota && (
          <div className="text-[10px] font-mono text-zinc-500 mb-2 p-2 bg-zinc-900/60 rounded border border-white/5">
            {quota.quota ? (
              `K线配额: 已用 ${quota.quota.used} / 总计 ${quota.quota.total} (剩余 ${quota.quota.remain})`
            ) : quota.message || quota.error || '无法获取配额'}
          </div>
        )}

        {/* 拉取进度 */}
        {task && (
          <div className="p-3 bg-zinc-900/60 rounded border border-white/5">
            <div className="flex items-center justify-between mb-1">
              <span className="text-[11px] font-bold text-zinc-300">
                {task.status === 'PENDING' || task.status === 'RUNNING' ? '🔄 拉取中...' :
                 task.status === 'SUCCESS' ? '✅ 完成' : '❌ 失败'}
              </span>
              <Badge label={task.status} color={
                task.status === 'SUCCESS' ? 'emerald' :
                task.status === 'FAILED' ? 'rose' : 'amber'
              } />
            </div>
            <p className="text-[10px] text-zinc-500 font-mono">{task.message}</p>
            {task.totalFetched > 0 && (
              <div className="mt-1 text-[10px] text-emerald-400 font-mono">
                已入库: {task.totalFetched.toLocaleString()} 条
              </div>
            )}
            {(task.status === 'PENDING' || task.status === 'RUNNING') && (
              <div className="mt-2 h-1 bg-zinc-800 rounded-full overflow-hidden">
                <div className="h-full bg-emerald-500 animate-pulse rounded-full" style={{ width: '60%' }} />
              </div>
            )}
          </div>
        )}
      </div>

      {/* ── 期权链快照区域 ── */}
      <div className="glass-panel p-4">
        <h3 className="text-sm font-bold text-zinc-200 mb-4 flex items-center gap-2">
          <Table2 className="h-4 w-4 text-amber-400" />
          期权链快照拉取
        </h3>

        <div className="flex items-center gap-3">
          <div className="flex flex-col gap-1 flex-1 max-w-xs">
            <label className="text-[10px] text-zinc-500 font-mono">正股标的</label>
            <select value={ocCode} onChange={(e) => setOcCode(e.target.value)}
              className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded text-zinc-300 text-[11px] font-mono outline-none focus:border-amber-500/30">
              {TICKER_PRESETS.slice(0, 4).map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          <button onClick={handleFetchOptionChain} disabled={ocLoading}
            className="self-end px-3 py-1.5 bg-amber-500/10 hover:bg-amber-500/20 text-amber-400 border border-amber-500/20 rounded text-[10px] font-bold transition-all active:scale-[0.98] disabled:opacity-30">
            {ocLoading ? <Spinner size={12} /> : '拉取期权链快照'}
          </button>
        </div>

        {ocResult && (
          <div className={`mt-2 p-2 rounded text-[10px] font-mono border ${
            ocResult.startsWith('✅')
              ? 'bg-emerald-500/5 border-emerald-500/20 text-emerald-400'
              : 'bg-rose-500/5 border-rose-500/20 text-rose-400'
          }`}>
            {ocResult}
          </div>
        )}

        <p className="text-[9px] text-zinc-600 mt-2 leading-relaxed">
          拉取当前所有期权链合约的市场快照（权利金、OI、IV、Greeks），存入 market_quotes_history 表。
        </p>
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// 主页面
// ═══════════════════════════════════════════

type DataTab = 'overview' | 'browse' | 'fetch';

const DataManagerPage: React.FC = () => {
  const [activeTab, setActiveTab] = useState<DataTab>('overview');
  const [tables, setTables] = useState<TableInfo[]>([]);
  const [stats, setStats] = useState<DbStatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [browseTable, setBrowseTable] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [tablesRes, statsRes] = await Promise.all([
        api.fetchTables(),
        api.fetchDbStats(),
      ]);
      setTables(tablesRes.tables);
      setStats(statsRes);
    } catch (e) {
      console.error('Failed to load DB data:', e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleBrowse = (tableName: string) => {
    setBrowseTable(tableName);
    setActiveTab('browse');
  };

  const tabClass = (tab: DataTab) =>
    `px-3 py-1.5 rounded text-[11px] font-bold transition-colors border ${
      activeTab === tab
        ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/30'
        : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border-transparent'
    }`;

  return (
    <div className="h-full overflow-y-auto p-4">
      <div className="max-w-7xl mx-auto">
        {/* Header */}
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-3">
            <Database className="h-5 w-5 text-emerald-400" />
            <h1 className="text-base font-bold text-zinc-200">数据管理</h1>
          </div>
          <div className="flex items-center gap-1">
            <button onClick={() => setActiveTab('overview')} className={tabClass('overview')}>
              <Table2 className="h-3 w-3 inline mr-1" />表概览
            </button>
            <button onClick={() => setActiveTab('browse')} className={tabClass('browse')}>
              <Search className="h-3 w-3 inline mr-1" />数据浏览
            </button>
            <button onClick={() => setActiveTab('fetch')} className={tabClass('fetch')}>
              <Download className="h-3 w-3 inline mr-1" />历史拉取
            </button>
          </div>
        </div>

        {/* Tab Content */}
        {activeTab === 'overview' && (
          <TableOverview
            tables={tables}
            stats={stats}
            loading={loading}
            onRefresh={loadData}
            onBrowse={handleBrowse}
          />
        )}

        {activeTab === 'browse' && (
          <DataBrowser
            tables={tables}
            selectedTable={browseTable}
            onSelectTable={setBrowseTable}
          />
        )}

        {activeTab === 'fetch' && <HistoricalFetcher />}
      </div>
    </div>
  );
};

export default DataManagerPage;
