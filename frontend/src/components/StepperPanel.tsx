import React, { useRef, useEffect } from 'react';
import { StepperPayload } from '../hooks/useWebSocket';
import { Terminal, CheckCircle2, Play, Loader, ChevronRight } from 'lucide-react';

interface StepperPanelProps {
  stepper: StepperPayload | null;
  subLogs: string[];
  compact?: boolean;
}

export const StepperPanel: React.FC<StepperPanelProps> = ({ stepper, subLogs, compact }) => {
  const terminalEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (terminalEndRef.current) {
      terminalEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [subLogs]);

  if (!stepper || stepper.status === 'PENDING') return null;

  // ── Status helpers ──
  const isRunning = stepper.status === 'RUNNING';
  const isSuccess = stepper.status === 'SUCCESS';
  const isFailed = stepper.status === 'FAILED';

  const statusAccent = isRunning ? 'amber' : isSuccess ? 'emerald' : isFailed ? 'rose' : 'zinc';

  const borderMap: Record<string, string> = {
    emerald: 'border-emerald-500/25',
    amber: 'border-amber-500/25',
    rose: 'border-rose-500/25',
    zinc: 'border-white/10',
  };

  const glowMap: Record<string, string> = {
    emerald: 'shadow-[0_0_16px_rgba(16,185,129,0.10)]',
    amber: 'shadow-[0_0_16px_rgba(245,158,11,0.12)]',
    rose: 'shadow-[0_0_16px_rgba(239,68,68,0.10)]',
    zinc: '',
  };

  // ── Step nodes rendering ──
  const renderStepNodes = () => {
    const steps = Array.from({ length: stepper.totalSteps }, (_, i) => i + 1);
    const progressPct = stepper.totalSteps > 1
      ? ((stepper.currentStep - 1) / (stepper.totalSteps - 1)) * 100
      : 0;

    return (
      <div className="relative flex items-center justify-between px-1">
        {/* Track line */}
        <div className="absolute left-2 right-2 top-1/2 h-[2px] bg-zinc-800/70 -translate-y-1/2 rounded-full" />

        {/* Progress fill line — clipped to finished steps */}
        <div
          className="absolute left-2 top-1/2 h-[2px] -translate-y-1/2 rounded-full transition-all duration-500"
          style={{
            width: `calc(${progressPct}% - ${progressPct > 0 && progressPct < 100 ? '8px' : '0px'})`,
            background: `linear-gradient(90deg, #10b981, ${isRunning ? '#f59e0b' : '#10b981'})`,
          }}
        />

        {/* Step circles */}
        {steps.map((stepNum) => {
          const isFinished = stepNum < stepper.currentStep || isSuccess;
          const isActive = stepNum === stepper.currentStep;
          const isError = stepNum === stepper.currentStep && isFailed;

          let circleClass = 'bg-zinc-900 border-zinc-700 text-zinc-500';
          if (isFinished) {
            circleClass = 'bg-emerald-500/90 border-emerald-400 text-zinc-950 shadow-[0_0_10px_rgba(16,185,129,0.35)]';
          } else if (isError) {
            circleClass = 'bg-rose-500 border-rose-400 text-zinc-950 shadow-[0_0_10px_rgba(239,68,68,0.35)] animate-pulse';
          } else if (isActive) {
            circleClass = 'bg-amber-500 border-amber-400 text-zinc-950 shadow-[0_0_10px_rgba(245,158,11,0.35)]';
          }

          return (
            <div key={stepNum} className="relative z-10 flex flex-col items-center gap-1">
              <div
                className={`w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-bold border-2 transition-all duration-300 ${circleClass}`}
              >
                {isFinished && stepNum < stepper.currentStep ? (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                ) : isActive && isRunning ? (
                  <Loader className="h-3 w-3 animate-spin" />
                ) : (
                  stepNum
                )}
              </div>
              {/* Step label — show for current/active step */}
              {(isActive || steps.length <= 4) && (
                <span className={`text-[8px] font-bold whitespace-nowrap ${
                  isActive ? 'text-amber-400' : 'text-zinc-600'
                }`}>
                  {isActive ? '进行中' : isFinished ? '完成' : `Step${stepNum}`}
                </span>
              )}
            </div>
          );
        })}
      </div>
    );
  };

  // ── Compact card (sidebar) ──
  if (compact) {
    return (
      <div className={`border ${borderMap[statusAccent]} ${glowMap[statusAccent]} rounded-lg backdrop-blur-md flex flex-col overflow-hidden transition-all duration-300`}>
        {/* ── Header bar ── */}
        <div className={`px-3 py-2 flex items-center gap-2 border-b ${
          isRunning ? 'border-amber-500/10 bg-amber-500/[0.03]' :
          isSuccess ? 'border-emerald-500/10 bg-emerald-500/[0.03]' :
          'border-rose-500/10 bg-rose-500/[0.03]'
        }`}>
          {/* Status dot + title */}
          <div className="flex-1 min-w-0 flex items-center gap-2">
            <div className={`shrink-0 w-1.5 h-1.5 rounded-full ${
              isRunning ? 'bg-amber-500 animate-pulse' :
              isSuccess ? 'bg-emerald-500' : 'bg-rose-500'
            }`} />
            <span className="text-[11px] font-bold text-zinc-200 truncate">{stepper.taskName}</span>
          </div>
          {/* Step badge — compact, contained */}
          <div className="shrink-0 flex items-center gap-1">
            <span className={`text-[9px] font-bold font-mono px-1.5 py-0.5 rounded ${
              isSuccess ? 'bg-emerald-500/15 text-emerald-400' :
              isFailed ? 'bg-rose-500/15 text-rose-400' :
              'bg-amber-500/15 text-amber-400'
            }`}>
              {stepper.currentStep}/{stepper.totalSteps}
            </span>
          </div>
        </div>

        {/* ── Step nodes ── */}
        <div className="px-3 pt-2.5 pb-1">
          {renderStepNodes()}
        </div>

        {/* ── Current instruction ── */}
        <div className="px-3 pb-2">
          <div className="text-[10px] text-zinc-300 font-mono leading-relaxed bg-zinc-950/70 rounded px-2 py-1.5 border border-white/[0.04] flex items-start gap-1.5">
            <ChevronRight className="h-3 w-3 text-amber-400 shrink-0 mt-px" />
            <span className="break-all">{stepper.stepMessage}</span>
          </div>
        </div>

        {/* ── Terminal ── */}
        <div className="px-3 pb-2.5">
          <div className="flex items-center justify-between mb-1">
            <span className="text-[9px] text-zinc-500 font-mono">诊断日志</span>
            <Terminal className="h-2.5 w-2.5 text-zinc-600" />
          </div>
          <div className="h-[80px] overflow-y-auto bg-black/60 rounded border border-white/5 p-1.5 text-[9px] space-y-0.5 font-mono">
            {subLogs.map((log, i) => (
              <div key={i} className="text-zinc-400 flex gap-1.5 leading-relaxed">
                <span className="text-zinc-600 select-none shrink-0">[{i + 1}]</span>
                <span className="break-all">{log}</span>
              </div>
            ))}
            {subLogs.length === 0 && (
              <div className="text-zinc-600 italic p-1">等待日志输出...</div>
            )}
            <div ref={terminalEndRef} />
          </div>
        </div>
      </div>
    );
  }

  // ── Full-size card (standalone page) ──
  return (
    <div className={`border ${borderMap[statusAccent]} ${glowMap[statusAccent]} rounded-xl backdrop-blur-md flex flex-col p-5 gap-5 font-mono transition-all duration-300`}>
      {/* ── Header ── */}
      <div className="flex items-center justify-between border-b border-white/5 pb-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="p-1.5 bg-zinc-800/60 rounded-md border border-white/5 text-zinc-400 shrink-0">
            <Terminal className="h-4 w-4" />
          </div>
          <div className="flex flex-col min-w-0">
            <h4 className="text-zinc-100 font-bold text-[12px] truncate">{stepper.taskName}</h4>
            <span className="text-[9px] text-zinc-500 truncate">ID: {stepper.taskId}</span>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <span className={`text-[10px] font-bold px-2 py-1 rounded border ${
            isSuccess ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20' :
            isFailed ? 'bg-rose-500/10 text-rose-400 border-rose-500/20' :
            'bg-amber-500/10 text-amber-400 border-amber-500/20'
          }`}>
            {isSuccess ? '✓ 完成' : isFailed ? '✗ 失败' : isRunning ? '⟳ 运行中' : '待定'}
          </span>
          <span className="text-[10px] text-zinc-400 font-bold">
            Step {stepper.currentStep}/{stepper.totalSteps}
          </span>
        </div>
      </div>

      {/* ── Step nodes ── */}
      <div className="px-6">{renderStepNodes()}</div>

      {/* ── Instruction ── */}
      <div className="text-zinc-200 text-[11px] font-bold bg-zinc-950/65 py-2 px-3 rounded border border-white/5 flex items-center gap-2">
        <Play className="h-3 w-3 text-amber-400 fill-amber-400 shrink-0" />
        <span className="break-all">&gt;&gt;&gt; {stepper.stepMessage}</span>
      </div>

      {/* ── Terminal ── */}
      <div className="flex flex-col gap-1.5">
        <span className="text-[9px] text-zinc-500 font-bold">子日志流式诊断窗</span>
        <div className="h-[140px] overflow-y-auto bg-black/60 rounded border border-white/5 p-2 text-[9px] space-y-1 font-mono">
          {subLogs.map((log, i) => (
            <div key={i} className="text-zinc-300 flex gap-1.5 leading-relaxed">
              <span className="text-zinc-500 select-none shrink-0">[{i + 1}]</span>
              <span className="break-all">{log}</span>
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
