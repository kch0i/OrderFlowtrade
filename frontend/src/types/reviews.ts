// ── Review Summary (list item) ──
export interface ReviewSummary {
  date: string;
  accId: string;
  grade: string;
  preview: string;
}

export interface ReviewListResponse {
  reviews: ReviewSummary[];
}

// ── Review Detail ──
export interface ReviewDetail {
  date: string;
  accId: string;
  grade: string;
  rawReviewMd: string;
  psychBiases: Record<string, number>;
}

// ── Psych Trend Point ──
export interface PsychTrendPoint {
  date: string;
  grade: string;
  biases: Record<string, number>;
}

export interface PsychTrendsResponse {
  trends: PsychTrendPoint[];
}
