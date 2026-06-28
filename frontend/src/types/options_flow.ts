// ── Unusual Activity ──
export interface UnusualOptionItem {
  code: string;
  strike: number;
  type: 'CALL' | 'PUT';
  expiry: string;
  currentIv: number;
  prevIv: number;
  ivChange: number;
  ivChangePct: number;
  currentOi: number;
  prevOi: number;
  oiChangePct: number;
  lastPrice: number;
  ivUnusual: boolean;
  oiUnusual: boolean;
}

export interface UnusualActivityResponse {
  unusual: UnusualOptionItem[];
  date: string | null;
  message?: string;
}

// ── IV Rank ──
export interface IvRankPoint {
  code: string;
  strike: number;
  expiry: string;
  type: 'CALL' | 'PUT';
  ivRank: number;
  currentIv: number;
}

export interface IvRankResponse {
  points: IvRankPoint[];
}

// ── Volume Spike ──
export interface VolumeSpikeItem {
  code: string;
  strike: number;
  type: 'CALL' | 'PUT';
  expiry: string;
  currentVolume: number;
  avgVolume: number;
  volumeRatio: number;
  lastPrice: number;
  openInterest: number;
  iv: number;
}

export interface VolumeSpikeResponse {
  spikes: VolumeSpikeItem[];
  date: string | null;
  message?: string;
}
