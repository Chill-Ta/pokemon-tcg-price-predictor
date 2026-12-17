import type {
  CardForecastMetrics,
  CardGrade,
  CatalogCardForecastResponse,
  CatalogCardSummary,
  CustomCardInput,
  DataSourcesStatus,
  MonteCarloResponse,
  PokemonMetadata,
  PortfolioBatchReport,
  PortfolioRowPrediction,
} from "./types";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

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
    throw new Error(`เชื่อมต่อ API ไม่ได้ (${res.status}) ที่ ${API_BASE_URL}`);
  }
  return res.json();
}

export async function searchCatalogCards(
  q: string,
  limit = 20
): Promise<{ cards: CatalogCardSummary[]; total: number; usd_to_thb: number }> {
  const params = new URLSearchParams({ q, limit: String(limit) });
  const res = await fetch(`${API_BASE_URL}/api/cards?${params.toString()}`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`ค้นหาการ์ดไม่สำเร็จ (${res.status})`);
  return res.json();
}

export async function fetchDataSources(): Promise<DataSourcesStatus> {
  const res = await fetch(`${API_BASE_URL}/api/data-sources`, { cache: "no-store" });
  if (!res.ok) throw new Error(`โหลดสถานะแหล่งข้อมูลไม่สำเร็จ (${res.status})`);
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
    throw new Error(err.detail || `ซิงค์ราคาจาก TCGCSV ไม่สำเร็จ (${res.status})`);
  }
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
    throw new Error(err.detail || `นำเข้าไฟล์ PriceCharting ไม่สำเร็จ (${res.status})`);
  }
  return res.json();
}

export async function fetchCardForecast(
  cardVariantId: string,
  horizonWeeks = 52,
  grade: CardGrade = "raw"
): Promise<CatalogCardForecastResponse> {
  const params = new URLSearchParams({
    horizon_weeks: String(horizonWeeks),
    grade,
  });
  const res = await fetch(
    `${API_BASE_URL}/api/cards/${encodeURIComponent(cardVariantId)}/forecast?${params.toString()}`,
    { cache: "no-store" }
  );
  if (!res.ok) throw new Error(`โหลดผลทำนายการ์ดไม่สำเร็จ (${res.status})`);
  return res.json();
}

export async function fetchCardMonteCarlo(
  cardVariantId: string,
  years: number,
  scenario: "bear" | "base" | "bull",
  grade: CardGrade = "raw"
): Promise<MonteCarloResponse> {
  const params = new URLSearchParams({
    years: String(years),
    scenario,
    grade,
  });
  const res = await fetch(
    `${API_BASE_URL}/api/cards/${encodeURIComponent(cardVariantId)}/montecarlo?${params.toString()}`,
    { cache: "no-store" }
  );
  if (!res.ok) throw new Error(`จำลอง Monte Carlo ไม่สำเร็จ (${res.status})`);
  return res.json();
}

export async function predictCustomCard(
  input: CustomCardInput
): Promise<CardForecastMetrics> {
  const res = await fetch(`${API_BASE_URL}/api/predict-card`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `ทำนายไม่สำเร็จ (${res.status})`);
  }
  return res.json();
}

export async function predictPortfolioCsv(
  file: File,
  horizonWeeks = 52
): Promise<{
  predictions: PortfolioRowPrediction[];
  report: PortfolioBatchReport;
}> {
  const fd = new FormData();
  fd.append("file", file);
  const params = new URLSearchParams({ horizon_weeks: String(horizonWeeks) });
  const res = await fetch(`${API_BASE_URL}/api/predict-csv?${params.toString()}`, {
    method: "POST",
    body: fd,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `ทำนายไฟล์ CSV ไม่สำเร็จ (${res.status})`);
  }
  return res.json();
}
