"use client";

import React, { useEffect, useState } from "react";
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
  Loader2,
  Search,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { ZoomableCardImage } from "@/components/CardZoomModal";
import GradingRoiCard from "@/components/GradingRoiCard";
import {
  fetchCardForecast,
  fetchCardMonteCarlo,
  fmtThb,
  fmtUsd,
  searchCatalogCards,
} from "@/lib/apiClient";
import {
  formatDriverLabel,
  formatHorizon,
  formatHorizonPresetLabel,
  formatScenarioAxisLabel,
  formatSignal,
  tr,
  type UiLang,
} from "@/lib/i18n";
import {
  HORIZON_PRESETS,
  ONE_DAY_WEEKS,
  rebalanceChartSeriesHalfHalf,
} from "@/lib/marketAnalytics";
import { formatEnSetName } from "@/lib/setNames";
import type {
  CardGrade,
  CatalogCardForecastResponse,
  CatalogCardSummary,
  MonteCarloResponse,
  PokemonMetadata,
} from "@/lib/types";

interface Props {
  meta: PokemonMetadata;
  isDark?: boolean;
  lang?: UiLang;
}

export default function CardForecasterTab({
  meta,
  isDark = false,
  lang = "en",
}: Props) {
  const gridColor = isDark ? "#1e293b" : "#e2e8f0";
  const cardBgFill = isDark ? "#0f172a" : "#ffffff";

  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [setName, setSetName] = useState("");
  const [rarity, setRarity] = useState("");
  const [sets, setSets] = useState<string[]>([]);
  const [setCodes, setSetCodes] = useState<Record<string, string>>({});
  const [rarities, setRarities] = useState<string[]>([]);
  const [totalCatalog, setTotalCatalog] = useState<number>(1200);
  const [chartCurrency, setChartCurrency] = useState<"THB" | "USD">("THB");
  const [horizonWeeks, setHorizonWeeks] = useState<number>(52);
  const [grade, setGrade] = useState<CardGrade>("raw");

  const [cards, setCards] = useState<CatalogCardSummary[]>([]);
  const [loadingList, setLoadingList] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [catalogResp, setCatalogResp] = useState<CatalogCardForecastResponse | null>(null);
  const [loadingCard, setLoadingCard] = useState(false);

  const [mcYears, setMcYears] = useState<number>(1);
  const [mcScenario, setMcScenario] = useState<"bear" | "base" | "bull">("base");
  const [mcResp, setMcResp] = useState<MonteCarloResponse | null>(null);
  const [loadingMc, setLoadingMc] = useState(false);

  const horizonText = formatHorizon(horizonWeeks, lang);

  const handleSelectHorizon = (weeks: number) => {
    const clamped = weeks < 0.5 ? ONE_DAY_WEEKS : Math.max(1, Math.min(260, Math.round(weeks)));
    setHorizonWeeks(clamped);
    if (clamped >= 52) {
      setMcYears(Math.max(1, Math.min(5, Math.round(clamped / 52))));
    }
  };

  useEffect(() => {
    let cancelled = false;
    const t = setTimeout(async () => {
      setLoadingList(true);
      try {
        const res = await searchCatalogCards(submittedQuery, 24, setName, rarity);
        if (!cancelled) {
          setCards(res.cards);
          if (typeof res.total_catalog === "number") setTotalCatalog(res.total_catalog);
          if (sets.length === 0 && res.sets && res.sets.length > 0) setSets(res.sets);
          if (res.set_codes && Object.keys(setCodes).length === 0) setSetCodes(res.set_codes);
          if (rarities.length === 0 && res.rarities && res.rarities.length > 0) {
            setRarities(res.rarities);
          }
          if (!selectedId && res.cards.length > 0) {
            setSelectedId(res.cards[0].card_variant_id);
          }
        }
      } catch (e) {
        console.error(e);
      } finally {
        if (!cancelled) setLoadingList(false);
      }
    }, 150);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [submittedQuery, setName, rarity, selectedId, sets.length, rarities.length, setCodes]);

  useEffect(() => {
    if (!selectedId) return;
    let cancelled = false;
    setLoadingCard(true);
    const t = setTimeout(async () => {
      try {
        const apiWeeks = horizonWeeks < 1 ? 1 : Math.round(horizonWeeks);
        const data = await fetchCardForecast(selectedId, apiWeeks, grade);
        if (!cancelled) {
          if (horizonWeeks < 0.5) {
            const f = data.forecast;
            const curUsd = f.currentPriceUsd;
            const curThb = f.currentPriceThb;
            const dayPredUsd = curUsd + (f.predictedPriceUsd - curUsd) / 7;
            const dayPredThb = curThb + (f.predictedPriceThb - curThb) / 7;
            const daySpreadScale = 1 / Math.sqrt(7);
            const dayP10Usd = dayPredUsd + (f.priceP10Usd - f.predictedPriceUsd) * daySpreadScale;
            const dayP90Usd = dayPredUsd + (f.priceP90Usd - f.predictedPriceUsd) * daySpreadScale;
            const dayP10Thb = dayPredThb + (f.priceP10Thb - f.predictedPriceThb) * daySpreadScale;
            const dayP90Thb = dayPredThb + (f.priceP90Thb - f.predictedPriceThb) * daySpreadScale;
            const dayRetPct = ((dayPredUsd - curUsd) / Math.max(0.01, curUsd)) * 100;
            setCatalogResp({
              ...data,
              forecast: {
                ...f,
                predictedPriceUsd: dayPredUsd,
                predictedPriceThb: dayPredThb,
                priceP10Usd: dayP10Usd,
                priceP90Usd: dayP90Usd,
                priceP10Thb: dayP10Thb,
                priceP90Thb: dayP90Thb,
                expectedReturnPct: Number(dayRetPct.toFixed(2)),
              },
            });
          } else {
            setCatalogResp(data);
          }
        }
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
  }, [selectedId, horizonWeeks, grade]);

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
  }, [selectedId, mcYears, mcScenario, grade]);

  const activeForecast = catalogResp?.forecast;
  const translatedDrivers = activeForecast
    ? activeForecast.drivers.map((d) => ({
        ...d,
        label: formatDriverLabel(d.label, lang),
      }))
    : [];

  const signalStyle = (sig?: string) => {
    if (sig === "Bullish") return "bg-emerald-100 text-emerald-800 border-emerald-200";
    if (sig === "Bearish") return "bg-rose-100 text-rose-800 border-rose-200";
    return "bg-slate-100 text-slate-700 border-slate-200";
  };

  return (
    <div className="space-y-5">
      {/* Top Control Bar (identical layout to Thai & Japanese tabs) */}
      <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white shadow-sm">
              <Search className="h-3.5 w-3.5" />
              {tr(
                lang,
                `Search English Catalog (${totalCatalog.toLocaleString()} cards)`,
                `ค้นหาการ์ดภาษาอังกฤษ (${totalCatalog.toLocaleString()} ใบ)`
              )}
            </span>
            <select
              value={setName}
              onChange={(e) => {
                setSetName(e.target.value);
                setSelectedId(null);
              }}
              className="w-52 shrink-0 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-amber-500 focus:bg-white focus:outline-none"
            >
              <option value="">{tr(lang, "All Sets", "ทุกชุดการ์ด")}</option>
              {sets.map((s) => (
                <option key={s} value={s}>
                  {formatEnSetName(s, setCodes[s])}
                </option>
              ))}
            </select>
            <select
              value={rarity}
              onChange={(e) => {
                setRarity(e.target.value);
                setSelectedId(null);
              }}
              className="w-40 shrink-0 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-amber-500 focus:bg-white focus:outline-none"
            >
              <option value="">{tr(lang, "All Rarities", "ทุกระดับความหายาก")}</option>
              {(rarities.length > 0 ? rarities : meta.encoders.rarities).map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>

          <div className="text-xs text-slate-500">
            {tr(lang, "Reference FX Rate:", "อัตราแลกเปลี่ยนอ้างอิง:")}{" "}
            <strong className="font-mono text-slate-800">
              1 USD = ฿{meta.usd_to_thb}
            </strong>
          </div>
        </div>

        {/* Forecast Horizon Picker */}
        <div className="flex flex-col gap-3 border-t border-slate-100 pt-3 md:flex-row md:items-center md:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
              <CalendarClock className="h-4 w-4 text-amber-600" />
              {tr(lang, "Forecast Horizon:", "ระยะเวลาทำนายล่วงหน้า:")}
            </span>
            <div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1 text-xs font-semibold">
              {HORIZON_PRESETS.map((preset) => (
                <button
                  key={preset.weeks}
                  type="button"
                  onClick={() => handleSelectHorizon(preset.weeks)}
                  className={`rounded-lg px-2 py-1 transition ${
                    Math.abs(horizonWeeks - preset.weeks) < 0.01
                      ? "bg-amber-500 text-slate-950 shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {formatHorizonPresetLabel(preset.weeks, lang)}
                </button>
              ))}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            <input
              type="range"
              min={0}
              max={260}
              step={1}
              value={horizonWeeks < 1 ? 0 : Math.round(horizonWeeks)}
              onChange={(e) => {
                const v = Number(e.target.value);
                handleSelectHorizon(v === 0 ? ONE_DAY_WEEKS : v);
              }}
              aria-label={tr(lang, "Forecast horizon in weeks", "ระยะเวลาทำนายล่วงหน้า (สัปดาห์)")}
              className="w-32 shrink-0 accent-amber-500 sm:w-40"
            />
            <span className="w-[116px] shrink-0 whitespace-nowrap rounded-lg bg-amber-50 px-2.5 py-1 text-center font-mono text-xs font-bold tabular-nums text-amber-900 ring-1 ring-amber-200">
              {horizonText}
            </span>
          </div>
        </div>

        {/* Card Condition / Grade Selector */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
              <Award className="h-4 w-4 text-indigo-600" />
              {tr(lang, "Card Condition / Grade:", "เกรดการ์ดที่ทำนาย:")}
            </span>
            <div className="flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
              {(
                [
                  ["raw", tr(lang, "Raw (Ungraded)", "การ์ดดิบ (ไม่เกรด)")],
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

          <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 ring-1 ring-emerald-200">
            {tr(
              lang,
              "English Market Data: 52-Week Real History (TCGCSV & TCGplayer)",
              "ข้อมูลตลาดอังกฤษ: ราคาย้อนหลังจริง 52 สัปดาห์ (TCGCSV & TCGplayer)"
            )}
          </span>
        </div>
      </div>

      {/* Main 12-Column Split */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Card Search List */}
        <div className="lg:relative lg:col-span-4 lg:min-h-[640px]">
          <div className="flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-sm lg:absolute lg:inset-0">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setSubmittedQuery(query);
                setSelectedId(null);
              }}
              className="flex items-center gap-1.5"
            >
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={tr(
                    lang,
                    "Search card name e.g. Charizard...",
                    "พิมพ์ชื่อการ์ด เช่น Charizard..."
                  )}
                  className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-xs focus:border-amber-500 focus:outline-none"
                />
              </div>
              <button
                type="submit"
                className="inline-flex shrink-0 items-center gap-1 rounded-xl bg-amber-500 px-3 py-2 text-xs font-semibold text-slate-950 shadow-sm transition hover:bg-amber-400"
              >
                <Search className="h-3.5 w-3.5" />
                {tr(lang, "Search", "ค้นหา")}
              </button>
            </form>

            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {["Charizard", "Pikachu", "Umbreon", "Mewtwo", "Gengar", "Lugia"].map((tag) => (
                <button
                  key={tag}
                  type="button"
                  onClick={() => {
                    setQuery(tag);
                  }}
                  className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-amber-100 hover:text-amber-900"
                >
                  {tag}
                </button>
              ))}
            </div>

            <div className="mt-3 flex items-center justify-between px-0.5 text-[11px] text-slate-500">
              <span>
                {tr(
                  lang,
                  `Showing ${cards.length} English cards`,
                  `แสดงการ์ดอังกฤษ ${cards.length} ใบ`
                )}
              </span>
              {loadingList && <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-500" />}
            </div>

            <div className="mt-2 max-h-[540px] min-h-0 flex-1 space-y-2 overflow-y-auto pr-1 lg:max-h-none">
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
                      <div className="truncate text-xs font-bold text-slate-900">{c.name}</div>
                      <div className="truncate text-[11px] text-slate-500">
                        {c.collection} • {c.rarity}
                      </div>
                      <div className="mt-1 flex items-center justify-between text-xs">
                        <span className="font-mono font-semibold text-slate-900">
                          {fmtThb(c.latest_price_thb)}{" "}
                          <span className="text-[11px] font-normal text-amber-700">
                            ({fmtUsd(c.latest_price_usd)})
                          </span>
                        </span>
                      </div>
                    </div>
                  </button>
                );
              })}
              {!loadingList && cards.length === 0 && (
                <p className="py-10 text-center text-xs text-slate-500">
                  {tr(
                    lang,
                    "No matching English cards found. Try another keyword or clear your filters.",
                    "ไม่พบการ์ดอังกฤษที่ตรงกับคำค้นหา ลองเปลี่ยนคำค้นหรือล้างตัวกรอง"
                  )}
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Right: Hero Card + Charts + Grading ROI */}
        <div className="space-y-5 lg:col-span-8">
          {catalogResp && (
            <>
              <div className="overflow-hidden rounded-2xl border border-amber-200 bg-gradient-to-br from-white via-white to-amber-50/60 p-6 shadow-sm">
                <div className="flex flex-col gap-5 sm:flex-row">
                  <ZoomableCardImage
                    src={catalogResp.card.images_url}
                    alt={catalogResp.card.name}
                    subtitle={`${formatEnSetName(catalogResp.card.collection, setCodes[catalogResp.card.collection])} • ${catalogResp.card.rarity}`}
                  />
                  <div className="min-w-0 flex-1 space-y-3">
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <h2
                          title={catalogResp.card.name}
                          className="min-w-0 flex-1 break-words text-lg font-bold leading-snug text-slate-900 sm:text-xl"
                        >
                          {catalogResp.card.name}
                        </h2>
                        <span
                          className={`shrink-0 whitespace-nowrap rounded-full border px-2.5 py-1 text-[11px] font-bold ${signalStyle(
                            catalogResp.forecast.signal
                          )}`}
                        >
                          {formatSignal(catalogResp.forecast.signal, lang)} •{" "}
                          {tr(lang, "Chance of +5% gain:", "โอกาสราคาขึ้นเกิน 5%:")}{" "}
                          {(catalogResp.forecast.bullishProb * 100).toFixed(1)}%
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-600">
                        {formatEnSetName(
                          catalogResp.card.collection,
                          setCodes[catalogResp.card.collection]
                        )}{" "}
                        • {catalogResp.card.series} • {catalogResp.card.rarity} •{" "}
                        {catalogResp.card.variant}
                      </p>
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        {tr(lang, "Illustrator:", "นักวาด:")}{" "}
                        {catalogResp.card.artist || "Unknown"} |{" "}
                        {tr(lang, "Released:", "วางจำหน่าย:")}{" "}
                        {catalogResp.card.release_date.replace(/-/g, "/")}
                      </p>
                    </div>

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                        <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                          <span>
                            {tr(lang, "Latest Price", "ราคาล่าสุด")} (
                            {grade === "raw"
                              ? tr(lang, "Raw", "การ์ดดิบ")
                              : grade === "psa9"
                              ? "PSA 9"
                              : "PSA 10"}
                            )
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
                              ? tr(lang, "Live Market", "ราคาตลาดล่าสุด")
                              : catalogResp.forecast.priceSource === "pricecharting"
                              ? "PriceCharting"
                              : grade === "raw"
                              ? "TCGplayer"
                              : tr(lang, "Estimated", "ประมาณการ")}
                          </span>
                        </div>
                        <div className="mt-0.5 text-2xl font-bold tabular-nums text-slate-900">
                          {fmtThb(catalogResp.forecast.currentPriceThb)}
                        </div>
                        <div className="text-sm font-semibold tabular-nums text-slate-600">
                          {fmtUsd(catalogResp.forecast.currentPriceUsd)}
                        </div>
                      </div>

                      <div className="rounded-xl border border-amber-300 bg-amber-50/70 p-3.5">
                        <div className="flex items-center justify-between text-[11px] font-medium text-amber-900">
                          <span>
                            {tr(
                              lang,
                              `Expected Price in ${horizonText}`,
                              `ราคาคาดการณ์อีก ${horizonText}`
                            )}
                          </span>
                          {loadingCard && (
                            <span>{tr(lang, "Updating...", "กำลังอัปเดต...")}</span>
                          )}
                        </div>
                        <div className="mt-0.5 flex items-baseline gap-2">
                          <span className="text-2xl font-extrabold tabular-nums text-slate-900">
                            {fmtThb(catalogResp.forecast.predictedPriceThb)}
                          </span>
                          <span
                            className={`inline-flex items-center text-xs font-bold tabular-nums ${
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
                        <div className="text-sm font-bold tabular-nums text-amber-800">
                          {fmtUsd(catalogResp.forecast.predictedPriceUsd)}
                        </div>
                      </div>
                    </div>

                    {catalogResp.psaSummary && (
                      <div className="grid grid-cols-3 gap-2">
                        {(
                          [
                            [
                              "raw",
                              tr(lang, "Raw (Ungraded)", "การ์ดดิบ (ไม่เกรด)"),
                              catalogResp.psaSummary.rawUsd,
                              catalogResp.psaSummary.rawThb,
                            ],
                            [
                              "psa9",
                              "PSA 9",
                              catalogResp.psaSummary.psa9Usd,
                              catalogResp.psaSummary.psa9Thb,
                            ],
                            [
                              "psa10",
                              "PSA 10",
                              catalogResp.psaSummary.psa10Usd,
                              catalogResp.psaSummary.psa10Thb,
                            ],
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
                                  {catalogResp.psaSummary?.psaSource === "pricecharting"
                                    ? tr(lang, "Real", "ราคาจริง")
                                    : tr(lang, "Est.", "ประมาณการ")}
                                </span>
                              )}
                            </div>
                            <div className="mt-0.5 font-mono text-sm font-bold text-slate-900">
                              {fmtThb(thbVal)}
                            </div>
                            <div className="font-mono text-[11px] text-slate-600">
                              {fmtUsd(usdVal)}
                            </div>
                          </button>
                        ))}
                      </div>
                    )}

                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white/90 px-3.5 py-2.5 text-xs">
                      <div>
                        <span className="text-slate-500">
                          {tr(lang, "Expected Range (80% likely): ", "ช่วงราคาที่เป็นไปได้ (โอกาส 80%): ")}
                        </span>
                        <strong className="font-mono text-slate-900">
                          {fmtThb(catalogResp.forecast.priceP10Thb)} –{" "}
                          {fmtThb(catalogResp.forecast.priceP90Thb)}
                        </strong>{" "}
                        <span className="font-mono text-amber-700">
                          ({fmtUsd(catalogResp.forecast.priceP10Usd)} –{" "}
                          {fmtUsd(catalogResp.forecast.priceP90Usd)})
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {tr(lang, "Attribute Fair Value:", "ราคาประเมินพื้นฐาน:")}{" "}
                        <strong className="text-indigo-700">
                          {fmtThb(catalogResp.forecast.fairValueThb)} (
                          {fmtUsd(catalogResp.forecast.fairValueUsd)})
                        </strong>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* History + Forecast Chart */}
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="mb-3 flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <h3 className="text-sm font-semibold text-slate-900">
                      {tr(
                        lang,
                        `Price History & ${horizonText} Forecast`,
                        `กราฟราคาย้อนหลัง + แนวโน้มล่วงหน้า ${horizonText}`
                      )}
                    </h3>
                    <p className="text-xs text-slate-500">
                      {tr(
                        lang,
                        "Solid line = historical sales | Dashed amber = base forecast | Shaded band = conservative to optimistic range",
                        "เส้นทึบ = ราคาซื้อขายจริง | เส้นประสีส้ม = ราคาคาดการณ์ | แถบสีเหลือง = ช่วงราคาต่ำสุด–สูงสุดที่เป็นไปได้"
                      )}
                    </p>
                  </div>
                  <div className="flex shrink-0 rounded-lg bg-slate-100 p-0.5 text-xs font-semibold">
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
                        {cur === "THB" ? tr(lang, "THB (฿)", "บาท (฿)") : "USD ($)"}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart
                      data={rebalanceChartSeriesHalfHalf(catalogResp.chartSeries, horizonWeeks)}
                    >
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
                        name={tr(lang, "Optimistic (High)", "กรณีตลาดดี (สูงสุดที่คาด)")}
                        stroke="#fbbf24"
                        fill={isDark ? "#78350f" : "#fef3c7"}
                        fillOpacity={isDark ? 0.55 : 0.65}
                      />
                      <Area
                        type="monotone"
                        dataKey={chartCurrency === "THB" ? "p10_thb" : "p10_usd"}
                        name={tr(lang, "Conservative (Low)", "กรณีตลาดแย่ (ต่ำสุดที่คาด)")}
                        stroke="#fbbf24"
                        fill={cardBgFill}
                        fillOpacity={1}
                      />
                      <Line
                        type="monotone"
                        dataKey={chartCurrency === "THB" ? "actual_thb" : "actual_usd"}
                        name={tr(lang, "Actual Price", "ราคาจริง")}
                        stroke={isDark ? "#f8fafc" : "#0f172a"}
                        strokeWidth={2.2}
                        dot={false}
                      />
                      <Line
                        type="monotone"
                        dataKey={chartCurrency === "THB" ? "forecast_thb" : "forecast_usd"}
                        name={tr(lang, `${horizonText} Forecast`, `คาดการณ์ ${horizonText}`)}
                        stroke="#d97706"
                        strokeWidth={2.5}
                        strokeDasharray="5 4"
                        dot={false}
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
                    {tr(
                      lang,
                      `${mcYears}-Year Market Scenario Simulator (${mcResp.n_sims.toLocaleString()} simulated paths)`,
                      `จำลองสถานการณ์ตลาดระยะยาว ${mcYears} ปี (จำลอง ${mcResp.n_sims.toLocaleString()} รูปแบบ)`
                    )}
                  </h3>
                  <p className="text-xs text-slate-500">
                    {tr(
                      lang,
                      `Based on this card's historical behavior (avg trend ${mcResp.annualized_drift_pct >= 0 ? "+" : ""}${mcResp.annualized_drift_pct}%/yr • price swing ${mcResp.annualized_vol_pct}%/yr)`,
                      `จำลองจากสถิติราคาจริงของการ์ด (แนวโน้มเฉลี่ย ${mcResp.annualized_drift_pct >= 0 ? "+" : ""}${mcResp.annualized_drift_pct}%/ปี • ความผันผวน ${mcResp.annualized_vol_pct}%/ปี)`
                    )}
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
                        {yr}
                        {tr(lang, "Y", " ปี")}
                      </button>
                    ))}
                  </div>
                  <div className="flex rounded-lg bg-slate-100 p-0.5 text-xs font-semibold">
                    {(
                      [
                        ["bear", tr(lang, "Slow", "ซบเซา")],
                        ["base", tr(lang, "Normal", "ปกติ")],
                        ["bull", tr(lang, "Strong", "ขาขึ้น")],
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

              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-xl border border-rose-200 bg-rose-50/50 p-3">
                  <div className="text-[11px] font-medium text-rose-700">
                    {tr(lang, "Slow Market (Low)", "กรณีตลาดซบเซา (แนวรับ)")}
                  </div>
                  <div className="mt-0.5 text-base font-bold text-slate-900">
                    {fmtThb(mcResp.p10Thb)}
                  </div>
                  <div className="text-xs font-semibold text-rose-700">
                    {fmtUsd(mcResp.p10Usd)}
                  </div>
                </div>

                <div className="rounded-xl border border-indigo-200 bg-indigo-50/60 p-3">
                  <div className="text-[11px] font-medium text-indigo-800">
                    {tr(lang, "Normal Market (Base)", "กรณีปกติ (ค่ากลางที่คาด)")}
                  </div>
                  <div className="mt-0.5 text-base font-bold text-slate-900">
                    {fmtThb(mcResp.p50Thb)}
                  </div>
                  <div className="text-xs font-semibold text-indigo-700">
                    {fmtUsd(mcResp.p50Usd)} ({mcResp.medianReturnPct >= 0 ? "+" : ""}
                    {mcResp.medianReturnPct}%)
                  </div>
                </div>

                <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3">
                  <div className="text-[11px] font-medium text-emerald-800">
                    {tr(lang, "Strong Market (High)", "กรณีตลาดคึกคัก (แนวต้าน)")}
                  </div>
                  <div className="mt-0.5 text-base font-bold text-slate-900">
                    {fmtThb(mcResp.p90Thb)}
                  </div>
                  <div className="text-xs font-semibold text-emerald-700">
                    {fmtUsd(mcResp.p90Usd)}
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-600">
                    {tr(lang, "Chance Above Today", "โอกาสราคาสูงกว่าวันนี้")}
                  </div>
                  <div className="mt-0.5 text-xl font-extrabold text-slate-900">
                    {mcResp.probProfitPct}%
                  </div>
                  <div className="text-[11px] text-slate-500">
                    {loadingMc
                      ? tr(lang, "Simulating...", "กำลังจำลอง...")
                      : tr(
                          lang,
                          `At ${mcYears}Y (${mcResp.inferenceTimeMs} ms)`,
                          `ครบ ${mcYears} ปี (${mcResp.inferenceTimeMs} ms)`
                        )}
                  </div>
                </div>
              </div>

              <div className="mt-4 h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart
                    data={mcResp.fanChart.map((pt) => ({
                      ...pt,
                      label: formatScenarioAxisLabel(pt.label, lang),
                    }))}
                  >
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
                      name={tr(lang, "Strong Market (High)", "กรณีตลาดคึกคัก (แนวต้าน)")}
                      stroke="#10b981"
                      fill={isDark ? "#065f46" : "#d1fae5"}
                      fillOpacity={isDark ? 0.45 : 0.55}
                    />
                    <Area
                      type="monotone"
                      dataKey={chartCurrency === "THB" ? "p10_thb" : "p10_usd"}
                      name={tr(lang, "Slow Market (Low)", "กรณีตลาดซบเซา (แนวรับ)")}
                      stroke="#f43f5e"
                      fill={cardBgFill}
                      fillOpacity={1}
                    />
                    <Line
                      type="monotone"
                      dataKey={chartCurrency === "THB" ? "p50_thb" : "p50_usd"}
                      name={tr(lang, "Normal Market (Base)", "กรณีปกติ (ค่ากลาง)")}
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
                {tr(
                  lang,
                  "Key Factors Moving This Card's Price",
                  "ปัจจัยสำคัญที่ส่งผลต่อราคาการ์ดใบนี้"
                )}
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
                    <Tooltip
                      formatter={(v: number) => [
                        `${v >= 0 ? "+" : ""}${v}%`,
                        tr(lang, "Price Impact", "ผลกระทบต่อราคา"),
                      ]}
                    />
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

          {/* Grading Profitability (PSA vs CGC) for English Cards */}
          {catalogResp && (
            <GradingRoiCard
              market="en"
              rawPriceThb={
                catalogResp.psaSummary?.rawThb ?? catalogResp.forecast.currentPriceThb
              }
              expectedReturn4wPct={
                (catalogResp.forecast.expectedReturnPct * 4) / Math.max(4, horizonWeeks)
              }
              psa9ThbOverride={catalogResp.psaSummary?.psa9Thb}
              psa10ThbOverride={catalogResp.psaSummary?.psa10Thb}
              usdToThb={meta.usd_to_thb}
              lang={lang}
            />
          )}
        </div>
      </div>
    </div>
  );
}
