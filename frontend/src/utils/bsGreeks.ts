// 1. 标准正态分布概率密度函数 n(x)
export function n_pdf(x: number): number {
  return Math.exp(-0.5 * x * x) / Math.sqrt(2 * Math.PI);
}

// 2. 累积正态分布近似函数 N(x) - 采用精度极高的五阶泰勒展开逼近法
export function N_cdf(x: number): number {
  if (x < 0) return 1.0 - N_cdf(-x);
  const p = 0.2316419;
  const b1 = 0.319381530;
  const b2 = -0.356563782;
  const b3 = 1.781477937;
  const b4 = -1.821255978;
  const b5 = 1.330274429;
  const t = 1.0 / (1.0 + p * x);
  return 1.0 - n_pdf(x) * (b1 * t + b2 * t*t + b3 * Math.pow(t, 3) + b4 * Math.pow(t, 4) + b5 * Math.pow(t, 5));
}

// 3. 计算 Black-Scholes Gamma (Γ)
export interface BSParams {
  S: number;      // 标的最新股价
  K: number;      // 行权价
  T: number;      // 距到期时间 (以年为单位)
  r: number;      // 无风险利率 (例如 4.5% 传入 0.045)
  q: number;      // 股息率 (例如 0.6% 传入 0.006)
  sigma: number;  // 隐含波动率 (例如 25% 传入 0.25)
}

export function calculateGamma(params: BSParams): number {
  const { S, K, T, r, q, sigma } = params;
  
  // 0DTE 极小时间与隐波保护，防止 NaN/Infinity 溢出和除零错误
  const t_safe = T < 1e-5 ? 1e-5 : T;
  const sigma_safe = sigma < 1e-4 ? 1e-4 : sigma;
  
  if (S <= 0 || K <= 0) return 0.0;
  
  try {
    const d1 = (Math.log(S / K) + (r - q + 0.5 * sigma_safe * sigma_safe) * t_safe) / (sigma_safe * Math.sqrt(t_safe));
    const gamma = (Math.exp(-q * t_safe) * n_pdf(d1)) / (S * sigma_safe * Math.sqrt(t_safe));
    return isNaN(gamma) || !isFinite(gamma) ? 0.0 : gamma;
  } catch (err) {
    console.error("calculateGamma error:", err);
    return 0.0;
  }
}
