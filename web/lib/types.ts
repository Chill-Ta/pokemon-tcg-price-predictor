export interface BenchmarkRow {
  model: string;
  mode: string;
  rmse_log_return: number;
  rmse_usd: number;
  mae_usd: number;
  mape_pct: number;
  notes: string;
}

export interface FeatureImportanceItem {
  feature: string;
  importance_pct: number;
}

export interface MarketTrendPoint {
  date: string;
  avg_price_usd: number;
  avg_price_thb: number;
  total_volume: number;
}

export interface PokemonMetadata {
  version: string;
  serving_stack: string;
  usd_to_thb: number;
  horizon_weeks: number;
  bullish_threshold_pct: number;
  bundle_size_mb: number;
  encoders: {
    rarities: string[];
    series_list: string[];
    artists: string[];
  };
  benchmarks: BenchmarkRow[];
  quantile_coverage_pct: number;
  bullish_classifier_metrics: {
    roc_auc: number;
    pr_auc: number;
    val_bullish_rate_pct: number;
  };
  coldstart_log_rmse: number;
  feature_importance_forecast: FeatureImportanceItem[];
  feature_importance_bullish: FeatureImportanceItem[];
  feature_importance_fair_value: FeatureImportanceItem[];
  eda: {
    total_weekly_rows: number;
    unique_cards: number;
    median_price_usd: number;
    mean_price_usd: number;
    max_price_usd: number;
    market_trend: MarketTrendPoint[];
  };
}

export type CardGrade = "raw" | "psa9" | "psa10";

export interface DataSourcesStatus {
  tcgcsv: {
    loaded: boolean;
    syncedAt: string | null;
    snapshotDate: string | null;
    matchedCards: number;
    totalCatalogCards: number;
    fetchedGroups: number;
  };
  pricecharting: {
    loaded: boolean;
    ingestedAt: string | null;
    matchedCards: number;
    multiYearCards: number;
    filesProcessed: string[];
  };
}

export interface PsaSummary {
  rawUsd: number;
  rawThb: number;
  psa9Usd: number;
  psa9Thb: number;
  psa10Usd: number;
  psa10Thb: number;
  psaSource: "pricecharting" | "estimated";
  hasMultiYearHistory: boolean;
  tcgcsvDate: string | null;
  tcgplayerUrl: string | null;
}

export interface CatalogCardSummary {
  card_variant_id: string;
  card_id: string;
  name: string;
  variant: string;
  rarity: string;
  collection: string;
  series: string;
  artist: string;
  release_date: string;
  popularity_rank: string;
  images_url: string;
  latest_price_usd: number;
  latest_price_thb: number;
  price_source?: "tcgcsv" | "catalog";
  psa9_price_usd?: number;
  psa10_price_usd?: number;
  psa_source?: "pricecharting" | "estimated";
  latest_volume: number;
  return_4w_pct: number;
}

export interface PriceDriver {
  label: string;
  deltaPct: number;
}

export interface CardForecastMetrics {
  horizonWeeks: number;
  horizonLabel: string;
  grade?: CardGrade;
  priceSource?: string;
  historySource?: string;
  currentPriceUsd: number;
  currentPriceThb: number;
  predictedPriceUsd: number;
  predictedPriceThb: number;
  priceP10Usd: number;
  priceP10Thb: number;
  priceP90Usd: number;
  priceP90Thb: number;
  expectedReturnPct: number;
  bullishProb: number;
  signal: "Bullish" | "Neutral" | "Bearish";
  fairValueUsd: number;
  fairValueThb: number;
  drivers: PriceDriver[];
  inferenceTimeMs?: number;
}

export interface ChartPoint {
  date: string;
  actual_usd: number | null;
  actual_thb: number | null;
  forecast_usd: number | null;
  forecast_thb: number | null;
  p10_usd: number | null;
  p90_usd: number | null;
  p10_thb: number | null;
  p90_thb: number | null;
  volume: number;
}

export interface CatalogCardForecastResponse {
  card: Omit<CatalogCardSummary, "latest_price_usd" | "latest_price_thb" | "return_4w_pct">;
  forecast: CardForecastMetrics;
  psaSummary?: PsaSummary;
  chartSeries: ChartPoint[];
  inferenceTimeMs: number;
}

export interface MonteCarloPoint {
  label: string;
  year: number;
  p10_usd: number;
  p50_usd: number;
  p90_usd: number;
  p10_thb: number;
  p50_thb: number;
  p90_thb: number;
}

export interface MonteCarloResponse {
  card_variant_id: string;
  years: number;
  scenario: "bear" | "base" | "bull";
  n_sims: number;
  annualized_drift_pct: number;
  annualized_vol_pct: number;
  currentPriceUsd: number;
  currentPriceThb: number;
  p10Usd: number;
  p10Thb: number;
  p50Usd: number;
  p50Thb: number;
  p90Usd: number;
  p90Thb: number;
  medianReturnPct: number;
  probProfitPct: number;
  fanChart: MonteCarloPoint[];
  inferenceTimeMs: number;
}

export interface CustomCardInput {
  card_name: string;
  rarity: string;
  series: string;
  artist: string;
  is_holofoil: boolean;
  card_age_years: number;
  popularity_rank_num: number;
  current_price_usd: number;
  return_1w_pct: number;
  return_4w_pct: number;
  volatility_4w: number;
  weekly_volume: number;
  vol_surge_ratio: number;
  horizon_weeks: number;
}

export interface PortfolioRowPrediction {
  rowIndex: number;
  card_id: string;
  card_name: string;
  rarity: string;
  series: string;
  images_url: string;
  quantity_owned: number;
  mode: "Forecast" | "4W-Forecast" | "Fair-Value";
  current_price_usd: number;
  current_price_thb: number;
  predicted_price_usd: number;
  predicted_price_thb: number;
  price_p10_usd: number;
  price_p90_usd: number;
  price_p10_thb: number;
  price_p90_thb: number;
  expected_return_pct: number;
  bullish_prob: number;
  signal: "Bullish" | "Neutral" | "Bearish" | "Fair Value";
  rawRow: Record<string, string>;
}

export interface PortfolioBatchReport {
  horizonWeeks: number;
  horizonLabel: string;
  totalRows: number;
  forecastRows: number;
  fairValueRows: number;
  portfolioCurrentUsd: number;
  portfolioCurrentThb: number;
  portfolioForecastUsd: number;
  portfolioForecastThb: number;
  portfolioPnlUsd: number;
  portfolioPnlThb: number;
  portfolioPnlPct: number;
  detectedColumns?: Record<string, string>;
  extraColumns?: string[];
  catalogMatchedRows?: number;
  warnings: string[];
  inferenceTimeMs: number;
}

// ── Thai (TH) & Japanese (JP) Multi-Market Types ─────────────────────────

export interface ThaiCardItem {
  card_uid: string;
  set_code: string;
  set_name_th: string;
  series: string;
  release_date: string;
  name_th: string;
  name_en: string;
  card_number: string;
  rarity: string;
  artist?: string;
  image_url: string;
  price_thb: number;
  raw_cardstreet_thb: number;
  tcgth_min_price_thb?: number | null;
  tcgth_stock?: number;
  tcgth_shops?: number;
  tcgth_likes?: number;
  tcgth_desired?: number;
  price_adjusted_note: boolean;
  jp_price_thb: number | null;
  th_to_jp_ratio: number | null;
  fair_value_p10_thb: number;
  fair_value_p50_thb: number;
  fair_value_p90_thb: number;
  forecast_4w_p10_thb: number;
  forecast_4w_p50_thb: number;
  forecast_4w_p90_thb: number;
  expected_return_4w_pct: number;
  signal: string;
  liquidity_label: string;
  snapshot_date: string;
}

export interface GradingRoiOption {
  company: string;
  exit_platform: string;
  exit_platform_th: string;
  turnaround_weeks: number;
  total_cost_thb: number;
  grading_overhead_thb: number;
  expected_customs_vat_thb: number;
  grade10_net_thb: number;
  grade9_net_thb: number;
  expected_profit_thb: number;
  downside_profit_thb: number;
  upside_profit_thb: number;
  expected_roi_pct: number;
  breakeven_gem10_pct: number;
  is_worth_grading: boolean;
}

export interface ThaiCardDetailResponse {
  card: ThaiCardItem;
  history?: { date: string; price_thb: number }[];
  gradingOptions: GradingRoiOption[];
  bestGrading: GradingRoiOption | null;
}

export interface JpCardItem {
  product_id: number;
  jp_set_code: string;
  name_en: string;
  card_number: string;
  rarity: string;
  release_date: string;
  artist?: string;
  image_url: string;
  price_thb: number;
  price_usd: number;
  low_usd: number | null;
  high_usd: number | null;
  return_4w_pct: number;
  forecast_4w_p10_thb: number;
  forecast_4w_p50_thb: number;
  forecast_4w_p90_thb: number;
  expected_return_4w_pct: number;
  bullish_prob: number;
  signal: string;
}

export interface JpChartPoint {
  date: string;
  actual_thb: number | null;
  forecast_thb: number | null;
  p10_thb: number | null;
  p90_thb: number | null;
}

export interface JpCardDetailResponse {
  card: JpCardItem;
  chartSeries: JpChartPoint[];
}
