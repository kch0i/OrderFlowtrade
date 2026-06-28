const BASE = '/api/options-flow';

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

// ═══ Unusual Activity ═══

export async function fetchUnusualActivity(params?: {
  date?: string;
  min_iv_change?: number;
  min_oi_change?: number;
  limit?: number;
}): Promise<import('../types/options_flow').UnusualActivityResponse> {
  return request(`${BASE}/unusual${buildParams(params ?? {})}`);
}

// ═══ IV Rank ═══

export async function fetchIvRank(params?: {
  ticker_prefix?: string;
  days?: number;
}): Promise<import('../types/options_flow').IvRankResponse> {
  return request(`${BASE}/iv-rank${buildParams(params ?? {})}`);
}

// ═══ Volume Spike ═══

export async function fetchVolumeSpike(params?: {
  date?: string;
  min_volume_ratio?: number;
  limit?: number;
}): Promise<import('../types/options_flow').VolumeSpikeResponse> {
  return request(`${BASE}/volume-spike${buildParams(params ?? {})}`);
}
