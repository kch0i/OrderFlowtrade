const BASE = '/api';

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, options);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json();
}

// ═══ DB 管理 ═══

export async function fetchTables(): Promise<import('../types/dataManager').TableListResponse> {
  return request(`${BASE}/db/tables`);
}

export async function fetchTableData(
  tableName: string,
  params: {
    limit?: number;
    offset?: number;
    code?: string;
    ticker?: string;
    start?: string;
    end?: string;
    order?: string;
  } = {}
): Promise<import('../types/dataManager').TableDataResponse> {
  const qs = new URLSearchParams();
  if (params.limit) qs.set('limit', String(params.limit));
  if (params.offset !== undefined) qs.set('offset', String(params.offset));
  if (params.code) qs.set('code', params.code);
  if (params.ticker) qs.set('ticker', params.ticker);
  if (params.start) qs.set('start', params.start);
  if (params.end) qs.set('end', params.end);
  if (params.order) qs.set('order', params.order);
  return request(`${BASE}/db/tables/${tableName}/data?${qs.toString()}`);
}

export async function fetchDbStats(): Promise<import('../types/dataManager').DbStatsResponse> {
  return request(`${BASE}/db/stats`);
}

export async function triggerCleanup(): Promise<import('../types/dataManager').CleanupResponse> {
  return request(`${BASE}/db/cleanup`, { method: 'POST' });
}

// ═══ Futu 历史数据 ═══

export async function fetchKlineQuota(): Promise<import('../types/dataManager').KlineQuotaResponse> {
  return request(`${BASE}/futu/kl_quota`);
}

export async function triggerFetchKline(
  params: import('../types/dataManager').FetchKlineRequest
): Promise<import('../types/dataManager').FetchTaskStatus> {
  return request(`${BASE}/futu/fetch_kline`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
}

export async function fetchKlineTaskStatus(
  taskId: string
): Promise<import('../types/dataManager').FetchTaskStatus> {
  return request(`${BASE}/futu/fetch_kline/status/${taskId}`);
}

export async function triggerFetchOptionChain(
  code: string
): Promise<import('../types/dataManager').FetchOptionChainResponse> {
  return request(`${BASE}/futu/fetch_option_chain`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code }),
  });
}
