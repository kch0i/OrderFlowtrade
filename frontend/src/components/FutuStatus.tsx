import React from 'react';
import { ConnectionStatus } from '../hooks/useWebSocket';

interface FutuStatusProps {
  status: ConnectionStatus;
  lastHeartbeatTime: string | null;
  reconnectCount: number;
}

export const FutuStatus: React.FC<FutuStatusProps> = ({ status, lastHeartbeatTime, reconnectCount }) => {
  const getBadgeStyles = () => {
    switch (status) {
      case 'CONNECTED':
        return 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30 shadow-[0_0_15px_rgba(16,185,129,0.25)] animate-pulse';
      case 'RECONNECTING':
        return 'bg-amber-500/10 text-amber-400 border-amber-500/30 shadow-[0_0_15px_rgba(245,158,11,0.25)] animate-[pulse_1s_infinite]';
      case 'DISCONNECTED':
        return 'bg-rose-500/10 text-rose-400 border-rose-500/30 shadow-[0_0_15px_rgba(239,68,68,0.25)]';
    }
  };

  const getStatusText = () => {
    switch (status) {
      case 'CONNECTED': return '🟢 Futu: 在线';
      case 'RECONNECTING': return '🟡 Futu: 补连中';
      case 'DISCONNECTED': return '🔴 Futu: 断开';
    }
  };

  return (
    <div className="relative group">
      <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full border text-sm font-mono font-bold transition-all duration-300 backdrop-blur-md cursor-help ${getBadgeStyles()}`}>
        <span className="relative flex h-2 w-2">
          {status === 'CONNECTED' && (
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
          )}
          <span className={`relative inline-flex rounded-full h-2 w-2 ${status === 'CONNECTED' ? 'bg-emerald-400' : status === 'RECONNECTING' ? 'bg-amber-400' : 'bg-rose-400'}`}></span>
        </span>
        {getStatusText()}
      </div>

      {/* Popover on Hover */}
      <div className="absolute right-0 top-10 w-64 bg-slate-900/95 border border-white/10 p-4 rounded-lg backdrop-blur-xl shadow-2xl opacity-0 scale-95 origin-top-right group-hover:opacity-100 group-hover:scale-100 transition-all duration-200 pointer-events-none z-50">
        <h4 className="text-zinc-100 font-semibold text-sm mb-2 border-b border-white/5 pb-1">Futu OpenD 连接诊断</h4>
        <div className="space-y-1.5 text-[11px] font-mono">
          <div className="flex justify-between">
            <span className="text-zinc-400">长连物理状态:</span>
            <span className={status === 'CONNECTED' ? 'text-emerald-400 font-bold' : status === 'RECONNECTING' ? 'text-amber-400 font-bold' : 'text-rose-400 font-bold'}>{status}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-zinc-400">最后收包时刻:</span>
            <span className="text-zinc-200">
              {lastHeartbeatTime 
                ? lastHeartbeatTime.includes('T') 
                  ? lastHeartbeatTime.split('T')[1].substring(0, 12) 
                  : lastHeartbeatTime 
                : 'N/A'}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-zinc-400">故障重连次数:</span>
            <span className="text-amber-400">{reconnectCount}</span>
          </div>
        </div>
      </div>
    </div>
  );
};
