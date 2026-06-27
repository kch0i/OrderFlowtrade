// test_greeks.js
// Standalone precision alignment test for the client-side Black-Scholes Gamma calculator.

// Math formulas directly extracted from bsGreeks.ts to run under standard Node.js
function n_pdf(x) {
  return Math.exp(-0.5 * x * x) / Math.sqrt(2 * Math.PI);
}

function N_cdf(x) {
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

function calculateGamma(params) {
  const { S, K, T, r, q, sigma } = params;
  
  // 0DTE safety limits to prevent NaN or division-by-zero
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

console.log("=================================================");
console.log("RUNNING STANDALONE GREEKS PRECISION TEST (JS)");
console.log("=================================================");

// Test Vector 1: Conventional ATM Call
// S=450, K=450, T=1/365, sig=0.15, r=0.05, q=0.01
// Scipy reference: 0.112894134297
const vector1 = { S: 450.0, K: 450.0, T: 1.0 / 365.0, r: 0.05, q: 0.01, sigma: 0.15 };
const res1 = calculateGamma(vector1);
const ref1 = 0.112894134297;
const err1 = Math.abs(res1 - ref1);

console.log(`Vector 1 [ATM Call]: S=450, K=450, T=1/365, sig=0.15`);
console.log(`Computed Gamma: ${res1.toFixed(12)}`);
console.log(`Scipy Reference: ${ref1.toFixed(12)}`);
console.log(`Absolute Error: ${err1.toExponential(4)}`);
if (err1 < 1e-6) {
  console.log("🟢 Vector 1: Precision within 1e-6 tolerance. [PASS]");
} else {
  console.log("🔴 Vector 1: Precision check failed! [FAIL]");
  process.exit(1);
}

// Test Vector 2: High IV Call
// S=450, K=450, T=1/365, sig=1.50, r=0.05, q=0.01
// Scipy reference: 0.011281892624
const vector2 = { S: 450.0, K: 450.0, T: 1.0 / 365.0, r: 0.05, q: 0.01, sigma: 1.50 };
const res2 = calculateGamma(vector2);
const ref2 = 0.011281892624;
const err2 = Math.abs(res2 - ref2);

console.log(`\nVector 2 [High IV Call]: S=450, K=450, T=1/365, sig=1.50`);
console.log(`Computed Gamma: ${res2.toFixed(12)}`);
console.log(`Scipy Reference: ${ref2.toFixed(12)}`);
console.log(`Absolute Error: ${err2.toExponential(4)}`);
if (err2 < 1e-6) {
  console.log("🟢 Vector 2: Precision within 1e-6 tolerance. [PASS]");
} else {
  console.log("🔴 Vector 2: Precision check failed! [FAIL]");
  process.exit(1);
}

// Test Vector 3: Boundary Limit Check (T = 0)
const vector3 = { S: 450.0, K: 450.0, T: 0.0, r: 0.05, q: 0.01, sigma: 0.15 };
const res3 = calculateGamma(vector3);
console.log(`\nVector 3 [T = 0 Boundary]:`);
console.log(`Computed Gamma: ${res3}`);
if (res3 === 0 || isFinite(res3)) {
  console.log("🟢 Vector 3: Safely handles T=0 boundary without NaNs or page freezes. [PASS]");
} else {
  console.log("🔴 Vector 3: T=0 boundary returned unsafe value! [FAIL]");
  process.exit(1);
}

console.log("\n=================================================");
console.log("ALL STANDALONE GREEKS PRECISION TESTS PASSED!");
console.log("=================================================");
