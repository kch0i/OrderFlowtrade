import React, { useRef, useEffect } from 'react';
import { StepperPayload } from '../hooks/useWebSocket';
import { Terminal, CheckCircle2, Play, AlertCircle, Loader } from 'lucide-react';

interface StepperPanelProps {
  stepper: StepperPayload | null;
  subLogs: string[]; // Incremental diagnostic sub-logs collected globally in App.tsx
}

export const StepperPanel: React.FC<StepperPanelProps> = ({ stepper, subLogs }) => {
  const terminalEndRef = useRef<HTMLDivElement | null>(null);

  // Auto scroll sub-logs terminal window to bottom as new items arrive
  useEffect(() => {
    if (terminalEndRef.current) {
      terminalEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [subLogs]);

  if (!stepper || stepper.status === 'PENDING') return null;

  const getStatusBorder = () => {
    switch (stepper.status) {
      case 'SUCCESS':
        return 'border-emerald-500/30 shadow-[0_0_20px_rgba(16,185,129,0.15)] bg-emerald-950/5';
      case 'FAILED':
        return 'border-rose-500/30 shadow-[0_0_20px_rgba(239,68,68,0.15)] bg-rose-950/5';
      case 'RUNNING':
        return 'border-amber-500/30 shadow-[0_0_20px_rgba(245,158,11,0.15)] bg-amber-950/5';
      default:
        return 'border-white/10';
    }
  };

  const getStatusBadge = () => {
    switch (stepper.status) {
      case 'SUCCESS':
        return (
          <span className="text-[11px] bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 px-2 py-0.5 rounded font-bold flex items-center gap-1">
            <CheckCircle2 className="h-3 w-3" /> TASK SUCCESS
          </span>
        );
      case 'FAILED':
        return (
          <span className="text-[11px] bg-rose-500/10 text-rose-400 border border-rose-500/30 px-2 py-0.5 rounded font-bold flex items-center gap-1">
            <AlertCircle className="h-3 w-3" /> TASK FAILED
          </span>
        );
      case 'RUNNING':
        return (
          <span className="text-[11px] bg-amber-500/10 text-amber-400 border border-amber-500/30 px-2 py-0.5 rounded font-bold flex items-center gap-1 animate-pulse">
            <Loader className="h-3 w-3 animate-spin" /> IN PROGRESS
          </span>
        );
      default:
        return null;
    }
  };

  return (
    <div className={`border p-5 rounded-xl backdrop-blur-md flex flex-col gap-4 font-mono transition-all duration-500 ${getStatusBorder()}`}>
      <div className="flex justify-between items-center border-b border-white/5 pb-2">
        <div className="flex items-center gap-2.5">
          <div className="p-1.5 bg-zinc-800/60 rounded-md border border-white/5 text-zinc-400">
            <Terminal className="h-3.5 w-3.5" />
          </div>
          <div className="flex flex-col">
            <h4 className="text-zinc-100 font-bold text-sm font-outfit">{stepper.taskName}</h4>
            <span className="text-[10px] text-zinc-500">ID: {stepper.taskId}</span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {getStatusBadge()}
          <span className="text-[11px] text-zinc-400 font-bold">Step {stepper.currentStep} of {stepper.totalSteps}</span>
        </div>
      </div>

      {/* Stepper Node Line */}
      <div className="flex items-center justify-between my-2 relative px-4">
        {/* Background Track Line */}
        <div className="absolute top-1/2 left-4 right-4 h-[2px] bg-zinc-800/80 -translate-y-1/2 z-0" />
        
        {/* Dynamic Glowing Progress Filler Line */}
        <div 
          className="absolute top-1/2 left-4 h-[2px] bg-gradient-to-r from-emerald-500 to-amber-500 -translate-y-1/2 z-0 transition-all duration-500" 
          style={{ 
            width: `${((stepper.currentStep - 1) / (stepper.totalSteps - 1)) * 100}%`,
            maxWidth: 'calc(100% - 32px)'
          }}
        />

        {Array.from({ length: stepper.totalSteps }).map((_, index) => {
          const stepNum = index + 1;
          const isFinished = stepNum < stepper.currentStep || stepper.status === 'SUCCESS';
          const isActive = stepNum === stepper.currentStep && stepper.status === 'RUNNING';
          const isFailed = stepNum === stepper.currentStep && stepper.status === 'FAILED';
          
          return (
            <div key={stepNum} className="flex flex-col items-center gap-1.5 z-10 relative">
              <div className={`w-6 h-6 rounded-full flex items-center justify-center text-[11px] font-bold border transition-all duration-300 ${
                isFinished 
                  ? 'bg-emerald-500 border-emerald-400 text-zinc-950 shadow-[0_0_12px_rgba(16,185,129,0.4)]'
                  : isFailed
                    ? 'bg-rose-500 border-rose-400 text-zinc-950 shadow-[0_0_12px_rgba(239,68,68,0.4)] animate-pulse'
                    : isActive 
                      ? 'bg-amber-500 border-amber-400 text-zinc-950 shadow-[0_0_12px_rgba(245,158,11,0.4)] animate-bounce'
                      : 'bg-zinc-900 border-zinc-700 text-zinc-500'
              }`}>
                {stepNum}
              </div>
            </div>
          );
        })}
      </div>

      {/* Playhead Instruction Label */}
      <div className="text-zinc-200 text-sm font-bold bg-zinc-950/65 py-2 px-3 rounded border border-white/5 flex items-center gap-2">
        <Play className="h-3 w-3 text-amber-400 fill-amber-400" />
        <span className="truncate">&gt;&gt;&gt; {stepper.stepMessage}</span>
      </div>

      {/* Terminal View for Diagnostic Logs */}
      <div className="flex flex-col gap-1.5">
        <span className="text-[11px] text-zinc-500 font-bold flex items-center gap-1">
          <span>子日志流式诊断窗 (Playwright / LLM Trace)</span>
        </span>
        <div className="h-[125px] overflow-y-auto bg-black/60 rounded border border-white/5 p-3 text-[11px] space-y-1.5 scrollbar-thin scrollbar-thumb-zinc-800 scrollbar-track-transparent">
          {subLogs.map((log, i) => (
            <div key={i} className="text-zinc-300 flex gap-2 font-mono">
              <span className="text-zinc-500 select-none">[{i+1}]</span>
              <span className="whitespace-pre-wrap leading-relaxed break-all select-text">{log}</span>
            </div>
          ))}
          {subLogs.length === 0 && (
            <div className="text-zinc-600 italic py-2">正在等待底层异步引擎输出日志报文...</div>
          )}
          <div ref={terminalEndRef} />
        </div>
      </div>
    </div>
  );
};
