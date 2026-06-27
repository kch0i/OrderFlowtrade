import React, { useRef, useEffect } from 'react';
import { DepthItem } from '../hooks/useWebSocket';

interface MiniDepthChartProps {
  bids: DepthItem[];
  asks: DepthItem[];
}

const CHART_HEIGHT = 70;

export const MiniDepthChart: React.FC<MiniDepthChartProps> = ({ bids, asks }) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || bids.length === 0 || asks.length === 0) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    canvas.width = rect.width * dpr;
    canvas.height = CHART_HEIGHT * dpr;
    ctx.scale(dpr, dpr);

    const w = rect.width;
    const h = CHART_HEIGHT;
    const midX = w / 2;

    // Cumulative volumes
    const bidLevels = bids.slice(0, 20);
    const askLevels = asks.slice(0, 20);
    const maxLevels = Math.max(bidLevels.length, askLevels.length);

    const bidCumVol: number[] = [];
    let cum = 0;
    for (const b of bidLevels) {
      cum += b.volume;
      bidCumVol.push(cum);
    }

    const askCumVol: number[] = [];
    cum = 0;
    for (const a of askLevels) {
      cum += a.volume;
      askCumVol.push(cum);
    }

    const maxCumVol = Math.max(
      bidCumVol[bidCumVol.length - 1] || 0,
      askCumVol[askCumVol.length - 1] || 0,
      1
    );

    ctx.clearRect(0, 0, w, h);

    const stepX = (midX - 0) / maxLevels;
    const scaleY = (h - 4) / maxCumVol;

    // Draw bid cumulative area (left half, green)
    if (bidLevels.length > 0) {
      ctx.fillStyle = 'rgba(74, 182, 121, 0.15)';
      ctx.strokeStyle = 'rgba(74, 182, 121, 0.35)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(midX, h);
      for (let i = 0; i < bidLevels.length; i++) {
        const x = midX - (i + 1) * stepX;
        const y = h - bidCumVol[i] * scaleY;
        ctx.lineTo(x, y);
      }
      ctx.lineTo(midX - bidLevels.length * stepX, h);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    // Draw ask cumulative area (right half, red)
    if (askLevels.length > 0) {
      ctx.fillStyle = 'rgba(230, 83, 83, 0.15)';
      ctx.strokeStyle = 'rgba(230, 83, 83, 0.35)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(midX, h);
      for (let i = 0; i < askLevels.length; i++) {
        const x = midX + i * stepX;
        const y = h - askCumVol[i] * scaleY;
        ctx.lineTo(x, y);
      }
      ctx.lineTo(midX + askLevels.length * stepX, h);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    // Center divider line
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.06)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(midX, 0);
    ctx.lineTo(midX, h);
    ctx.stroke();
  }, [bids, asks]);

  return (
    <canvas
      ref={canvasRef}
      className="w-full"
      style={{ height: CHART_HEIGHT, minHeight: CHART_HEIGHT }}
    />
  );
};
