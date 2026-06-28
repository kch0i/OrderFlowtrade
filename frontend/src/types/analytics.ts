// ── P&L Summary ──
export interface PnlSummary {
  totalPnl: number;
  winRate: number;
  profitFactor: number;
  maxDrawdown: number;
  sharpeRatio: number;
  totalTrades: number;
  winningTrades: number;
  losingTrades: number;
  avgWin: number;
  avgLoss: number;
}

// ── P&L Timeseries ──
export interface PnlPoint {
  date: string;
  dailyPnl: number;
  cumulativePnl: number;
  tradeCount: number;
}

export interface PnlTimeseriesResponse {
  points: PnlPoint[];
}

// ── Trade Record (paired round-trip) ──
export interface TradeRecord {
  code: string;
  direction: 'LONG' | 'SHORT';
  openTime: string;
  closeTime: string | null;
  openPrice: number;
  closePrice: number | null;
  pnl: number | null;
  pnlPct: number | null;
  holdingMinutes: number | null;
}

export interface TradeListResponse {
  trades: TradeRecord[];
  totalCount: number;
  limit: number;
  offset: number;
}

// ── Order Quality ──
export interface OrderQuality {
  totalOrders: number;
  filledOrders: number;
  partialOrders: number;
  cancelledOrders: number;
  submittedOrders: number;
  fillRate: number;
  avgFillPct: number;
}

// ── P&L by Ticker ──
export interface TickerPnl {
  code: string;
  pnl: number;
  trades: number;
}

export interface TickerPnlResponse {
  breakdown: TickerPnl[];
}
