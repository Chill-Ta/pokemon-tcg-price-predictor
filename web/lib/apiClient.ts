import type {
  CardGrade,
  CatalogCardForecastResponse,
  CatalogCardSummary,
  DataSourcesStatus,
  GradingRoiOption,
  JpCardDetailResponse,
  JpCardItem,
  MonteCarloResponse,
  PokemonMetadata,
  ThaiCardDetailResponse,
  ThaiCardItem,
} from "./types";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

// Bounded in-memory LRU cache for read-only detail/forecast responses
const RESPONSE_CACHE_MAX = 150;
const responseCache = new Map<string, unknown>();

function getCached<T>(key: string): T | undefined {
  if (!responseCache.has(key)) return undefined;
  const val = responseCache.get(key) as T;
  // Refresh LRU order
  responseCache.delete(key);
  responseCache.set(key, val);
  return val;
}

function setCached<T>(key: string, val: T): void {
  if (responseCache.has(key)) responseCache.delete(key);
  responseCache.set(key, val);
  if (responseCache.size > RESPONSE_CACHE_MAX) {
    const oldest = responseCache.keys().next().value;
    if (oldest !== undefined) responseCache.delete(oldest);
  }
}

export function clearApiCache(): void {
  responseCache.clear();
}

export function fmtUsd(v: number): string {
  return `$${v.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function fmtThb(v: number): string {
  return `฿${Math.round(v).toLocaleString("en-US")}`;
}

export async function fetchMetadata(): Promise<PokemonMetadata> {
  const res = await fetch(`${API_BASE_URL}/api/metadata`, { cache: "no-store" });
  if (!res.ok) {
    throw new Error(`Unable to connect to API (${res.status}) at ${API_BASE_URL}`);
  }
  return res.json();
}

export async function searchCatalogCards(
  q: string,
  limit = 20,
  setName = "",
  rarity = "",
  signal?: AbortSignal
): Promise<{
  cards: CatalogCardSummary[];
  total: number;
  total_catalog?: number;
  sets?: string[];
  set_codes?: Record<string, string>;
  rarities?: string[];
  usd_to_thb: number;
}> {
  const params = new URLSearchParams({
    q,
    limit: String(limit),
    set_name: setName,
    rarity,
  });
  const res = await fetch(`${API_BASE_URL}/api/cards?${params.toString()}`, {
    cache: "no-store",
    signal,
  });
  if (!res.ok) throw new Error(`Failed to search English cards (${res.status})`);
  return res.json();
}

export async function fetchDataSources(): Promise<DataSourcesStatus> {
  const res = await fetch(`${API_BASE_URL}/api/data-sources`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to load data source status (${res.status})`);
  return res.json();
}

export async function syncTcgcsvPrices(): Promise<{
  status: string;
  syncedAt: string;
  snapshotDate: string;
  matchedCards: number;
  totalCatalogCards: number;
  fetchedGroups: number;
  elapsedSec: number;
}> {
  const res = await fetch(`${API_BASE_URL}/api/tcgcsv/sync`, { method: "POST" });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Failed to sync prices from TCGCSV (${res.status})`);
  }
  clearApiCache();
  return res.json();
}

export async function uploadPriceChartingCsv(file: File): Promise<{
  status: string;
  fileSaved: string;
  matchedCards: number;
  multiYearCards: number;
  totalRowsRead: number;
  elapsedSec: number;
}> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${API_BASE_URL}/api/pricecharting/upload`, {
    method: "POST",
    body: fd,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Failed to import PriceCharting file (${res.status})`);
  }
  clearApiCache();
  return res.json();
}

export async function fetchCardForecast(
  cardVariantId: string,
  horizonWeeks = 52,
  grade: CardGrade = "raw",
  signal?: AbortSignal
): Promise<CatalogCardForecastResponse> {
  const cacheKey = `en:fc:${cardVariantId}:${horizonWeeks}:${grade}`;
  const cached = getCached<CatalogCardForecastResponse>(cacheKey);
  if (cached) return cached;

  const params = new URLSearchParams({
    horizon_weeks: String(horizonWeeks),
    grade,
  });
  const res = await fetch(
    `${API_BASE_URL}/api/cards/${encodeURIComponent(cardVariantId)}/forecast?${params.toString()}`,
    { cache: "no-store", signal }
  );
  if (!res.ok) throw new Error(`Failed to load card forecast (${res.status})`);
  const data: CatalogCardForecastResponse = await res.json();
  setCached(cacheKey, data);
  return data;
}

export async function fetchCardMonteCarlo(
  cardVariantId: string,
  years: number,
  scenario: "bear" | "base" | "bull",
  grade: CardGrade = "raw",
  signal?: AbortSignal
): Promise<MonteCarloResponse> {
  const cacheKey = `en:mc:${cardVariantId}:${years}:${scenario}:${grade}`;
  const cached = getCached<MonteCarloResponse>(cacheKey);
  if (cached) return cached;

  const params = new URLSearchParams({
    years: String(years),
    scenario,
    grade,
  });
  const res = await fetch(
    `${API_BASE_URL}/api/cards/${encodeURIComponent(cardVariantId)}/montecarlo?${params.toString()}`,
    { cache: "no-store", signal }
  );
  if (!res.ok) throw new Error(`Failed to run long-term scenario simulation (${res.status})`);
  const data: MonteCarloResponse = await res.json();
  setCached(cacheKey, data);
  return data;
}

export async function searchThaiCards(
  q: string,
  setCode = "",
  rarity = "",
  limit = 24,
  signal?: AbortSignal
): Promise<{
  cards: ThaiCardItem[];
  total_catalog: number;
  sets: string[];
  rarities: string[];
}> {
  const params = new URLSearchParams({ q, set_code: setCode, rarity, limit: String(limit) });
  const res = await fetch(`${API_BASE_URL}/api/thai/cards?${params.toString()}`, {
    cache: "no-store",
    signal,
  });
  if (!res.ok) throw new Error(`Failed to search Thai cards (${res.status})`);
  return res.json();
}

export async function fetchThaiCardDetail(
  cardUid: string,
  gem10ProbPct = 50,
  signal?: AbortSignal
): Promise<ThaiCardDetailResponse> {
  const cacheKey = `th:detail:${cardUid}:${gem10ProbPct}`;
  const cached = getCached<ThaiCardDetailResponse>(cacheKey);
  if (cached) return cached;

  const params = new URLSearchParams({ gem10_prob_pct: String(gem10ProbPct) });
  const res = await fetch(
    `${API_BASE_URL}/api/thai/cards/${encodeURIComponent(cardUid)}?${params.toString()}`,
    { cache: "no-store", signal }
  );
  if (!res.ok) throw new Error(`Failed to load Thai card details (${res.status})`);
  const data: ThaiCardDetailResponse = await res.json();
  setCached(cacheKey, data);
  return data;
}

export async function calculateThaiGradingRoi(payload: {
  raw_price_thb: number;
  expected_return_4w_pct: number;
  gem10_prob_pct: number;
  customs_risk_pct: number;
}): Promise<{ options: GradingRoiOption[]; best: GradingRoiOption | null }> {
  const res = await fetch(`${API_BASE_URL}/api/thai/grading-roi`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`Failed to calculate grading profit (${res.status})`);
  return res.json();
}

export async function searchJpCards(
  q: string,
  setCode = "",
  rarity = "",
  limit = 24,
  signal?: AbortSignal
): Promise<{
  cards: JpCardItem[];
  total_catalog: number;
  sets: string[];
  rarities: string[];
}> {
  const params = new URLSearchParams({ q, set_code: setCode, rarity, limit: String(limit) });
  const res = await fetch(`${API_BASE_URL}/api/jp/cards?${params.toString()}`, {
    cache: "no-store",
    signal,
  });
  if (!res.ok) throw new Error(`Failed to search Japanese cards (${res.status})`);
  return res.json();
}

export async function fetchJpCardDetail(
  productId: number,
  signal?: AbortSignal
): Promise<JpCardDetailResponse> {
  const cacheKey = `jp:detail:${productId}`;
  const cached = getCached<JpCardDetailResponse>(cacheKey);
  if (cached) return cached;

  const res = await fetch(`${API_BASE_URL}/api/jp/cards/${productId}`, {
    cache: "no-store",
    signal,
  });
  if (!res.ok) throw new Error(`Failed to load Japanese card details (${res.status})`);
  const data: JpCardDetailResponse = await res.json();
  setCached(cacheKey, data);
  return data;
}
