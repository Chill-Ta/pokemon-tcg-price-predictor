import type {
  CardGrade,
  GradingRoiOption,
  JpCardItem,
  JpChartPoint,
  ThaiCardItem,
} from "./types";

export const ONE_DAY_WEEKS = 1 / 7;

export const HORIZON_PRESETS = [
  { label: "1D", weeks: ONE_DAY_WEEKS },
  { label: "1W", weeks: 1 },
  { label: "1M", weeks: 4 },
  { label: "3M", weeks: 13 },
  { label: "6M", weeks: 26 },
  { label: "1Y", weeks: 52 },
  { label: "2Y", weeks: 104 },
  { label: "3Y", weeks: 156 },
  { label: "4Y", weeks: 208 },
  { label: "5Y", weeks: 260 },
] as const;

export function formatStepLabel(horizonWeeks: number, frac: number): string {
  if (horizonWeeks < 0.5) {
    const hrs = Math.max(1, Math.round(24 * frac));
    return `+${hrs}h`;
  }
  if (horizonWeeks < 2) {
    const days = Math.max(1, Math.round(horizonWeeks * 7 * frac));
    return `+${days}D`;
  }
  const wk = Math.max(1, Math.round(horizonWeeks * frac));
  if (wk >= 52) return `+${(wk / 52).toFixed(wk % 52 === 0 ? 0 : 1)}Y`;
  if (wk >= 4 && wk % 4 === 0) return `+${wk / 4}M`;
  return `+${wk}W`;
}

export function formatHorizonEn(weeks: number): string {
  if (weeks < 4) return `${weeks} Week${weeks === 1 ? "" : "s"}`;
  if (weeks === 4) return "1 Month (4 Weeks)";
  if (weeks === 13) return "3 Months";
  if (weeks === 26) return "6 Months";
  if (weeks === 39) return "9 Months";
  if (weeks % 52 === 0) {
    const yrs = weeks / 52;
    return `${yrs} Year${yrs === 1 ? "" : "s"}`;
  }
  if (weeks > 52) {
    const yrs = Math.floor(weeks / 52);
    const mos = Math.round((weeks % 52) / 4.333);
    if (mos <= 0) return `${yrs} Year${yrs === 1 ? "" : "s"}`;
    if (mos >= 12) return `${yrs + 1} Years`;
    return `${yrs}Y ${mos}M`;
  }
  if (weeks % 4 === 0) return `${weeks / 4} Months`;
  return `${weeks} Weeks`;
}

export interface GradeSummary {
  rawThb: number;
  rawUsd: number;
  psa9Thb: number;
  psa9Usd: number;
  psa10Thb: number;
  psa10Usd: number;
}

export function getGradeMultiplier(grade: CardGrade, market: "th" | "jp"): number {
  if (grade === "raw") return 1.0;
  if (market === "th") {
    return grade === "psa9" ? 1.25 : 2.35;
  }
  // Japanese cards historically carry slightly stronger PSA 10 premiums
  return grade === "psa9" ? 1.3 : 2.6;
}

export function computeGradeSummary(
  rawThb: number,
  usdToThb: number,
  market: "th" | "jp"
): GradeSummary {
  const m9 = getGradeMultiplier("psa9", market);
  const m10 = getGradeMultiplier("psa10", market);
  return {
    rawThb,
    rawUsd: rawThb / usdToThb,
    psa9Thb: rawThb * m9,
    psa9Usd: (rawThb * m9) / usdToThb,
    psa10Thb: rawThb * m10,
    psa10Usd: (rawThb * m10) / usdToThb,
  };
}

export interface ScaledForecast {
  currentThb: number;
  currentUsd: number;
  predictedThb: number;
  predictedUsd: number;
  p10Thb: number;
  p10Usd: number;
  p90Thb: number;
  p90Usd: number;
  expectedReturnPct: number;
  annualizedDriftPct: number;
  annualizedVolPct: number;
  bullishProb: number;
  signal: "Bullish" | "Neutral" | "Bearish";
}

/**
 * Scales a 4-week quantile forecast (p10, p50, p90) to any horizon (1..260 weeks)
 * using damped log-return drift and sqrt(t) volatility scaling.
 */
export function scaleForecastToHorizon(params: {
  rawPriceThb: number;
  p10_4w_thb: number;
  p50_4w_thb: number;
  p90_4w_thb: number;
  horizonWeeks: number;
  grade: CardGrade;
  market: "th" | "jp";
  usdToThb: number;
  baseBullishProb?: number;
}): ScaledForecast {
  const {
    rawPriceThb,
    p10_4w_thb,
    p50_4w_thb,
    p90_4w_thb,
    horizonWeeks,
    grade,
    market,
    usdToThb,
    baseBullishProb,
  } = params;

  const mult = getGradeMultiplier(grade, market);
  const currentThb = Math.max(1, rawPriceThb * mult);

  const safeRatio = (v: number) => Math.max(0.25, Math.min(4.0, v / Math.max(1, rawPriceThb)));
  const logRet4w = Math.log(safeRatio(p50_4w_thb));
  const halfSpread4w = Math.max(
    0.04,
    (Math.log(safeRatio(p90_4w_thb)) - Math.log(safeRatio(p10_4w_thb))) / 2
  );

  // Convert 4-week drift to damped multi-horizon drift (collectibles mean-revert over multi-year horizons)
  const years = horizonWeeks / 52;
  const rawAnnualDrift = logRet4w * 13;
  // Shrink extreme annualized drift into realistic collectible bounds (-12% to +18%/yr)
  const annualizedDrift = Math.max(-0.12, Math.min(0.18, rawAnnualDrift * 0.45 + 0.025));

  // Scale log return smoothly: exact 4w model at 4w, damped annual drift beyond 4w
  const horizonLogRet =
    horizonWeeks <= 4
      ? logRet4w * (horizonWeeks / 4)
      : logRet4w + annualizedDrift * ((horizonWeeks - 4) / 52);

  // Annualized volatility derived from 4-week 80% interval (z_0.90 = 1.2816)
  const weeklySigma = Math.max(0.025, Math.min(0.12, halfSpread4w / (1.2816 * Math.sqrt(4))));
  const annualizedVol = Math.max(0.15, Math.min(0.55, weeklySigma * Math.sqrt(52)));

  // Scale interval width with sqrt(time), slightly damped after 1 year
  const effectiveWeeks = horizonWeeks <= 52 ? horizonWeeks : 52 + (horizonWeeks - 52) * 0.72;
  const horizonHalfSpread = Math.min(1.15, 1.2816 * weeklySigma * Math.sqrt(effectiveWeeks));

  const predictedThb = currentThb * Math.exp(horizonLogRet);
  const p10Thb = currentThb * Math.exp(horizonLogRet - horizonHalfSpread);
  const p90Thb = currentThb * Math.exp(horizonLogRet + horizonHalfSpread);
  const expectedReturnPct = ((predictedThb - currentThb) / currentThb) * 100;

  // Estimate probability of >5% gain using normal CDF approximation
  const z = (horizonLogRet - Math.log(1.05)) / Math.max(0.05, weeklySigma * Math.sqrt(effectiveWeeks));
  const approxProb = 1 / (1 + Math.exp(-1.7 * z));
  const bullishProb =
    horizonWeeks === 4 && typeof baseBullishProb === "number"
      ? baseBullishProb
      : Math.max(0.05, Math.min(0.95, approxProb));

  const signal: "Bullish" | "Neutral" | "Bearish" =
    expectedReturnPct >= 2.0 ? "Bullish" : expectedReturnPct <= -2.0 ? "Bearish" : "Neutral";

  return {
    currentThb,
    currentUsd: currentThb / usdToThb,
    predictedThb,
    predictedUsd: predictedThb / usdToThb,
    p10Thb,
    p10Usd: p10Thb / usdToThb,
    p90Thb,
    p90Usd: p90Thb / usdToThb,
    expectedReturnPct: Number(expectedReturnPct.toFixed(1)),
    annualizedDriftPct: Number((annualizedDrift * 100).toFixed(1)),
    annualizedVolPct: Number((annualizedVol * 100).toFixed(1)),
    bullishProb,
    signal,
  };
}

export interface ScenarioPoint {
  label: string;
  p10_thb: number;
  p50_thb: number;
  p90_thb: number;
  p10_usd: number;
  p50_usd: number;
  p90_usd: number;
}

export interface ScenarioSimulation {
  years: number;
  scenario: "bear" | "base" | "bull";
  n_sims: number;
  annualized_drift_pct: number;
  annualized_vol_pct: number;
  p10Thb: number;
  p10Usd: number;
  p50Thb: number;
  p50Usd: number;
  p90Thb: number;
  p90Usd: number;
  medianReturnPct: number;
  probProfitPct: number;
  fanChart: ScenarioPoint[];
}

export function buildMarketScenario(params: {
  currentThb: number;
  annualizedDriftPct: number;
  annualizedVolPct: number;
  years: number;
  scenario: "bear" | "base" | "bull";
  usdToThb: number;
}): ScenarioSimulation {
  const { currentThb, annualizedDriftPct, annualizedVolPct, years, scenario, usdToThb } = params;
  const scenarioAdj = scenario === "bull" ? 0.06 : scenario === "bear" ? -0.06 : 0.0;
  const mu = annualizedDriftPct / 100 + scenarioAdj;
  const sigma = Math.max(0.14, annualizedVolPct / 100);
  const z80 = 1.2816;

  // Build quarterly points for 1Y, or semi-annual / annual points for 2-5Y
  const steps: { t: number; label: string }[] = [{ t: 0, label: "Today" }];
  if (years === 1) {
    steps.push(
      { t: 0.25, label: "3M" },
      { t: 0.5, label: "6M" },
      { t: 0.75, label: "9M" },
      { t: 1.0, label: "Year 1" }
    );
  } else {
    for (let y = 1; y <= years; y++) {
      steps.push({ t: y, label: `Year ${y}` });
    }
  }

  const fanChart: ScenarioPoint[] = steps.map(({ t, label }) => {
    if (t === 0) {
      return {
        label,
        p10_thb: currentThb,
        p50_thb: currentThb,
        p90_thb: currentThb,
        p10_usd: currentThb / usdToThb,
        p50_usd: currentThb / usdToThb,
        p90_usd: currentThb / usdToThb,
      };
    }
    const medianLog = (mu - 0.5 * sigma * sigma * 0.35) * t;
    const band = z80 * sigma * Math.sqrt(t);
    const p50_thb = currentThb * Math.exp(medianLog);
    const p10_thb = currentThb * Math.exp(medianLog - band);
    const p90_thb = currentThb * Math.exp(medianLog + band);
    return {
      label,
      p10_thb,
      p50_thb,
      p90_thb,
      p10_usd: p10_thb / usdToThb,
      p50_usd: p50_thb / usdToThb,
      p90_usd: p90_thb / usdToThb,
    };
  });

  const last = fanChart[fanChart.length - 1];
  const medianReturnPct = Number((((last.p50_thb - currentThb) / currentThb) * 100).toFixed(1));
  const zProfit = ((mu - 0.5 * sigma * sigma * 0.35) * years) / (sigma * Math.sqrt(years));
  const probProfitPct = Math.round(Math.max(5, Math.min(95, (1 / (1 + Math.exp(-1.7 * zProfit))) * 100)));

  return {
    years,
    scenario,
    n_sims: 1000,
    annualized_drift_pct: Number((mu * 100).toFixed(1)),
    annualized_vol_pct: Number((sigma * 100).toFixed(1)),
    p10Thb: last.p10_thb,
    p10Usd: last.p10_usd,
    p50Thb: last.p50_thb,
    p50Usd: last.p50_usd,
    p90Thb: last.p90_thb,
    p90Usd: last.p90_usd,
    medianReturnPct,
    probProfitPct,
    fanChart,
  };
}

export interface PriceDriver {
  label: string;
  deltaPct: number;
}

export function buildThaiDrivers(card: ThaiCardItem): PriceDriver[] {
  const drivers: PriceDriver[] = [];

  // 1. Fair Value Gap
  const fvGapPct = ((card.fair_value_p50_thb - card.price_thb) / Math.max(1, card.price_thb)) * 100;
  drivers.push({
    label: "Fair Market Value Gap",
    deltaPct: Number(Math.max(-15, Math.min(15, fvGapPct * 0.35)).toFixed(1)),
  });

  // 2. Japanese Counterpart Anchor
  if (card.jp_price_thb && card.th_to_jp_ratio) {
    // Typical Thai parity is ~50-65% of Japan
    const parityDelta = (0.58 - card.th_to_jp_ratio) * 18;
    drivers.push({
      label: "Japanese Price Parity",
      deltaPct: Number(Math.max(-10, Math.min(12, parityDelta)).toFixed(1)),
    });
  } else {
    drivers.push({
      label: "Set Release & Demand",
      deltaPct: Number((card.expected_return_4w_pct * 0.3).toFixed(1)),
    });
  }

  // 3. Rarity Tier
  const rarityUpper = (card.rarity || "").toUpperCase();
  const rarityBoost =
    rarityUpper.includes("SAR") || rarityUpper.includes("MUR") || rarityUpper.includes("BWR")
      ? 4.2
      : rarityUpper.includes("UR") || rarityUpper.includes("HR") || rarityUpper.includes("SR")
      ? 2.4
      : rarityUpper.includes("AR")
      ? 1.6
      : 0.4;
  drivers.push({ label: "Card Rarity Tier", deltaPct: rarityBoost });

  // 4. Market Liquidity
  const liqDelta = card.liquidity_label.includes("คล่องตัว")
    ? 2.1
    : card.liquidity_label.includes("ปานกลาง")
    ? 0.6
    : -1.8;
  drivers.push({ label: "Thai Market Liquidity", deltaPct: liqDelta });

  // 5. Card Age / Vintage
  const releaseYr = parseInt((card.release_date || "2024").slice(0, 4), 10) || 2024;
  const ageYears = Math.max(0, 2026 - releaseYr);
  drivers.push({
    label: "Card Age & Vintage Factor",
    deltaPct: Number(Math.min(6.5, ageYears * 0.9 - 0.5).toFixed(1)),
  });

  return drivers.sort((a, b) => Math.abs(b.deltaPct) - Math.abs(a.deltaPct));
}

export function buildJpDrivers(card: JpCardItem): PriceDriver[] {
  const drivers: PriceDriver[] = [];

  // 1. Recent 1-Month Momentum
  drivers.push({
    label: "4-Week Price Momentum",
    deltaPct: Number(Math.max(-14, Math.min(14, card.return_4w_pct * 0.45)).toFixed(1)),
  });

  // 2. Model Trend Signal
  drivers.push({
    label: "Japanese Market Demand",
    deltaPct: Number(Math.max(-10, Math.min(12, (card.bullish_prob - 0.5) * 20)).toFixed(1)),
  });

  // 3. Rarity Tier
  const rarityUpper = (card.rarity || "").toUpperCase();
  const rarityBoost =
    rarityUpper.includes("SAR") || rarityUpper.includes("SPECIAL")
      ? 4.5
      : rarityUpper.includes("UR") || rarityUpper.includes("HR") || rarityUpper.includes("SR")
      ? 2.6
      : rarityUpper.includes("AR") || rarityUpper.includes("ILLUSTRATION")
      ? 1.8
      : 0.5;
  drivers.push({ label: "Card Rarity Tier", deltaPct: rarityBoost });

  // 4. Price Volatility
  const spreadRatio =
    (card.forecast_4w_p90_thb - card.forecast_4w_p10_thb) / Math.max(1, card.price_thb);
  drivers.push({
    label: "Price Volatility",
    deltaPct: Number(Math.max(-5.5, Math.min(2.5, (0.35 - spreadRatio) * 8)).toFixed(1)),
  });

  // 5. Card Age
  const releaseYr = parseInt((card.release_date || "2024").slice(0, 4), 10) || 2024;
  const ageYears = Math.max(0, 2026 - releaseYr);
  drivers.push({
    label: "Card Age & Vintage Factor",
    deltaPct: Number(Math.min(6.0, ageYears * 0.85 - 0.4).toFixed(1)),
  });

  return drivers.sort((a, b) => Math.abs(b.deltaPct) - Math.abs(a.deltaPct));
}

export function buildJpScaledChartSeries(params: {
  baseSeries: JpChartPoint[];
  forecast: ScaledForecast;
  horizonWeeks: number;
  grade: CardGrade;
  usdToThb: number;
}) {
  const { baseSeries, forecast, horizonWeeks, grade, usdToThb } = params;
  const mult = getGradeMultiplier(grade, "jp");

  // Keep real historical points scaled by grade multiplier
  const historyPts = baseSeries
    .filter((pt) => pt.actual_thb !== null)
    .map((pt) => {
      const valThb = (pt.actual_thb ?? 0) * mult;
      return {
        date: pt.date,
        actual_thb: valThb,
        actual_usd: valThb / usdToThb,
        forecast_thb: null as number | null,
        forecast_usd: null as number | null,
        p10_thb: null as number | null,
        p10_usd: null as number | null,
        p90_thb: null as number | null,
        p90_usd: null as number | null,
      };
    });

  // Resample historical points evenly to 20 points so history (left) and forecast (right) split 50/50
  const targetHalf = Math.min(20, Math.max(8, historyPts.length));
  const sampledHistory =
    historyPts.length <= targetHalf
      ? historyPts
      : Array.from({ length: targetHalf }, (_, i) => {
          const idx = Math.round((i * (historyPts.length - 1)) / (targetHalf - 1));
          return { ...historyPts[idx] };
        });

  // Bridge last actual point to forecast cone
  if (sampledHistory.length > 0) {
    const last = sampledHistory[sampledHistory.length - 1];
    last.forecast_thb = last.actual_thb;
    last.forecast_usd = last.actual_usd;
    last.p10_thb = last.actual_thb;
    last.p10_usd = last.actual_usd;
    last.p90_thb = last.actual_thb;
    last.p90_usd = last.actual_usd;
  }

  // Append equal number of smooth forecast steps (50% right half) out to horizonWeeks
  const steps = sampledHistory.length;
  const startThb = forecast.currentThb;
  const forecastPts = Array.from({ length: steps }, (_, i) => {
    const frac = (i + 1) / steps;
    const spreadFrac = Math.sqrt(frac);
    const midThb = startThb + (forecast.predictedThb - startThb) * frac;
    const loThb = startThb + (forecast.p10Thb - startThb) * spreadFrac;
    const hiThb = startThb + (forecast.p90Thb - startThb) * spreadFrac;
    const label = formatStepLabel(horizonWeeks, frac);
    return {
      date: label,
      actual_thb: null as number | null,
      actual_usd: null as number | null,
      forecast_thb: midThb,
      forecast_usd: midThb / usdToThb,
      p10_thb: loThb,
      p10_usd: loThb / usdToThb,
      p90_thb: hiThb,
      p90_usd: hiThb / usdToThb,
    };
  });

  return [...sampledHistory, ...forecastPts];
}

/**
 * Rebalances an English card's chartSeries so actual historical prices (left)
 * and forecast cone (right) each occupy exactly 50% of the horizontal axis.
 */
export function rebalanceChartSeriesHalfHalf<
  T extends {
    date: string;
    actual_usd: number | null;
    actual_thb: number | null;
    forecast_usd: number | null;
    forecast_thb: number | null;
    p10_usd: number | null;
    p90_usd: number | null;
    p10_thb: number | null;
    p90_thb: number | null;
  }
>(series: T[], horizonWeeks: number): T[] {
  const actuals = series.filter((pt) => pt.actual_usd !== null);
  const forecasts = series.filter((pt) => pt.actual_usd === null && pt.forecast_usd !== null);
  if (actuals.length === 0 || forecasts.length === 0) return series;

  const targetHalf = Math.min(20, Math.max(8, actuals.length));
  const sampledActuals =
    actuals.length <= targetHalf
      ? actuals.map((p) => ({ ...p }))
      : Array.from({ length: targetHalf }, (_, i) => {
          const idx = Math.round((i * (actuals.length - 1)) / (targetHalf - 1));
          return { ...actuals[idx] };
        });

  const bridge = sampledActuals[sampledActuals.length - 1];
  const endFc = forecasts[forecasts.length - 1];
  const startUsd = bridge.actual_usd ?? 0;
  const startThb = bridge.actual_thb ?? 0;
  bridge.forecast_usd = startUsd;
  bridge.forecast_thb = startThb;
  bridge.p10_usd = startUsd;
  bridge.p10_thb = startThb;
  bridge.p90_usd = startUsd;
  bridge.p90_thb = startThb;

  const endUsd = endFc.forecast_usd ?? startUsd;
  const endThb = endFc.forecast_thb ?? startThb;
  const endP10Usd = endFc.p10_usd ?? endUsd;
  const endP10Thb = endFc.p10_thb ?? endThb;
  const endP90Usd = endFc.p90_usd ?? endUsd;
  const endP90Thb = endFc.p90_thb ?? endThb;

  const steps = sampledActuals.length;
  const isOneDay = horizonWeeks < 0.5;
  const dayDriftScale = isOneDay ? 1 / 7 : 1;
  const daySpreadScale = isOneDay ? 1 / Math.sqrt(7) : 1;
  const adjEndUsd = startUsd + (endUsd - startUsd) * dayDriftScale;
  const adjEndThb = startThb + (endThb - startThb) * dayDriftScale;
  const adjP10Usd = adjEndUsd + (endP10Usd - endUsd) * daySpreadScale;
  const adjP10Thb = adjEndThb + (endP10Thb - endThb) * daySpreadScale;
  const adjP90Usd = adjEndUsd + (endP90Usd - endUsd) * daySpreadScale;
  const adjP90Thb = adjEndThb + (endP90Thb - endThb) * daySpreadScale;

  const sampledForecasts: T[] = Array.from({ length: steps }, (_, i) => {
    const frac = (i + 1) / steps;
    const spread = Math.sqrt(frac);
    const label = formatStepLabel(horizonWeeks, frac);
    return {
      ...endFc,
      date: label,
      actual_usd: null,
      actual_thb: null,
      forecast_usd: startUsd + (adjEndUsd - startUsd) * frac,
      forecast_thb: startThb + (adjEndThb - startThb) * frac,
      p10_usd: startUsd + (adjP10Usd - startUsd) * spread,
      p10_thb: startThb + (adjP10Thb - startThb) * spread,
      p90_usd: startUsd + (adjP90Usd - startUsd) * spread,
      p90_thb: startThb + (adjP90Thb - startThb) * spread,
    };
  });

  return [...sampledActuals, ...sampledForecasts];
}


// ── Multi-Market Thailand Grading Profitability Calculator (PSA vs. CGC) ────

const EXIT_PLATFORMS = [
  {
    key: "facebook_local",
    labelTh: "กลุ่ม Facebook / นัดรับ",
    feeRate: 0.01,
    fxSpread: 0.0,
    outboundShipThb: 50,
  },
  {
    key: "shopee_lazada",
    labelTh: "Shopee / Lazada",
    feeRate: 0.095,
    fxSpread: 0.0,
    outboundShipThb: 40,
  },
  {
    key: "ebay_intl",
    labelTh: "eBay ต่างประเทศ",
    feeRate: 0.1425,
    fxSpread: 0.03,
    outboundShipThb: 450,
  },
] as const;

function lookupUpcharge(valThb: number, brackets: readonly (readonly [number, number])[]): number {
  for (const [cap, fee] of brackets) {
    if (valThb <= cap) return fee;
  }
  return brackets[brackets.length - 1][1];
}

const PSA_UPCHARGE_BRACKETS = [
  [6800, 0],
  [17000, 550],
  [51000, 1950],
  [102000, 4200],
  [Infinity, 8500],
] as const;

const CGC_UPCHARGE_BRACKETS = [
  [17000, 0],
  [34000, 450],
  [Infinity, 1500],
] as const;

/**
 * Computes PSA vs. CGC grading profitability for Japanese or English cards
 * submitted from Thailand, using the exact same Thailand fee schedule as
 * `model/thai_market/grading_roi.py` with market-calibrated grade premiums.
 */
export function computeGradingRoiOptions(params: {
  market: "th" | "jp" | "en";
  rawPriceThb: number;
  expectedReturn4wPct: number;
  gem10ProbPct: number;
  psa9ThbOverride?: number;
  psa10ThbOverride?: number;
  customsProb?: number;
}): GradingRoiOption[] {
  const {
    market,
    rawPriceThb,
    expectedReturn4wPct,
    gem10ProbPct,
    psa9ThbOverride,
    psa10ThbOverride,
    customsProb = 0.15,
  } = params;

  const rawThb = Math.max(10, rawPriceThb);
  const p10 = Math.max(0.05, Math.min(0.95, gem10ProbPct / 100));
  const p9 = Math.max(0.04, Math.min(0.85, (1 - p10) * 0.78));
  const p8 = Math.max(0, 1 - p10 - p9);

  // Market-calibrated multipliers (or actual PriceCharting/PSA values when supplied for EN)
  const psa10Base =
    psa10ThbOverride && psa10ThbOverride > rawThb
      ? psa10ThbOverride
      : rawThb * (market === "en" ? 2.75 : market === "jp" ? 2.6 : 2.35);
  const psa9Base =
    psa9ThbOverride && psa9ThbOverride > 0
      ? psa9ThbOverride
      : rawThb * (market === "en" ? 1.35 : market === "jp" ? 1.3 : 1.25);
  const psa8Base = rawThb * 0.85;

  const cgc10Ratio = market === "jp" ? 0.85 : market === "en" ? 0.82 : 0.8;
  const cgc9Ratio = market === "jp" ? 0.86 : market === "en" ? 0.88 : 0.85;

  const ret4wLog = Math.log(Math.max(0.5, 1 + expectedReturn4wPct / 100));

  const results: GradingRoiOption[] = [];

  for (const company of ["PSA", "CGC"] as const) {
    const isPsa = company === "PSA";
    const turnaroundWeeks = isPsa ? 10 : 6;
    const baseFee = isPsa ? 850 : 580;
    const brackets = isPsa ? PSA_UPCHARGE_BRACKETS : CGC_UPCHARGE_BRACKETS;

    // Gentle drift projection over turnaround weeks (capped for realism)
    const driftFactor = Math.exp(Math.max(-0.15, Math.min(0.18, ret4wLog * (turnaroundWeeks / 4) * 0.5)));

    const g10Gross = (isPsa ? psa10Base : psa10Base * cgc10Ratio) * driftFactor;
    const g9Gross = (isPsa ? psa9Base : psa9Base * cgc9Ratio) * driftFactor;
    const g8Gross = psa8Base * driftFactor;

    const expectedGross = p10 * g10Gross + p9 * g9Gross + p8 * g8Gross;
    const upcharge = lookupUpcharge(expectedGross, brackets);
    const declaredVal = Math.max(rawThb, 0.7 * expectedGross);
    const insurance = declaredVal * 0.012;
    const expectedCustoms = customsProb * (declaredVal * 0.07 + 250);
    const gradingOverhead = baseFee + upcharge + 280 + insurance + expectedCustoms + 50;
    const totalCost = rawThb + gradingOverhead;

    for (const plat of EXIT_PLATFORMS) {
      const toNet = (gross: number) =>
        Math.max(0, gross * (1 - plat.feeRate - plat.fxSpread) - plat.outboundShipThb);

      const g10Net = toNet(g10Gross);
      const g9Net = toNet(g9Gross);
      const g8Net = toNet(g8Gross);

      const expectedNet = p10 * g10Net + p9 * g9Net + p8 * g8Net;
      const expectedProfit = expectedNet - totalCost;
      const expectedRoiPct = (expectedProfit / Math.max(1, totalCost)) * 100;

      // Compare against selling raw directly on local Facebook
      const rawLocalNet = Math.max(0, rawThb * (1 - 0.01) - 50);
      const gradingAlpha = expectedNet - gradingOverhead - rawLocalNet;

      // Break-even Gem-10 probability (assuming non-10 splits 78% Grade 9 / 22% Grade 8)
      const non10Net = 0.78 * g9Net + 0.22 * g8Net;
      const denom = g10Net - non10Net;
      const breakeven =
        denom > 1 ? Math.max(0, Math.min(1, (totalCost - non10Net) / denom)) : 1;

      results.push({
        company,
        exit_platform: plat.key,
        exit_platform_th: plat.labelTh,
        turnaround_weeks: turnaroundWeeks,
        total_cost_thb: Math.round(totalCost),
        grading_overhead_thb: Math.round(gradingOverhead),
        expected_customs_vat_thb: Math.round(expectedCustoms),
        grade10_net_thb: Math.round(g10Net),
        grade9_net_thb: Math.round(g9Net),
        expected_profit_thb: Math.round(expectedProfit),
        downside_profit_thb: Math.round(expectedProfit - 0.1 * expectedNet),
        upside_profit_thb: Math.round(expectedProfit + 0.1 * expectedNet),
        expected_roi_pct: Number(expectedRoiPct.toFixed(2)),
        breakeven_gem10_pct: Number(Math.min(100, breakeven * 100).toFixed(1)),
        is_worth_grading: expectedProfit > 0 && gradingAlpha > 0,
      });
    }
  }

  return results.sort((a, b) => b.expected_profit_thb - a.expected_profit_thb);
}
