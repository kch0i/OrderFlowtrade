// ── Kline (OHLCV) ──
export interface KlineBar {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface KlineResponse {
  bars: KlineBar[];
}

// ── Micro Metrics ──
export interface MicroMetricsPoint {
  timestamp: string;
  ofi: number;
  obi: number;
  vpin: number;
  cvd: number;
}

export interface MicroMetricsResponse {
  points: MicroMetricsPoint[];
}

// ── GEX Profile ──
export interface GexStrikeItem {
  strike: number;
  callGex: number;
  putGex: number;
  totalGex: number;
}

export interface GexProfileSnapshot {
  timestamp: string;
  spotPrice: number;
  profile: GexStrikeItem[];
}

export interface GexProfileResponse {
  snapshots: GexProfileSnapshot[];
}
