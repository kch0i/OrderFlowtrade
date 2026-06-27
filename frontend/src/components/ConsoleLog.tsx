import React, { useState, useMemo } from 'react';
import { LogPayload } from '../hooks/useWebSocket';
import { Terminal, Search, Copy, Check, Trash2, SlidersHorizontal, Info, ShieldAlert, Cpu } from 'lucide-react';

interface ConsoleLogProps {
  logs: LogPayload[];
  onClear: () => void;
}

export const ConsoleLog: React.FC<ConsoleLogProps> = ({ logs, onClear }) => {
  const [activeTab, setActiveTab] = useState<'SYSTEM' | 'COMMUNICATION'>('SYSTEM');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [levelFilter, setLevelFilter] = useState<string>('ALL');
  const [modalContent, setModalContent] = useState<string | null>(null);
  const [copied, setCopied] = useState<boolean>(false);

  const filteredLogs = useMemo(() => {
    return logs.filter(log => {
      // 1. Tab segment channel filters
      const isComm = ['FUTU', 'WECHAT', 'LLM'].includes(log.module);
      if (activeTab === 'SYSTEM' && isComm) return false;
      if (activeTab === 'COMMUNICATION' && !isComm) return false;

      // 2. Search term filters
      if (searchTerm && !log.message.toLowerCase().includes(searchTerm.toLowerCase())) return false;

      // 3. Log Level filters
      if (levelFilter !== 'ALL' && log.level !== levelFilter) return false;

      return true;
    });
  }, [logs, activeTab, searchTerm, levelFilter]);

  const handleTraceClick = (traceData: string) => {
    try {
      // Attempt to auto-beautify JSON strings
      const parsed = JSON.parse(traceData);
      setModalContent(JSON.stringify(parsed, null, 2));
    } catch {
      setModalContent(traceData); // Plain text fallback
    }
  };

  const handleCopy = () => {
    if (!modalContent) return;
    navigator.clipboard.writeText(modalContent);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const getLevelColor = (level: string) => {
    switch (level) {
      case 'ERROR': return 'text-rose-400 bg-rose-500/10 border-rose-500/20';
      case 'WARN': return 'text-amber-400 bg-amber-500/10 border-amber-500/20';
      case 'INFO': return 'text-emerald-400 bg-emerald-500/10 border-emerald-500/20';
      default: return 'text-zinc-500 bg-zinc-500/10 border-zinc-500/20';
    }
  };

  const getModuleIcon = (module: string) => {
    switch (module) {
      case 'SYSTEM':
      case 'MATH':
      case 'DUCKDB':
        return <Cpu className="h-3 w-3 inline text-zinc-400 mr-1" />;
      case 'LLM':
      case 'WECHAT':
      case 'FUTU':
        return <Info className="h-3 w-3 inline text-amber-400 mr-1" />;
      default:
        return null;
    }
  };

  return (
    <div className="bg-zinc-950/40 border border-white/10 rounded-xl backdrop-blur-md flex flex-col h-[400px] font-mono text-sm overflow-hidden shadow-[0_0_30px_rgba(0,0,0,0.6)]">
      {/* Console Top Header Controls */}
      <div className="bg-zinc-900/50 px-4 py-2 border-b border-white/5 flex flex-wrap justify-between items-center gap-3">
        <div className="flex gap-2">
          <button 
            onClick={() => setActiveTab('SYSTEM')}
            className={`px-3 py-1.5 rounded-lg font-bold transition-all text-sm font-outfit flex items-center gap-1.5 ${
              activeTab === 'SYSTEM' 
                ? 'bg-zinc-800 text-zinc-100 border border-white/10 shadow-lg' 
                : 'text-zinc-400 hover:text-zinc-200 border border-transparent'
            }`}
          >
            <Cpu className="h-3.5 w-3.5" /> 💻 系统主运行流
          </button>
          <button 
            onClick={() => setActiveTab('COMMUNICATION')}
            className={`px-3 py-1.5 rounded-lg font-bold transition-all text-sm font-outfit flex items-center gap-1.5 ${
              activeTab === 'COMMUNICATION' 
                ? 'bg-zinc-800 text-zinc-100 border border-white/10 shadow-lg' 
                : 'text-zinc-400 hover:text-zinc-200 border border-transparent'
            }`}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" /> 📡 通讯/推送诊断流
          </button>
        </div>

        <div className="flex items-center gap-3">
          {/* Level Filter Dropdown */}
          <select 
            value={levelFilter} onChange={(e) => setLevelFilter(e.target.value)}
            className="bg-zinc-900 border border-white/10 px-2 py-1.5 rounded-lg text-zinc-300 outline-none text-[12px] font-mono cursor-pointer hover:border-white/20 transition-colors"
          >
            <option value="ALL">ALL LEVELS</option>
            <option value="INFO">INFO</option>
            <option value="WARN">WARN</option>
            <option value="ERROR">ERROR</option>
          </select>
          
          {/* Search Logs Input */}
          <div className="relative flex items-center">
            <Search className="absolute left-2.5 h-3.5 w-3.5 text-zinc-500" />
            <input 
              type="text" placeholder="搜索日志内容..." value={searchTerm} onChange={(e) => setSearchTerm(e.target.value)}
              className="bg-zinc-900 border border-white/10 pl-8 pr-3 py-1.5 rounded-lg text-zinc-300 placeholder-zinc-500 outline-none w-48 text-[12px] hover:border-white/20 focus:border-emerald-500/30 transition-all font-mono"
            />
          </div>

          {/* Clear Button */}
          <button 
            onClick={onClear} 
            className="text-zinc-400 hover:text-rose-400 border border-white/5 hover:border-rose-500/30 px-3 py-1.5 rounded-lg transition-all flex items-center gap-1.5 active:scale-95"
          >
            <Trash2 className="h-3.5 w-3.5" /> 清空
          </button>
        </div>
      </div>

      {/* Scrolling logs container */}
      <div className="flex-1 overflow-y-auto p-4 space-y-1.5 scrollbar-thin scrollbar-thumb-zinc-800 scrollbar-track-transparent">
        {filteredLogs.map((log) => (
          <div key={log.id} className="flex items-start gap-2.5 hover:bg-white/5 py-1 px-1.5 rounded-lg transition-colors group">
            <span className="text-zinc-500 select-none font-mono">[{log.timestamp.includes('T') ? log.timestamp.split('T')[1].substring(0, 12) : log.timestamp}]</span>
            <span className={`px-1.5 py-0.5 rounded border text-[10px] font-bold font-mono tracking-wide ${getLevelColor(log.level)}`}>
              {log.level}
            </span>
            <span className="text-zinc-400 select-none font-mono flex items-center">
              {getModuleIcon(log.module)}&lt;{log.module}&gt;
            </span>
            <span className="text-zinc-200 flex-1 break-all select-text font-mono leading-relaxed">{log.message}</span>
            {log.traceData && (
              <button 
                onClick={() => handleTraceClick(log.traceData!)}
                className="text-[11px] text-amber-400 hover:text-amber-300 font-bold bg-amber-500/10 hover:bg-amber-500/20 px-2 py-1 rounded border border-amber-500/20 hover:border-amber-400/40 cursor-pointer transition-all ml-2"
              >
                🔍 调试探针
              </button>
            )}
          </div>
        ))}
        {filteredLogs.length === 0 && (
          <div className="flex flex-col items-center justify-center text-zinc-600 italic py-16 gap-2">
            <Terminal className="h-6 w-6 text-zinc-700" />
            <span>暂无符合过滤条件的日志输出</span>
          </div>
        )}
      </div>

      {/* Trace Probe Modal */}
      {modalContent && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-md flex items-center justify-center z-[999] p-6 animate-fade-in">
          <div className="bg-zinc-950 border border-zinc-800 rounded-xl w-full max-w-4xl max-h-[85vh] flex flex-col shadow-[0_0_50px_rgba(0,0,0,0.8)] overflow-hidden">
            <div className="bg-zinc-900/80 px-5 py-3 border-b border-zinc-800 flex justify-between items-center">
              <h4 className="text-zinc-200 font-semibold text-sm flex items-center gap-2 font-outfit">
                <ShieldAlert className="h-4 w-4 text-amber-500" />
                <span>📡 交互式通讯探针 - 原始通信报文及 LLM Prompt 分析</span>
              </h4>
              <div className="flex items-center gap-2">
                <button 
                  onClick={handleCopy}
                  className="bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-white px-3 py-1.5 rounded-lg text-[12px] font-bold transition-colors flex items-center gap-1.5 active:scale-95"
                >
                  {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                  {copied ? "已复制" : "一键复制"}
                </button>
                <button 
                  onClick={() => setModalContent(null)}
                  className="bg-rose-500/20 hover:bg-rose-500 text-rose-400 hover:text-white border border-rose-500/30 px-3 py-1.5 rounded-lg text-[12px] font-bold transition-all active:scale-95"
                >
                  关闭
                </button>
              </div>
            </div>
            <div className="flex-1 overflow-auto p-5 bg-black/40">
              <pre className="text-[12px] text-emerald-400 leading-relaxed font-mono whitespace-pre-wrap select-all">
                {modalContent}
              </pre>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
