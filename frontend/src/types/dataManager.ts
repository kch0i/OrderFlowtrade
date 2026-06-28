// ── DB 表统计 ──
export interface ColumnInfo {
  name: string;
  type: string;
}

export interface TableInfo {
  name: string;
  rowCount: number;
  earliestTs: string | null;
  latestTs: string | null;
  retentionDays: number | null;
  columns: ColumnInfo[];
  error?: string;
}

export interface TableListResponse {
  tables: TableInfo[];
}

// ── 表数据查询 ──
export interface TableDataResponse {
  table: string;
  rows: Record<string, unknown>[];
  totalCount: number;
  limit: number;
  offset: number;
  columns: string[];
}

// ── DB 整体统计 ──
export interface DbStatsResponse {
  totalRows: number;
  totalTables: number;
  dbSizeMb: number;
  tableCounts: Record<string, number>;
}

// ── K线配额 ──
export interface KlineQuotaResponse {
  connected: boolean;
  quota?: {
    used: number;
    total: number;
    remain: number;
  };
  message?: string;
  error?: string;
}

// ── K线拉取 ──
export interface FetchKlineRequest {
  code: string;
  start: string;
  end: string;
  ktype: string;
  session: string;
  max_count?: number;
}

export interface FetchTaskStatus {
  taskId: string;
  status: 'PENDING' | 'RUNNING' | 'SUCCESS' | 'FAILED';
  code: string;
  start: string;
  end: string;
  ktype: string;
  totalFetched: number;
  message: string;
}

// ── 期权链拉取 ──
export interface FetchOptionChainResponse {
  success: boolean;
  message: string;
  contracts: number;
  inserted?: number;
}

// ── 手动清理 ──
export interface CleanupResponse {
  success: boolean;
  deletedRows: number;
}
