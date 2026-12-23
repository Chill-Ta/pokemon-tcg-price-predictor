"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Award,
  CalendarClock,
  Cpu,
  Database,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Upload,
} from "lucide-react";
import {
  fetchCardForecast,
  fetchCardMonteCarlo,
  fetchDataSources,
  fmtThb,
  fmtUsd,
  predictCustomCard,
  searchCatalogCards,
  syncTcgcsvPrices,
  uploadPriceChartingCsv,
} from "@/lib/apiClient";
import type {
  CardForecastMetrics,
  CardGrade,
  CatalogCardForecastResponse,
  CatalogCardSummary,
  CustomCardInput,
  DataSourcesStatus,
  MonteCarloResponse,
  PokemonMetadata,
} from "@/lib/types";

interface Props {
  meta: PokemonMetadata;
  isDark?: boolean;
}

const HORIZON_PRESETS = [
  { label: "1 Month", weeks: 4 },
  { label: "3 Months", weeks: 13 },
  { label: "6 Months", weeks: 26 },
  { label: "1 Year", weeks: 52 },
  { label: "2 Years", weeks: 104 },
  { label: "3 Years", weeks: 156 },
  { label: "4 Years", weeks: 208 },
  { label: "5 Years", weeks: 260 },
] as const;

function formatHorizonEn(weeks: number): string {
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

function translateDriverLabel(label: string): string {
  if (!/[\u0E00-\u0E7F]/.test(label)) return label;
  const lower = label.toLowerCase();
  if (lower.includes("4w") || label.includes("4 สัปดาห์")) return "4-Week Price Momentum";
  if (lower.includes("1w") || label.includes("1 สัปดาห์")) return "1-Week Price Momentum";
  if (lower.includes("vol") || label.includes("ซื้อขาย") || label.includes("วอลุ่ม")) {
    return "Trading Activity & Volume Surge";
  }
  if (label.includes("ผันผวน") || lower.includes("volatility")) return "Price Volatility";
  if (label.includes("อายุ") || lower.includes("age")) return "Card Age & Vintage Factor";
  if (label.includes("หายาก") || lower.includes("rarity")) return "Card Rarity Tier";
  if (label.includes("นิยม") || lower.includes("popularity")) return "Pokémon Popularity";
  return label.replace(/[^\x20-\x7E]/g, "").trim() || "Market Trend Factor";
}

export default function CardForecasterTab({ meta, isDark = false }: Props) {
  const gridColor = isDark ? "#1e293b" : "#e2e8f0";
  const cardBgFill = isDark ? "#0f172a" : "#ffffff";
  const [subMode, setSubMode] = useState<"catalog" | "custom">("catalog");
  const [chartCurrency, setChartCurrency] = useState<"THB" | "USD">("THB");
  const [horizonWeeks, setHorizonWeeks] = useState<number>(52);
  const [grade, setGrade] = useState<CardGrade>("raw");

  // External Data Sources (TCGCSV Live Daily + PriceCharting Multi-Year & PSA 9/10)
  const [dataSources, setDataSources] = useState<DataSourcesStatus | null>(null);
  const [syncingTcgcsv, setSyncingTcgcsv] = useState(false);
  const [uploadingPc, setUploadingPc] = useState(false);
  const [sourceMsg, setSourceMsg] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const pcFileRef = useRef<HTMLInputElement | null>(null);

  // Mode A: Real Catalog Search
  const [query, setQuery] = useState("Charizard");
  const [cards, setCards] = useState<CatalogCardSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [catalogResp, setCatalogResp] = useState<CatalogCardForecastResponse | null>(null);
  const [loadingCard, setLoadingCard] = useState(false);

  // Long-Term Monte Carlo Simulation (1-5 Years)
  const [mcYears, setMcYears] = useState<number>(1);
  const [mcScenario, setMcScenario] = useState<"bear" | "base" | "bull">("base");
  const [mcResp, setMcResp] = useState<MonteCarloResponse | null>(null);
  const [loadingMc, setLoadingMc] = useState(false);

  // Mode B: Custom What-If Simulator
  const [customForm, setCustomForm] = useState<CustomCardInput>({
    card_name: "Charizard ex SIR",
    rarity: meta.encoders.rarities[0] ?? "Rare Holo",
    series: meta.encoders.series_list[0] ?? "Base",
    artist: meta.encoders.artists[0] ?? "Mitsuhiro Arita",
    is_holofoil: true,
    card_age_years: 8,
    popularity_rank_num: 1,
    current_price_usd: 55,
    return_1w_pct: 3.5,
    return_4w_pct: 9.0,
    volatility_4w: 0.09,
    weekly_volume: 15,
    vol_surge_ratio: 1.8,
    horizon_weeks: 52,
  });
  const [customPred, setCustomPred] = useState<CardForecastMetrics | null>(null);

  const horizonText = formatHorizonEn(horizonWeeks);

  const handleSelectHorizon = (weeks: number) => {
    const clamped = Math.max(1, Math.min(260, weeks));
    setHorizonWeeks(clamped);
    setCustomForm((prev) => ({ ...prev, horizon_weeks: clamped }));
    if (clamped >= 52) {
      setMcYears(Math.max(1, Math.min(5, Math.round(clamped / 52))));
    }
  };

  useEffect(() => {
    let cancelled = false;
    fetchDataSources()
      .then((ds) => {
        if (!cancelled) setDataSources(ds);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [refreshTick]);

  const handleSyncTcgcsv = async () => {
    setSyncingTcgcsv(true);
    setSourceMsg(null);
    try {
      const res = await syncTcgcsvPrices();
      setSourceMsg(
        `Updated TCGCSV live prices for ${res.matchedCards.toLocaleString()}/${res.totalCatalogCards.toLocaleString()} cards (${res.snapshotDate}) in ${res.elapsedSec}s`
      );
      setRefreshTick((t) => t + 1);
    } catch (err) {
      setSourceMsg(err instanceof Error ? err.message : "Failed to sync TCGCSV prices.");
    } finally {
      setSyncingTcgcsv(false);
    }
  };

  const handleUploadPriceCharting = async (file: File) => {
    setUploadingPc(true);
    setSourceMsg(null);
    try {
      const res = await uploadPriceChartingCsv(file);
      setSourceMsg(
        `Imported PriceCharting (${res.fileSaved}): matched ${res.matchedCards.toLocaleString()} cards (${res.multiYearCards.toLocaleString()} with multi-year history)`
      );
      setRefreshTick((t) => t + 1);
    } catch (err) {
      setSourceMsg(err instanceof Error ? err.message : "Failed to import PriceCharting file.");
    } finally {
      setUploadingPc(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    const t = setTimeout(async () => {
      try {
        const res = await searchCatalogCards(query, 18);
        if (!cancelled) {
          setCards(res.cards);
          if (!selectedId && res.cards.length > 0) {
            setSelectedId(res.cards[0].card_variant_id);
          }
        }
      } catch (e) {
        console.error(e);
      }
    }, 150);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [query, selectedId, refreshTick]);

  useEffect(() => {
    if (!selectedId) return;
    let cancelled = false;
    setLoadingCard(true);
    const t = setTimeout(async () => {
      try {
        const data = await fetchCardForecast(selectedId, horizonWeeks, grade);
        if (!cancelled) setCatalogResp(data);
      } catch (e) {
        console.error(e);
      } finally {
        if (!cancelled) setLoadingCard(false);
      }
    }, 80);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [selectedId, horizonWeeks, grade, refreshTick]);

  useEffect(() => {
    if (!selectedId) return;
    let cancelled = false;
    setLoadingMc(true);
    (async () => {
      try {
        const res = await fetchCardMonteCarlo(selectedId, mcYears, mcScenario, grade);
        if (!cancelled) setMcResp(res);
      } catch (e) {
        console.error(e);
      } finally {
        if (!cancelled) setLoadingMc(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedId, mcYears, mcScenario, grade, refreshTick]);

  useEffect(() => {
    if (subMode !== "custom") return;
    let cancelled = false;
    const t = setTimeout(async () => {
      try {
        const res = await predictCustomCard(customForm);
        if (!cancelled) setCustomPred(res);
      } catch (e) {
        console.error(e);
      }
    }, 100);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [customForm, subMode]);

  const activeForecast = subMode === "catalog" ? catalogResp?.forecast : customPred;
  const translatedDrivers = activeForecast
    ? activeForecast.drivers.map((d) => ({
        ...d,
        label: translateDriverLabel(d.label),
      }))
    : [];

  const signalStyle = (sig?: string) => {
    if (sig === "Bullish") return "bg-emerald-100 text-emerald-800 border-emerald-200";
    if (sig === "Bearish") return "bg-rose-100 text-rose-800 border-rose-200";
    return "bg-slate-100 text-slate-700 border-slate-200";
  };

  const signalLabelEn = (sig?: string) => {
    if (sig === "Bullish") return "Upward Trend";
    if (sig === "Bearish") return "Downward Trend";
    return "Steady";
  };

  return (
    <div className="space-y-5">
      {/* Mode Switcher + Horizon Selector (1W to 5Y) */}
      <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
            <button
              type="button"
              onClick={() => setSubMode("catalog")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 transition ${
                subMode === "catalog"
                  ? "bg-slate-900 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Search className="h-3.5 w-3.5" />
              Search English Catalog (1,200 cards)
            </button>
            <button
              type="button"
              onClick={() => setSubMode("custom")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 transition ${
                subMode === "custom"
                  ? "bg-slate-900 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Custom What-If Simulator
            </button>
          </div>

          <div className="text-xs text-slate-500">
            Reference FX Rate:{" "}
            <strong className="font-mono text-slate-800">
              1 USD = ฿{meta.usd_to_thb}
            </strong>
          </div>
        </div>

        {/* Forecast Horizon Picker (Up to 5 Years) */}
        <div className="flex flex-col gap-3 border-t border-slate-100 pt-3 md:flex-row md:items-center md:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
              <CalendarClock className="h-4 w-4 text-amber-600" />
              Forecast Horizon:
            </span>
            <div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1 text-xs font-semibold">
              {HORIZON_PRESETS.map((preset) => (
                <button
                  key={preset.weeks}
                  type="button"
                  onClick={() => handleSelectHorizon(preset.weeks)}
                  className={`rounded-lg px-2.5 py-1 transition ${
                    horizonWeeks === preset.weeks
                      ? "bg-amber-500 text-slate-950 shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-3 md:min-w-[240px]">
            <input
              type="range"
              min={1}
              max={260}
              step={1}
              value={horizonWeeks}
              onChange={(e) => handleSelectHorizon(Number(e.target.value))}
              aria-label="Forecast horizon in weeks"
              className="w-full accent-amber-500"
            />
            <span className="shrink-0 rounded-lg bg-amber-50 px-2.5 py-1 font-mono text-xs font-bold text-amber-900 ring-1 ring-amber-200">
              {horizonText}
            </span>
          </div>
        </div>

        {/* Grade Tier (Raw / PSA 9 / PSA 10) + Live Data Sources Bar */}
        {subMode === "catalog" && (
          <div className="flex flex-col gap-3 border-t border-slate-100 pt-3 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                <Award className="h-4 w-4 text-indigo-600" />
                Card Condition / Grade:
              </span>
              <div className="flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
                {(
                  [
                    ["raw", "Raw (Ungraded)"],
                    ["psa9", "PSA 9"],
                    ["psa10", "PSA 10"],
                  ] as const
                ).map(([gKey, gLabel]) => (
                  <button
                    key={gKey}
                    type="button"
                    onClick={() => setGrade(gKey)}
                    className={`rounded-lg px-3 py-1 transition ${
                      grade === gKey
                        ? "bg-indigo-600 text-white shadow-sm"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    {gLabel}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              {dataSources?.tcgcsv.loaded && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 ring-1 ring-emerald-200">
                  <Database className="h-3 w-3" />
                  Live Prices: {dataSources.tcgcsv.matchedCards.toLocaleString()} cards ({dataSources.tcgcsv.snapshotDate})
                </span>
              )}
              <button
                type="button"
                disabled={syncingTcgcsv}
                onClick={handleSyncTcgcsv}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
              >
                {syncingTcgcsv ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-600" />
                ) : (
                  <RefreshCw className="h-3.5 w-3.5 text-emerald-600" />
                )}
                Refresh Today&apos;s Prices
              </button>

              <input
                ref={pcFileRef}
                type="file"
                accept=".csv,.xlsx,.xls"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleUploadPriceCharting(f);
                  e.target.value = "";
                }}
              />
              <button
                type="button"
                disabled={uploadingPc}
                onClick={() => pcFileRef.current?.click()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1.5 text-[11px] font-semibold text-indigo-800 transition hover:bg-indigo-100 disabled:opacity-50"
              >
                {uploadingPc ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Upload className="h-3.5 w-3.5" />
                )}
                {dataSources?.pricecharting.loaded
                  ? `Real PSA Data (${dataSources.pricecharting.matchedCards} cards)`
                  : "Upload PSA 9/10 File (.xlsx / .csv)"}
              </button>
            </div>
          </div>
        )}

        {sourceMsg && (
          <div className="rounded-lg bg-slate-900 px-3 py-2 text-xs font-medium text-amber-200">
            {sourceMsg}
          </div>
        )}
      </div>

      {subMode === "catalog" ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Left: Card Search List */}
          <div className="space-y-4 lg:col-span-4">
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search card name e.g. Charizard, Pikachu, Umbreon..."
                  className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-xs focus:border-amber-500 focus:outline-none"
                />
              </div>

              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {["Charizard", "Pikachu", "Umbreon", "Mewtwo", "Gengar", "Lugia"].map(
                  (tag) => (
                    <button
                      key={tag}
                      type="button"
                      onClick={() => {
                        setQuery(tag);
                        setSelectedId(null);
                      }}
                      className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-amber-100 hover:text-amber-900"
                    >
                      {tag}
                    </button>
                  )
                )}
              </div>

              <div className="mt-4 max-h-[540px] space-y-2 overflow-y-auto pr-1">
                {cards.map((c) => {
                  const active = c.card_variant_id === selectedId;
                  return (
                    <button
                      key={c.card_variant_id}
                      type="button"
                      onClick={() => setSelectedId(c.card_variant_id)}
                      className={`flex w-full items-center gap-3 rounded-xl border p-2.5 text-left transition ${
                        active
                          ? "border-amber-500 bg-amber-50/70 shadow-sm"
                          : "border-slate-200 bg-white hover:bg-slate-50"
                      }`}
                    >
                      <img
                        src={c.images_url}
                        alt={c.name}
                        className="h-14 w-10 shrink-0 rounded object-cover shadow-sm"
                        loading="lazy"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-xs font-bold text-slate-900">
                          {c.name}
                        </div>
                        <div className="truncate text-[11px] text-slate-500">
                          {c.collection} • {c.rarity}
                        </div>
                        <div className="mt-1 flex items-center justify-between text-xs">
                          <span className="font-mono font-semibold text-slate-900">
                            {fmtUsd(c.latest_price_usd)}{" "}
                            <span className="text-[11px] font-normal text-amber-700">
                              ({fmtThb(c.latest_price_thb)})
                            </span>
                          </span>
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Right: Real Card Image + 52W Chart + Multi-Horizon Forecast Cone */}
          <div className="space-y-5 lg:col-span-8">
            {catalogResp && (
              <>
                <div className="rounded-2xl border border-amber-200 bg-gradient-to-br from-white via-white to-amber-50/60 p-6 shadow-sm">
                  <div className="flex flex-col gap-5 sm:flex-row">
                    <img
                      src={catalogResp.card.images_url}
                      alt={catalogResp.card.name}
                      className="mx-auto h-56 w-40 shrink-0 rounded-xl object-contain shadow-md sm:mx-0"
                    />
                    <div className="flex-1 space-y-3">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <h2 className="text-xl font-bold text-slate-900">
                            {catalogResp.card.name}
                          </h2>
                          <p className="text-xs text-slate-600">
                            {catalogResp.card.collection} ({catalogResp.card.series}) •{" "}
                            {catalogResp.card.rarity} • {catalogResp.card.variant}
                          </p>
                          <p className="mt-0.5 text-[11px] text-slate-500">
                            Illustrator: {catalogResp.card.artist} | Released:{" "}
                            {catalogResp.card.release_date} | Popularity:{" "}
                            {catalogResp.card.popularity_rank}
                          </p>
                        </div>
                        <span
                          className={`rounded-full border px-3 py-1 text-xs font-bold ${signalStyle(
                            catalogResp.forecast.signal
                          )}`}
                        >
                          {signalLabelEn(catalogResp.forecast.signal)} • Chance of +5% gain:{" "}
                          {(catalogResp.forecast.bullishProb * 100).toFixed(1)}%
                        </span>
                      </div>

                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                          <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                            <span>
                              Latest Price ({grade === "raw" ? "Raw" : grade === "psa9" ? "PSA 9" : "PSA 10"})
                            </span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                                catalogResp.forecast.priceSource === "tcgcsv"
                                  ? "bg-emerald-50 text-emerald-700"
                                  : catalogResp.forecast.priceSource === "pricecharting"
                                  ? "bg-indigo-50 text-indigo-700"
                                  : "bg-slate-100 text-slate-600"
                              }`}
                            >
                              {catalogResp.forecast.priceSource === "tcgcsv"
                                ? "Live Market"
                                : catalogResp.forecast.priceSource === "pricecharting"
                                ? "PriceCharting"
                                : grade === "raw"
                                ? "TCGplayer"
                                : "Estimated"}
                            </span>
                          </div>
                          <div className="mt-0.5 text-2xl font-bold text-slate-900">
                            {fmtUsd(catalogResp.forecast.currentPriceUsd)}
                          </div>
                          <div className="text-sm font-semibold text-slate-600">
                            {fmtThb(catalogResp.forecast.currentPriceThb)}
                          </div>
                        </div>

                        <div className="rounded-xl border border-amber-300 bg-amber-50/70 p-3.5">
                          <div className="flex items-center justify-between text-[11px] font-medium text-amber-900">
                            <span>Expected Price in {horizonText}</span>
                            {loadingCard && <span>Updating...</span>}
                          </div>
                          <div className="mt-0.5 flex items-baseline gap-2">
                            <span className="text-2xl font-extrabold text-slate-900">
                              {fmtUsd(catalogResp.forecast.predictedPriceUsd)}
                            </span>
                            <span
                              className={`inline-flex items-center text-xs font-bold ${
                                catalogResp.forecast.expectedReturnPct >= 0
                                  ? "text-emerald-600"
                                  : "text-rose-600"
                              }`}
                            >
                              {catalogResp.forecast.expectedReturnPct >= 0 ? (
                                <TrendingUp className="mr-0.5 h-3.5 w-3.5" />
                              ) : (
                                <TrendingDown className="mr-0.5 h-3.5 w-3.5" />
                              )}
                              {catalogResp.forecast.expectedReturnPct >= 0 ? "+" : ""}
                              {catalogResp.forecast.expectedReturnPct.toFixed(1)}%
                            </span>
                          </div>
                          <div className="text-sm font-bold text-amber-800">
                            {fmtThb(catalogResp.forecast.predictedPriceThb)}
                          </div>
                        </div>
                      </div>

                      {catalogResp.psaSummary && (
                        <div className="grid grid-cols-3 gap-2">
                          {(
                            [
                              ["raw", "Raw (Ungraded)", catalogResp.psaSummary.rawUsd, catalogResp.psaSummary.rawThb],
                              ["psa9", "PSA 9", catalogResp.psaSummary.psa9Usd, catalogResp.psaSummary.psa9Thb],
                              ["psa10", "PSA 10", catalogResp.psaSummary.psa10Usd, catalogResp.psaSummary.psa10Thb],
                            ] as const
                          ).map(([gKey, gTitle, usdVal, thbVal]) => (
                            <button
                              key={gKey}
                              type="button"
                              onClick={() => setGrade(gKey)}
                              className={`rounded-xl border px-3 py-2 text-left transition ${
                                grade === gKey
                                  ? "border-indigo-400 bg-indigo-50/70 shadow-sm"
                                  : "border-slate-200 bg-white hover:bg-slate-50"
                              }`}
                            >
                              <div className="flex items-center justify-between text-[10px] font-semibold text-slate-500">
                                <span>{gTitle}</span>
                                {gKey !== "raw" && (
                                  <span className="text-[9px] text-indigo-600">
                                    {catalogResp.psaSummary?.psaSource === "pricecharting" ? "Real" : "Est."}
                                  </span>
                                )}
                              </div>
                              <div className="mt-0.5 font-mono text-sm font-bold text-slate-900">
                                {fmtUsd(usdVal)}
                              </div>
                              <div className="font-mono text-[11px] text-slate-600">
                                {fmtThb(thbVal)}
                              </div>
                            </button>
                          ))}
                        </div>
                      )}

                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white/90 px-3.5 py-2.5 text-xs">
                        <div>
                          <span className="text-slate-500">Expected Range (80% likely): </span>
                          <strong className="font-mono text-slate-900">
                            {fmtUsd(catalogResp.forecast.priceP10Usd)} –{" "}
                            {fmtUsd(catalogResp.forecast.priceP90Usd)}
                          </strong>{" "}
                          <span className="font-mono text-amber-700">
                            ({fmtThb(catalogResp.forecast.priceP10Thb)} –{" "}
                            {fmtThb(catalogResp.forecast.priceP90Thb)})
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-500">
                          Attribute Fair Value:{" "}
                          <strong className="text-indigo-700">
                            {fmtUsd(catalogResp.forecast.fairValueUsd)} (
                            {fmtThb(catalogResp.forecast.fairValueThb)})
                          </strong>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>

                {/* 52-Week History + Multi-Horizon Forecast Chart */}
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-slate-900">
                        Price History &amp; {horizonText} Forecast
                      </h3>
                      <p className="text-xs text-slate-500">
                        Solid line = historical sales | Dashed amber = base forecast | Shaded band = conservative to optimistic range
                      </p>
                    </div>
                    <div className="flex rounded-lg bg-slate-100 p-0.5 text-xs font-semibold">
                      {(["THB", "USD"] as const).map((cur) => (
                        <button
                          key={cur}
                          type="button"
                          onClick={() => setChartCurrency(cur)}
                          className={`rounded-md px-2.5 py-1 transition ${
                            chartCurrency === cur
                              ? "bg-white text-slate-900 shadow-sm"
                              : "text-slate-600"
                          }`}
                        >
                          {cur === "THB" ? "THB (฿)" : "USD ($)"}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="h-72 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={catalogResp.chartSeries}>
                        <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                        <XAxis dataKey="date" tick={{ fontSize: 10 }} minTickGap={28} />
                        <YAxis
                          tick={{ fontSize: 11 }}
                          tickFormatter={(v) =>
                            chartCurrency === "THB"
                              ? `฿${Math.round(v).toLocaleString()}`
                              : `$${v}`
                          }
                        />
                        <Tooltip
                          formatter={(val: number, name: string) => [
                            chartCurrency === "THB" ? fmtThb(val) : fmtUsd(val),
                            name,
                          ]}
                        />
                        <Area
                          type="monotone"
                          dataKey={chartCurrency === "THB" ? "p90_thb" : "p90_usd"}
                          name="Optimistic (High)"
                          stroke="#fbbf24"
                          fill={isDark ? "#78350f" : "#fef3c7"}
                          fillOpacity={isDark ? 0.55 : 0.65}
                        />
                        <Area
                          type="monotone"
                          dataKey={chartCurrency === "THB" ? "p10_thb" : "p10_usd"}
                          name="Conservative (Low)"
                          stroke="#fbbf24"
                          fill={cardBgFill}
                          fillOpacity={1}
                        />
                        <Line
                          type="monotone"
                          dataKey={chartCurrency === "THB" ? "actual_thb" : "actual_usd"}
                          name="Actual Price"
                          stroke={isDark ? "#f8fafc" : "#0f172a"}
                          strokeWidth={2.2}
                          dot={false}
                        />
                        <Line
                          type="monotone"
                          dataKey={chartCurrency === "THB" ? "forecast_thb" : "forecast_usd"}
                          name={`${horizonText} Forecast`}
                          stroke="#d97706"
                          strokeWidth={2.5}
                          strokeDasharray="5 4"
                          dot={{ r: 3 }}
                        />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </>
            )}

            {/* 1–5 Year Long-Term Scenario Simulation */}
            {mcResp && (
              <div className="rounded-2xl border border-indigo-200 bg-white p-5 shadow-sm">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      {mcYears}-Year Market Scenario Simulator ({mcResp.n_sims.toLocaleString()} simulated paths)
                    </h3>
                    <p className="text-xs text-slate-500">
                      Based on this card&apos;s historical behavior (avg trend {mcResp.annualized_drift_pct >= 0 ? "+" : ""}{mcResp.annualized_drift_pct}%/yr • price swing {mcResp.annualized_vol_pct}%/yr)
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="flex rounded-lg bg-slate-100 p-0.5 text-xs font-semibold">
                      {[1, 2, 3, 4, 5].map((yr) => (
                        <button
                          key={yr}
                          type="button"
                          onClick={() => setMcYears(yr)}
                          className={`rounded-md px-2.5 py-1 transition ${
                            mcYears === yr
                              ? "bg-indigo-600 text-white shadow-sm"
                              : "text-slate-600 hover:text-slate-900"
                          }`}
                        >
                          {yr}Y
                        </button>
                      ))}
                    </div>
                    <div className="flex rounded-lg bg-slate-100 p-0.5 text-xs font-semibold">
                      {(
                        [
                          ["bear", "Slow"],
                          ["base", "Normal"],
                          ["bull", "Strong"],
                        ] as const
                      ).map(([sc, lbl]) => (
                        <button
                          key={sc}
                          type="button"
                          onClick={() => setMcScenario(sc)}
                          className={`rounded-md px-2.5 py-1 transition ${
                            mcScenario === sc
                              ? "bg-slate-900 text-white shadow-sm"
                              : "text-slate-600 hover:text-slate-900"
                          }`}
                        >
                          {lbl}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

                {/* 3 Scenario KPI Boxes + Profit Prob */}
                <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-xl border border-rose-200 bg-rose-50/50 p-3">
                    <div className="text-[11px] font-medium text-rose-700">
                      Slow Market (Low)
                    </div>
                    <div className="mt-0.5 text-base font-bold text-slate-900">
                      {fmtUsd(mcResp.p10Usd)}
                    </div>
                    <div className="text-xs font-semibold text-rose-700">
                      {fmtThb(mcResp.p10Thb)}
                    </div>
                  </div>

                  <div className="rounded-xl border border-indigo-200 bg-indigo-50/60 p-3">
                    <div className="text-[11px] font-medium text-indigo-800">
                      Normal Market (Base)
                    </div>
                    <div className="mt-0.5 text-base font-bold text-slate-900">
                      {fmtUsd(mcResp.p50Usd)}
                    </div>
                    <div className="text-xs font-semibold text-indigo-700">
                      {fmtThb(mcResp.p50Thb)} ({mcResp.medianReturnPct >= 0 ? "+" : ""}
                      {mcResp.medianReturnPct}%)
                    </div>
                  </div>

                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3">
                    <div className="text-[11px] font-medium text-emerald-800">
                      Strong Market (High)
                    </div>
                    <div className="mt-0.5 text-base font-bold text-slate-900">
                      {fmtUsd(mcResp.p90Usd)}
                    </div>
                    <div className="text-xs font-semibold text-emerald-700">
                      {fmtThb(mcResp.p90Thb)}
                    </div>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                    <div className="text-[11px] font-medium text-slate-600">
                      Chance Above Today
                    </div>
                    <div className="mt-0.5 text-xl font-extrabold text-slate-900">
                      {mcResp.probProfitPct}%
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {loadingMc ? "Simulating..." : `At ${mcYears}Y (${mcResp.inferenceTimeMs} ms)`}
                    </div>
                  </div>
                </div>

                {/* Fan Chart */}
                <div className="mt-4 h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={mcResp.fanChart}>
                      <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                      <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                      <YAxis
                        tick={{ fontSize: 11 }}
                        tickFormatter={(v) =>
                          chartCurrency === "THB"
                            ? `฿${Math.round(v).toLocaleString()}`
                            : `$${v}`
                        }
                      />
                      <Tooltip
                        formatter={(val: number, name: string) => [
                          chartCurrency === "THB" ? fmtThb(val) : fmtUsd(val),
                          name,
                        ]}
                      />
                      <Area
                        type="monotone"
                        dataKey={chartCurrency === "THB" ? "p90_thb" : "p90_usd"}
                        name="Strong Market (High)"
                        stroke="#10b981"
                        fill={isDark ? "#065f46" : "#d1fae5"}
                        fillOpacity={isDark ? 0.45 : 0.55}
                      />
                      <Area
                        type="monotone"
                        dataKey={chartCurrency === "THB" ? "p10_thb" : "p10_usd"}
                        name="Slow Market (Low)"
                        stroke="#f43f5e"
                        fill={cardBgFill}
                        fillOpacity={1}
                      />
                      <Line
                        type="monotone"
                        dataKey={chartCurrency === "THB" ? "p50_thb" : "p50_usd"}
                        name="Normal Market (Base)"
                        stroke={isDark ? "#818cf8" : "#4f46e5"}
                        strokeWidth={2.8}
                        dot={{ r: 3 }}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {/* Price Drivers */}
            {activeForecast && (
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                  <ShieldCheck className="h-4 w-4 text-emerald-600" />
                  Key Factors Moving This Card&apos;s Price
                </h3>
                <div className="mt-4 h-52 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={translatedDrivers}
                      layout="vertical"
                      margin={{ top: 5, right: 20, left: 10, bottom: 5 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                      <XAxis
                        type="number"
                        tick={{ fontSize: 11 }}
                        tickFormatter={(v) => `${v >= 0 ? "+" : ""}${v}%`}
                      />
                      <YAxis
                        type="category"
                        dataKey="label"
                        width={195}
                        tick={{ fontSize: 10, fill: isDark ? "#cbd5e1" : "#334155" }}
                      />
                      <ReferenceLine x={0} stroke="#64748b" />
                      <Tooltip formatter={(v: number) => [`${v >= 0 ? "+" : ""}${v}%`, "Price Impact"]} />
                      <Bar dataKey="deltaPct" radius={[4, 4, 4, 4]}>
                        {translatedDrivers.map((d, i) => (
                          <Cell key={i} fill={d.deltaPct >= 0 ? "#10b981" : "#f43f5e"} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </div>
        </div>
      ) : (
        /* Mode B: Custom What-If Simulator */
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-7">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Sparkles className="h-4 w-4 text-amber-500" />
              Simulate Your Own Card Scenario
            </h3>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-slate-600">
                  Rarity
                </label>
                <select
                  value={customForm.rarity}
                  onChange={(e) => setCustomForm({ ...customForm, rarity: e.target.value })}
                  className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                >
                  {meta.encoders.rarities.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600">Series</label>
                <select
                  value={customForm.series}
                  onChange={(e) => setCustomForm({ ...customForm, series: e.target.value })}
                  className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                >
                  {meta.encoders.series_list.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <div className="flex justify-between text-xs">
                  <span className="text-slate-600">Current Price</span>
                  <span className="font-mono font-semibold">
                    {fmtUsd(customForm.current_price_usd)} ({fmtThb(customForm.current_price_usd * meta.usd_to_thb)})
                  </span>
                </div>
                <input
                  type="range"
                  min={2}
                  max={500}
                  step={1}
                  value={customForm.current_price_usd}
                  onChange={(e) =>
                    setCustomForm({ ...customForm, current_price_usd: Number(e.target.value) })
                  }
                  className="mt-2 w-full accent-amber-500"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs">
                  <span className="text-slate-600">Past 4-Week Return</span>
                  <span className="font-mono font-semibold">
                    {customForm.return_4w_pct >= 0 ? "+" : ""}
                    {customForm.return_4w_pct}%
                  </span>
                </div>
                <input
                  type="range"
                  min={-40}
                  max={60}
                  step={1}
                  value={customForm.return_4w_pct}
                  onChange={(e) =>
                    setCustomForm({ ...customForm, return_4w_pct: Number(e.target.value) })
                  }
                  className="mt-2 w-full accent-amber-500"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs">
                  <span className="text-slate-600">Trading Activity (vs. Normal)</span>
                  <span className="font-mono font-semibold">{customForm.vol_surge_ratio}x</span>
                </div>
                <input
                  type="range"
                  min={0.2}
                  max={6.0}
                  step={0.2}
                  value={customForm.vol_surge_ratio}
                  onChange={(e) =>
                    setCustomForm({ ...customForm, vol_surge_ratio: Number(e.target.value) })
                  }
                  className="mt-2 w-full accent-amber-500"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs">
                  <span className="text-slate-600">Card Age (Years)</span>
                  <span className="font-mono font-semibold">{customForm.card_age_years} yrs</span>
                </div>
                <input
                  type="range"
                  min={0.5}
                  max={26}
                  step={0.5}
                  value={customForm.card_age_years}
                  onChange={(e) =>
                    setCustomForm({ ...customForm, card_age_years: Number(e.target.value) })
                  }
                  className="mt-2 w-full accent-amber-500"
                />
              </div>
            </div>
          </div>

          <div className="space-y-4 lg:col-span-5">
            {customPred && (
              <div className="rounded-2xl border border-amber-200 bg-gradient-to-br from-white to-amber-50/70 p-6 shadow-sm">
                <div className="flex items-center justify-between">
                  <span
                    className={`rounded-full border px-3 py-1 text-xs font-bold ${signalStyle(
                      customPred.signal
                    )}`}
                  >
                    {signalLabelEn(customPred.signal)} • Chance of +5% gain: {(customPred.bullishProb * 100).toFixed(1)}%
                  </span>
                  <span className="inline-flex items-center gap-1 font-mono text-[11px] text-slate-500">
                    <Cpu className="h-3 w-3" /> {customPred.inferenceTimeMs} ms
                  </span>
                </div>

                <div className="mt-5">
                  <div className="text-xs text-slate-500">
                    Expected Price in {horizonText}
                  </div>
                  <div className="mt-1 text-3xl font-extrabold text-slate-900">
                    {fmtUsd(customPred.predictedPriceUsd)}{" "}
                    <span className="text-lg font-bold text-amber-700">
                      / {fmtThb(customPred.predictedPriceThb)}
                    </span>
                  </div>
                  <div className="mt-1 text-xs font-semibold text-slate-600">
                    Expected Range (80% likely): {fmtUsd(customPred.priceP10Usd)} – {fmtUsd(customPred.priceP90Usd)}{" "}
                    ({fmtThb(customPred.priceP10Thb)} – {fmtThb(customPred.priceP90Thb)})
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
