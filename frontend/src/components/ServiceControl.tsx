import React from 'react';
import { Power, Loader2 } from 'lucide-react';
import { ServiceStatusMap } from '../hooks/useWebSocket';

interface ServiceControlProps {
  status: ServiceStatusMap | null;
  onStart: (serviceId: string) => void;
  onStop: (serviceId: string) => void;
}

const SERVICE_META: Record<string, { name: string; desc: string }> = {
  futu_connection: { name: '富途行情', desc: 'Futu OpenD 连接 + 数据订阅' },
  gex_calculation: { name: 'GEX 剖面', desc: 'Gamma 敞口计算 & 广播' },
  metrics_calculation: { name: '微观指标', desc: 'OFI / OBI / VPIN / CVD' },
};

const statusConfig = (s: string | undefined) => {
  switch (s) {
    case 'running':   return { dot: 'bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.6)]', label: '运行中', labelColor: 'text-emerald-400' };
    case 'starting':  return { dot: 'bg-amber-500 animate-pulse', label: '启动中', labelColor: 'text-amber-400' };
    case 'stopping':  return { dot: 'bg-amber-500 animate-pulse', label: '停止中', labelColor: 'text-amber-400' };
    case 'error':     return { dot: 'bg-rose-500', label: '异常', labelColor: 'text-rose-400' };
    default:          return { dot: 'bg-zinc-600', label: '已停止', labelColor: 'text-zinc-500' };
  }
};

export const ServiceControl: React.FC<ServiceControlProps> = ({ status, onStart, onStop }) => {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center gap-1.5 text-[11px] text-zinc-500 font-mono mb-0.5">
        <Power className="h-3 w-3 text-amber-400" />
        服务开关
      </div>

      {Object.entries(SERVICE_META).map(([id, meta]) => {
        const current = status?.[id];
        const cfg = statusConfig(current);

        return (
          <div key={id}
            className={`flex items-center justify-between px-2 py-1.5 rounded border bg-zinc-900/60 transition-all ${
              current === 'running' ? 'border-emerald-500/20' :
              current === 'error' ? 'border-rose-500/20' :
              'border-zinc-800'
            }`}
          >
            <div className="flex items-center gap-2 min-w-0">
              <div className={`h-2 w-2 rounded-full shrink-0 ${cfg.dot}`} />
              <div className="min-w-0">
                <div className="text-[10px] text-zinc-300 font-bold truncate">{meta.name}</div>
                <div className="text-[8px] text-zinc-500 truncate">{meta.desc}</div>
              </div>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <span className={`text-[9px] font-mono ${cfg.labelColor}`}>{cfg.label}</span>

              {current === 'running' ? (
                <button
                  onClick={() => onStop(id)}
                  className="px-1.5 py-0.5 rounded text-[8px] font-bold bg-rose-500/10 text-rose-400 border border-rose-500/20 hover:bg-rose-500/20 transition-colors"
                >
                  停止
                </button>
              ) : current === 'starting' || current === 'stopping' ? (
                <Loader2 className="h-3 w-3 text-amber-400 animate-spin" />
              ) : (
                <button
                  onClick={() => onStart(id)}
                  className="px-1.5 py-0.5 rounded text-[8px] font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 hover:bg-emerald-500/20 transition-colors"
                >
                  启动
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
};
