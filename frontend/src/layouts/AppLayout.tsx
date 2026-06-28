import React from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import { FutuStatus } from '../components/FutuStatus';
import { useWS } from '../contexts/WebSocketContext';
import { BarChart3, Database, TrendingUp, CandlestickChart, FileText, Zap, AlertTriangle } from 'lucide-react';

export const AppLayout: React.FC = () => {
  const ws = useWS();

  return (
    <div className="h-screen bg-slate-950 text-zinc-100 flex flex-col selection:bg-emerald-500/20 overflow-hidden">
      {/* ═══ Navigation Bar ═══ */}
      <nav className="shrink-0 flex items-center justify-between h-10 px-4 border-b border-white/5 bg-zinc-950/80 backdrop-blur-md">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <div className="h-2 w-2 rounded-full bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.6)]" />
            <span className="text-[12px] font-black tracking-wider text-zinc-200">QQQ GEX TRADE</span>
          </div>

          {/* Route Tabs */}
          <div className="flex items-center gap-1 ml-4">
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                `flex items-center gap-1.5 px-3 py-1 rounded text-[11px] font-bold transition-colors ${
                  isActive
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                    : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
                }`
              }
            >
              <BarChart3 className="h-3 w-3" />
              实时面板
            </NavLink>
            <NavLink
              to="/analytics"
              className={({ isActive }) =>
                `flex items-center gap-1.5 px-3 py-1 rounded text-[11px] font-bold transition-colors ${
                  isActive
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                    : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
                }`
              }
            >
              <TrendingUp className="h-3 w-3" />
              交易分析
            </NavLink>
            <NavLink
              to="/charts"
              className={({ isActive }) =>
                `flex items-center gap-1.5 px-3 py-1 rounded text-[11px] font-bold transition-colors ${
                  isActive
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                    : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
                }`
              }
            >
              <CandlestickChart className="h-3 w-3" />
              历史图表
            </NavLink>
            <NavLink
              to="/data"
              className={({ isActive }) =>
                `flex items-center gap-1.5 px-3 py-1 rounded text-[11px] font-bold transition-colors ${
                  isActive
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                    : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
                }`
              }
            >
              <Database className="h-3 w-3" />
              数据管理
            </NavLink>
            <NavLink
              to="/options-flow"
              className={({ isActive }) =>
                `flex items-center gap-1.5 px-3 py-1 rounded text-[11px] font-bold transition-colors ${
                  isActive
                    ? 'bg-rose-500/20 text-rose-400 border border-rose-500/30'
                    : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
                }`
              }
            >
              <AlertTriangle className="h-3 w-3" />
              期权异动
            </NavLink>
            <NavLink
              to="/backtest"
              className={({ isActive }) =>
                `flex items-center gap-1.5 px-3 py-1 rounded text-[11px] font-bold transition-colors ${
                  isActive
                    ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                    : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
                }`
              }
            >
              <Zap className="h-3 w-3" />
              回测验证
            </NavLink>
            <NavLink
              to="/reviews"
              className={({ isActive }) =>
                `flex items-center gap-1.5 px-3 py-1 rounded text-[11px] font-bold transition-colors ${
                  isActive
                    ? 'bg-purple-500/20 text-purple-400 border border-purple-500/30'
                    : 'text-zinc-500 hover:text-zinc-300 hover:bg-white/5 border border-transparent'
                }`
              }
            >
              <FileText className="h-3 w-3" />
              AI复盘
            </NavLink>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <FutuStatus status={ws.status} lastHeartbeatTime={null} reconnectCount={0} />
          <span className="text-[10px] text-zinc-500 hidden sm:inline">LAN :5173</span>
        </div>
      </nav>

      {/* ═══ Page Content ═══ */}
      <div className="flex-1 overflow-hidden">
        <Outlet />
      </div>
    </div>
  );
};
