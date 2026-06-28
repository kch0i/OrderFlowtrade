const BASE = '/api/analytics';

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

// ═══ P&L ═══

export async function fetchPnlSummary(params?: {
  start?: string;
  end?: string;
  code?: string;
}): Promise<import('../types/analytics').PnlSummary> {
  return request(`${BASE}/pnl/summary${buildParams(params ?? {})}`);
}

export async function fetchPnlTimeseries(params?: {
  start?: string;
  end?: string;
  code?: string;
  granularity?: string;
}): Promise<import('../types/analytics').PnlTimeseriesResponse> {
  return request(`${BASE}/pnl/timeseries${buildParams(params ?? {})}`);
}

export async function fetchPnlByTicker(params?: {
  start?: string;
  end?: string;
}): Promise<import('../types/analytics').TickerPnlResponse> {
  return request(`${BASE}/pnl/by-ticker${buildParams(params ?? {})}`);
}

// ═══ Trades ═══

export async function fetchTrades(params?: {
  start?: string;
  end?: string;
  code?: string;
  direction?: string;
  limit?: number;
  offset?: number;
}): Promise<import('../types/analytics').TradeListResponse> {
  return request(`${BASE}/trades${buildParams(params ?? {})}`);
}

// ═══ Order Quality ═══

export async function fetchOrderQuality(params?: {
  start?: string;
  end?: string;
}): Promise<import('../types/analytics').OrderQuality> {
  return request(`${BASE}/orders/quality${buildParams(params ?? {})}`);
}
