import type {
  ReviewListResponse,
  ReviewDetail,
  PsychTrendsResponse,
} from '../types/reviews';

const BASE = '/api/reviews';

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

export async function fetchReviewList(params?: {
  grade?: string;
  start?: string;
  end?: string;
}): Promise<ReviewListResponse> {
  return request(`${BASE}/list${buildParams(params ?? {})}`);
}

export async function fetchReviewDetail(date: string): Promise<ReviewDetail> {
  return request(`${BASE}/${encodeURIComponent(date)}`);
}

export async function fetchPsychTrends(): Promise<PsychTrendsResponse> {
  return request(`${BASE}/psych-trends`);
}
