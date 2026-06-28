const BASE = '/api/backtest';

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, options);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json();
}

function buildParams(params: Record<string, string | number | undefined>): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== '') qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `?${s}` : '';
}

// ═══ Signals ═══

export async function fetchSignals(params?: {
  ticker?: string;
  signal_name?: string;
  start?: string;
  end?: string;
}): Promise<import('../types/backtest').SignalsResponse> {
  return request(`${BASE}/signals${buildParams(params ?? {})}`);
}

export async function fetchSignalAccuracy(params?: {
  ticker?: string;
  start?: string;
  end?: string;
}): Promise<import('../types/backtest').SignalAccuracyResponse> {
  return request(`${BASE}/signal-accuracy${buildParams(params ?? {})}`);
}

// ═══ Strategies ═══

export async function fetchStrategies(params?: {
  ticker?: string;
  start?: string;
  end?: string;
}): Promise<import('../types/backtest').StrategiesResponse> {
  return request(`${BASE}/strategies${buildParams(params ?? {})}`);
}
