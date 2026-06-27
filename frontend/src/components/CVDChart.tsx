import React, { useRef, useState, useEffect, useCallback } from 'react';
import { ArrowUp, ArrowDown, Activity } from 'lucide-react';

interface CVDDataPoint {
  time: string;
  cvd: number;
}

interface CVDChartProps {
  cvd: number | null;         // 当前 CVD 值（来自 MicroMetrics）
}

const MAX_POINTS = 200;

export const CVDChart: React.FC<CVDChartProps> = ({ cvd }) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [points, setPoints] = useState<CVDDataPoint[]>([]);
  const prevCvd = useRef<number | null>(null);

  useEffect(() => {
    if (cvd === null || cvd === undefined) return;
    // 去重：值没变就不追加
    if (prevCvd.current === cvd) return;
    prevCvd.current = cvd;

    const now = new Date().toLocaleTimeString('en-US', { hour12: false });
    setPoints(prev => {
      const next = [...prev, { time: now, cvd }];
      return next.length > MAX_POINTS ? next.slice(-MAX_POINTS) : next;
    });
  }, [cvd]);

  // Canvas 绘制
  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || points.length < 2) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    canvas.width = rect.width * dpr;
    canvas.height = rect.height * dpr;
    ctx.scale(dpr, dpr);

    const w = rect.width;
    const h = rect.height;
    const pad = { top: 10, right: 10, bottom: 25, left: 45 };

    ctx.clearRect(0, 0, w, h);

    // 数据范围
    const values = points.map(p => p.cvd);
    const minVal = Math.min(0, ...values);
    const maxVal = Math.max(0, ...values);
    const range = Math.max(Math.abs(minVal), Math.abs(maxVal), 100) * 1.1;

    const zeroY = pad.top + (h - pad.top - pad.bottom) * (range / (range * 2));
    const scaleX = (w - pad.left - pad.right) / (points.length - 1);
    const scaleY = (h - pad.top - pad.bottom) / (range * 2);

    // 网格
    ctx.strokeStyle = '#1f1f23';
    ctx.lineWidth = 0.5;
    for (let i = 0; i <= 4; i++) {
      const y = pad.top + (h - pad.top - pad.bottom) * i / 4;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
    }

    // 零线
    ctx.strokeStyle = '#3f3f46';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(pad.left, zeroY);
    ctx.lineTo(w - pad.right, zeroY);
    ctx.stroke();

    // CVD 曲线
    ctx.strokeStyle = '#10b981';
    ctx.lineWidth = 1.5;
    ctx.lineJoin = 'round';
    ctx.beginPath();
    points.forEach((p, i) => {
      const x = pad.left + i * scaleX;
      const y = zeroY - p.cvd * scaleY;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    // 零线以下填充红色
    const lastIdx = points.length - 1;
    ctx.lineTo(pad.left + lastIdx * scaleX, zeroY);
    ctx.lineTo(pad.left, zeroY);
    ctx.closePath();
    const gradient = ctx.createLinearGradient(0, pad.top, 0, h - pad.bottom);
    gradient.addColorStop(0, 'rgba(16, 185, 129, 0.15)');
    gradient.addColorStop(0.5, 'rgba(16, 185, 129, 0.02)');
    gradient.addColorStop(0.5, 'rgba(239, 68, 68, 0.02)');
    gradient.addColorStop(1, 'rgba(239, 68, 68, 0.15)');
    ctx.fillStyle = gradient;
    ctx.fill();

    // Y 轴标签
    ctx.fillStyle = '#71717a';
    ctx.font = '9px monospace';
    ctx.textAlign = 'right';
    const topLabel = `+${(range / 1e3).toFixed(0)}K`;
    const botLabel = `-${(range / 1e3).toFixed(0)}K`;
    ctx.fillText(topLabel, pad.left - 3, pad.top + 10);
    ctx.fillText(botLabel, pad.left - 3, h - pad.bottom + 4);
  }, [points]);

  useEffect(() => {
    draw();
    const onResize = () => draw();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [draw]);

  const currentVal = points.length > 0 ? points[points.length - 1].cvd : 0;
  const trend = currentVal > 0 ? 'up' : currentVal < 0 ? 'down' : 'flat';

  return (
    <div className="bg-zinc-950/40 border border-white/10 p-4 rounded-xl backdrop-blur-md flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Activity className="h-3.5 w-3.5 text-zinc-400" />
          <h4 className="text-zinc-300 font-bold text-[12px]">CVD 累计成交量偏差</h4>
        </div>
        <div className={`flex items-center gap-1 text-[11px] font-bold font-mono ${
          trend === 'up' ? 'text-emerald-400' : trend === 'down' ? 'text-rose-400' : 'text-zinc-500'
        }`}>
          {trend === 'up' ? <ArrowUp className="h-3 w-3" /> : trend === 'down' ? <ArrowDown className="h-3 w-3" /> : null}
          {currentVal > 0 ? '+' : ''}{(currentVal / 1000).toFixed(0)}K
        </div>
      </div>
      <canvas ref={canvasRef} className="w-full flex-1" />
      <div className="flex justify-between text-[10px] text-zinc-500 font-mono">
        <span className="text-emerald-500/70">买盘主导 ↑</span>
        <span className="text-rose-500/70">卖盘主导 ↓</span>
      </div>
    </div>
  );
};
