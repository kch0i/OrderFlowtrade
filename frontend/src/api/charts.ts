const BASE = '/api/charts';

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

// ═══ Kline ═══

export async function fetchKline(params?: {
  code?: string;
  ktype?: string;
  start?: string;
  end?: string;
  limit?: number;
}): Promise<import('../types/charts').KlineResponse> {
  return request(`${BASE}/kline${buildParams(params ?? {})}`);
}

// ═══ Micro Metrics ═══

export async function fetchMicroMetrics(params?: {
  ticker?: string;
  start?: string;
  end?: string;
}): Promise<import('../types/charts').MicroMetricsResponse> {
  return request(`${BASE}/micro-metrics${buildParams(params ?? {})}`);
}

// ═══ GEX Profile ═══

export async function fetchGexProfile(params?: {
  ticker?: string;
  start?: string;
  end?: string;
}): Promise<import('../types/charts').GexProfileResponse> {
  return request(`${BASE}/gex-profile${buildParams(params ?? {})}`);
}
