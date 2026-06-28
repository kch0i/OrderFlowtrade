// ── Signal with forward validation ──
export interface SignalItem {
  timestamp: string;
  signalName: string;
  level: string;
  spotPrice: number | null;
  forwardPrice: number | null;
  correct: boolean | null;
  priceChange: number | null;
}

export interface SignalsResponse {
  signals: SignalItem[];
}

// ── Signal accuracy per type ──
export interface SignalAccuracy {
  signalName: string;
  total: number;
  correct: number;
  accuracy: number;
}

export interface SignalAccuracyResponse {
  accuracy: SignalAccuracy[];
}

// ── Strategy with forward validation ──
export interface StrategyItem {
  timestamp: string;
  strategyName: string;
  action: string;
  confidence: number | null;
  spotPrice: number | null;
  forwardPrice: number | null;
  correct: boolean | null;
  priceChange: number | null;
}

export interface StrategiesResponse {
  strategies: StrategyItem[];
}
