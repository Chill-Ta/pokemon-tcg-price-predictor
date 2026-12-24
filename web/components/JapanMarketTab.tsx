"use client";

import React, { useEffect, useMemo, useState } from "react";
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
import { fetchJpCardDetail, fmtThb, fmtUsd, searchJpCards } from "@/lib/apiClient";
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
  buildJpDrivers,
  buildJpScaledChartSeries,
  buildMarketScenario,
  computeGradeSummary,
  HORIZON_PRESETS,
  ONE_DAY_WEEKS,
  scaleForecastToHorizon,
} from "@/lib/marketAnalytics";
import { formatJpSetName } from "@/lib/setNames";
import type { CardGrade, JpCardDetailResponse, JpCardItem } from "@/lib/types";

interface Props {
  isDark?: boolean;
  usdToThb?: number;
  lang?: UiLang;
}

function signalStyle(sig?: string) {
  if (sig === "Bullish") return "bg-emerald-100 text-emerald-800 border-emerald-200";
  if (sig === "Bearish") return "bg-rose-100 text-rose-800 border-rose-200";
  return "bg-slate-100 text-slate-700 border-slate-200";
}

export default function JapanMarketTab({
  isDark = false,
  usdToThb = 34.5,
  lang = "en",
}: Props) {
  const gridColor = isDark ? "#1e293b" : "#e2e8f0";
  const cardBgFill = isDark ? "#0f172a" : "#ffffff";

  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [setCode, setSetCode] = useState("");
  const [rarity, setRarity] = useState("");
  const [chartCurrency, setChartCurrency] = useState<"THB" | "USD">("THB");
  const [horizonWeeks, setHorizonWeeks] = useState<number>(52);
  const [grade, setGrade] = useState<CardGrade>("raw");
  const [mcYears, setMcYears] = useState<number>(1);
  const [mcScenario, setMcScenario] = useState<"bear" | "base" | "bull">("base");

  const [sets, setSets] = useState<string[]>([]);
  const [rarities, setRarities] = useState<string[]>([]);
  const [cards, setCards] = useState<JpCardItem[]>([]);
  const [totalCatalog, setTotalCatalog] = useState(0);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<JpCardDetailResponse | null>(null);
  const [loadingList, setLoadingList] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);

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
    const timer = setTimeout(async () => {
      setLoadingList(true);
      try {
        const res = await searchJpCards(submittedQuery, setCode, rarity, 24);
        if (!cancelled) {
          setCards(res.cards);
          setTotalCatalog(res.total_catalog);
          if (sets.length === 0) setSets(res.sets);
          if (rarities.length === 0) setRarities(res.rarities);
          if (res.cards.length > 0 && selectedId === null) {
            setSelectedId(res.cards[0].product_id);
          }
        }
      } catch {
        // ignore
      } finally {
        if (!cancelled) setLoadingList(false);
      }
    }, 150);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [submittedQuery, setCode, rarity, selectedId, sets.length, rarities.length]);

  useEffect(() => {
    if (selectedId === null) return;
    let cancelled = false;
    (async () => {
      setLoadingDetail(true);
      try {
        const res = await fetchJpCardDetail(selectedId);
        if (!cancelled) setDetail(res);
      } catch {
        // ignore
      } finally {
        if (!cancelled) setLoadingDetail(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  const card = detail?.card;

  const gradeSummary = useMemo(() => {
    if (!card) return null;
    return computeGradeSummary(card.price_thb, usdToThb, "jp");
  }, [card, usdToThb]);

  const scaledForecast = useMemo(() => {
    if (!card) return null;
    return scaleForecastToHorizon({
      rawPriceThb: card.price_thb,
      p10_4w_thb: card.forecast_4w_p10_thb,
      p50_4w_thb: card.forecast_4w_p50_thb,
      p90_4w_thb: card.forecast_4w_p90_thb,
      horizonWeeks,
      grade,
      market: "jp",
      usdToThb,
      baseBullishProb: card.bullish_prob,
    });
  }, [card, horizonWeeks, grade, usdToThb]);

  const chartData = useMemo(() => {
    if (!detail || !scaledForecast) return [];
    return buildJpScaledChartSeries({
      baseSeries: detail.chartSeries,
      forecast: scaledForecast,
      horizonWeeks,
      grade,
      usdToThb,
    });
  }, [detail, scaledForecast, horizonWeeks, grade, usdToThb]);

  const scenarioSim = useMemo(() => {
    if (!scaledForecast) return null;
    const sim = buildMarketScenario({
      currentThb: scaledForecast.currentThb,
      annualizedDriftPct: scaledForecast.annualizedDriftPct,
      annualizedVolPct: scaledForecast.annualizedVolPct,
      years: mcYears,
      scenario: mcScenario,
      usdToThb,
    });
    return {
      ...sim,
      fanChart: sim.fanChart.map((pt) => ({
        ...pt,
        label: formatScenarioAxisLabel(pt.label, lang),
      })),
    };
  }, [scaledForecast, mcYears, mcScenario, usdToThb, lang]);

  const drivers = useMemo(() => {
    if (!card) return [];
    return buildJpDrivers(card).map((d) => ({
      ...d,
      label: formatDriverLabel(d.label, lang),
    }));
  }, [card, lang]);

  return (
    <div className="space-y-5">
      {/* Top Control Bar */}
      <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white shadow-sm">
              <Search className="h-3.5 w-3.5" />
              {tr(
                lang,
                `Search Japanese Catalog (${totalCatalog.toLocaleString()} cards)`,
                `ค้นหาการ์ดภาษาญี่ปุ่น (${totalCatalog.toLocaleString()} ใบ)`
              )}
            </span>
            <select
              value={setCode}
              onChange={(e) => {
                setSetCode(e.target.value);
                setSelectedId(null);
              }}
              className="w-52 shrink-0 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-amber-500 focus:bg-white focus:outline-none"
            >
              <option value="">{tr(lang, "All Sets", "ทุกชุดการ์ด")}</option>
              {sets.map((s) => (
                <option key={s} value={s}>
                  {formatJpSetName(s)}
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
              {rarities.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>

          <div className="text-xs text-slate-500">
            {tr(lang, "Reference FX Rate:", "อัตราแลกเปลี่ยนอ้างอิง:")}{" "}
            <strong className="font-mono text-slate-800">
              1 USD = ฿{usdToThb}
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
              "Japanese Market Data: 68-Week Real History (TCGCSV)",
              "ข้อมูลตลาดญี่ปุ่น: ราคาย้อนหลังจริง 68 สัปดาห์ (TCGCSV)"
            )}
          </span>
        </div>
      </div>

      {/* Main 12-Column Split */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left List */}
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
                    "Search Japanese card or set...",
                    "พิมพ์ชื่อการ์ดญี่ปุ่น หรือรหัสชุด..."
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
              {["Umbreon", "Pikachu", "Charizard", "Mew", "Gengar", "SV8a"].map((tag) => (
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
                  `Showing ${cards.length} Japanese cards`,
                  `แสดงการ์ดญี่ปุ่น ${cards.length} ใบ`
                )}
              </span>
              {loadingList && <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-500" />}
            </div>

            <div className="mt-2 max-h-[540px] min-h-0 flex-1 space-y-2 overflow-y-auto pr-1 lg:max-h-none">
              {cards.map((c) => {
                const active = c.product_id === selectedId;
                return (
                  <button
                    key={c.product_id}
                    type="button"
                    onClick={() => setSelectedId(c.product_id)}
                    className={`flex w-full items-center gap-3 rounded-xl border p-2.5 text-left transition ${
                      active
                        ? "border-amber-500 bg-amber-50/70 shadow-sm"
                        : "border-slate-200 bg-white hover:bg-slate-50"
                    }`}
                  >
                    {c.image_url ? (
                      <img
                        src={c.image_url}
                        alt={c.name_en}
                        className="h-14 w-10 shrink-0 rounded object-cover shadow-sm"
                        loading="lazy"
                      />
                    ) : (
                      <div className="flex h-14 w-10 shrink-0 items-center justify-center rounded bg-slate-100 text-[10px] font-semibold text-slate-400">
                        JP
                      </div>
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-bold text-slate-900">
                        {c.name_en}
                      </div>
                      <div className="truncate text-[11px] text-slate-500">
                        {formatJpSetName(c.jp_set_code, false)} • {c.rarity}
                      </div>
                      <div className="mt-1 flex items-center justify-between text-xs">
                        <span className="font-mono font-semibold text-slate-900">
                          {fmtThb(c.price_thb)}{" "}
                          <span className="text-[11px] font-normal text-amber-700">
                            ({fmtUsd(c.price_usd)})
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
                    "No matching Japanese cards found. Try another keyword or clear your filters.",
                    "ไม่พบการ์ดญี่ปุ่นที่ตรงกับคำค้นหา ลองเปลี่ยนคำค้นหรือล้างตัวกรอง"
                  )}
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Right: Hero Card + Charts */}
        <div className="space-y-5 lg:col-span-8">
          {loadingDetail && !card && (
            <div className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-20 shadow-sm">
              <Loader2 className="h-6 w-6 animate-spin text-amber-500" />
            </div>
          )}

          {card && detail && scaledForecast && gradeSummary && (
            <>
              {/* Hero Forecast Card */}
              <div className="overflow-hidden rounded-2xl border border-amber-200 bg-gradient-to-br from-white via-white to-amber-50/60 p-6 shadow-sm">
                <div className="flex flex-col gap-5 sm:flex-row">
                  {card.image_url ? (
                    <ZoomableCardImage
                      src={card.image_url}
                      alt={card.name_en}
                      subtitle={`${formatJpSetName(card.jp_set_code)} • ${card.rarity}`}
                    />
                  ) : (
                    <div className="mx-auto flex h-56 w-40 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-sm font-bold text-slate-400 sm:mx-0">
                      JP Card
                    </div>
                  )}
                  <div className="min-w-0 flex-1 space-y-3">
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <h2
                          title={card.name_en}
                          className="min-w-0 flex-1 break-words text-lg font-bold leading-snug text-slate-900 sm:text-xl"
                        >
                          {card.name_en}
                        </h2>
                        <span
                          className={`shrink-0 whitespace-nowrap rounded-full border px-2.5 py-1 text-[11px] font-bold ${signalStyle(
                            scaledForecast.signal
                          )}`}
                        >
                          {formatSignal(scaledForecast.signal, lang)} •{" "}
                          {tr(lang, "Chance of +5% gain:", "โอกาสราคาขึ้นเกิน 5%:")}{" "}
                          {(scaledForecast.bullishProb * 100).toFixed(1)}%
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-600">
                        {formatJpSetName(card.jp_set_code)} •{" "}
                        {card.jp_set_code.toUpperCase().startsWith("M")
                          ? "Mega Evolution"
                          : card.jp_set_code.toUpperCase().startsWith("SV")
                          ? "Scarlet & Violet"
                          : card.jp_set_code.toUpperCase().startsWith("SM")
                          ? "Sun & Moon"
                          : "Sword & Shield"}{" "}
                        • {card.rarity}
                      </p>
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        {tr(lang, "Illustrator:", "นักวาด:")} {card.artist || "Unknown"} |{" "}
                        {tr(lang, "Released:", "วางจำหน่าย:")}{" "}
                        {card.release_date.replace(/-/g, "/")}
                      </p>
                    </div>

                    {/* 2 Side-by-Side KPI Cards */}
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
                          <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                            {grade === "raw" ? "TCGCSV" : tr(lang, "Estimated", "ประมาณการ")}
                          </span>
                        </div>
                        <div className="mt-0.5 text-2xl font-bold tabular-nums text-slate-900">
                          {fmtThb(scaledForecast.currentThb)}
                        </div>
                        <div className="text-sm font-semibold tabular-nums text-slate-600">
                          {fmtUsd(scaledForecast.currentUsd)}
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
                          {loadingDetail && <span>{tr(lang, "Updating...", "กำลังอัปเดต...")}</span>}
                        </div>
                        <div className="mt-0.5 flex items-baseline gap-2">
                          <span className="text-2xl font-extrabold tabular-nums text-slate-900">
                            {fmtThb(scaledForecast.predictedThb)}
                          </span>
                          <span
                            className={`inline-flex items-center text-xs font-bold tabular-nums ${
                              scaledForecast.expectedReturnPct >= 0
                                ? "text-emerald-600"
                                : "text-rose-600"
                            }`}
                          >
                            {scaledForecast.expectedReturnPct >= 0 ? (
                              <TrendingUp className="mr-0.5 h-3.5 w-3.5" />
                            ) : (
                              <TrendingDown className="mr-0.5 h-3.5 w-3.5" />
                            )}
                            {scaledForecast.expectedReturnPct >= 0 ? "+" : ""}
                            {scaledForecast.expectedReturnPct.toFixed(1)}%
                          </span>
                        </div>
                        <div className="text-sm font-bold tabular-nums text-amber-800">
                          {fmtUsd(scaledForecast.predictedUsd)}
                        </div>
                      </div>
                    </div>

                    {/* 3 Clickable Grade Boxes */}
                    <div className="grid grid-cols-3 gap-2">
                      {(
                        [
                          ["raw", tr(lang, "Raw (Ungraded)", "การ์ดดิบ (ไม่เกรด)"), gradeSummary.rawUsd, gradeSummary.rawThb],
                          ["psa9", "PSA 9", gradeSummary.psa9Usd, gradeSummary.psa9Thb],
                          ["psa10", "PSA 10", gradeSummary.psa10Usd, gradeSummary.psa10Thb],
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
                                {tr(lang, "Est.", "ประมาณการ")}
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

                    {/* Expected Range + Past 1M Return Footer Bar */}
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white/90 px-3.5 py-2.5 text-xs">
                      <div>
                        <span className="text-slate-500">
                          {tr(lang, "Expected Range (80% likely): ", "ช่วงราคาที่เป็นไปได้ (โอกาส 80%): ")}
                        </span>
                        <strong className="font-mono text-slate-900">
                          {fmtThb(scaledForecast.p10Thb)} – {fmtThb(scaledForecast.p90Thb)}
                        </strong>{" "}
                        <span className="font-mono text-amber-700">
                          ({fmtUsd(scaledForecast.p10Usd)} – {fmtUsd(scaledForecast.p90Usd)})
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {tr(lang, "Past 1-Month Change:", "เปลี่ยนแปลงย้อนหลัง 1 เดือน:")}{" "}
                        <strong
                          className={
                            card.return_4w_pct >= 0 ? "text-emerald-700" : "text-rose-700"
                          }
                        >
                          {card.return_4w_pct >= 0 ? "+" : ""}
                          {card.return_4w_pct}%
                        </strong>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* 68-Week History + Multi-Horizon Forecast Chart */}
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
                    <ComposedChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                      <XAxis dataKey="date" tick={{ fontSize: 10 }} minTickGap={28} />
                      <YAxis
                        tick={{ fontSize: 11 }}
                        tickFormatter={(v) =>
                          chartCurrency === "THB"
                            ? `฿${Math.round(v).toLocaleString()}`
                            : `$${Number(v).toFixed(0)}`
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

              {/* 1–5 Year Market Scenario Simulator */}
              {scenarioSim && (
                <div className="rounded-2xl border border-indigo-200 bg-white p-5 shadow-sm">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div>
                      <h3 className="text-sm font-semibold text-slate-900">
                        {tr(
                          lang,
                          `${mcYears}-Year Market Scenario Simulator (${scenarioSim.n_sims.toLocaleString()} simulated paths)`,
                          `จำลองสถานการณ์ตลาดระยะยาว ${mcYears} ปี (จำลอง ${scenarioSim.n_sims.toLocaleString()} รูปแบบ)`
                        )}
                      </h3>
                      <p className="text-xs text-slate-500">
                        {tr(
                          lang,
                          `Based on this card's historical behavior (avg trend ${scenarioSim.annualized_drift_pct >= 0 ? "+" : ""}${scenarioSim.annualized_drift_pct}%/yr • price swing ${scenarioSim.annualized_vol_pct}%/yr)`,
                          `จำลองจากสถิติราคาจริงของการ์ด (แนวโน้มเฉลี่ย ${scenarioSim.annualized_drift_pct >= 0 ? "+" : ""}${scenarioSim.annualized_drift_pct}%/ปี • ความผันผวน ${scenarioSim.annualized_vol_pct}%/ปี)`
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
                        {fmtThb(scenarioSim.p10Thb)}
                      </div>
                      <div className="text-xs font-semibold text-rose-700">
                        {fmtUsd(scenarioSim.p10Usd)}
                      </div>
                    </div>

                    <div className="rounded-xl border border-indigo-200 bg-indigo-50/60 p-3">
                      <div className="text-[11px] font-medium text-indigo-800">
                        {tr(lang, "Normal Market (Base)", "กรณีปกติ (ค่ากลางที่คาด)")}
                      </div>
                      <div className="mt-0.5 text-base font-bold text-slate-900">
                        {fmtThb(scenarioSim.p50Thb)}
                      </div>
                      <div className="text-xs font-semibold text-indigo-700">
                        {fmtUsd(scenarioSim.p50Usd)} ({scenarioSim.medianReturnPct >= 0 ? "+" : ""}
                        {scenarioSim.medianReturnPct}%)
                      </div>
                    </div>

                    <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3">
                      <div className="text-[11px] font-medium text-emerald-800">
                        {tr(lang, "Strong Market (High)", "กรณีตลาดคึกคัก (แนวต้าน)")}
                      </div>
                      <div className="mt-0.5 text-base font-bold text-slate-900">
                        {fmtThb(scenarioSim.p90Thb)}
                      </div>
                      <div className="text-xs font-semibold text-emerald-700">
                        {fmtUsd(scenarioSim.p90Usd)}
                      </div>
                    </div>

                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                      <div className="text-[11px] font-medium text-slate-600">
                        {tr(lang, "Chance Above Today", "โอกาสราคาสูงกว่าวันนี้")}
                      </div>
                      <div className="mt-0.5 text-xl font-extrabold text-slate-900">
                        {scenarioSim.probProfitPct}%
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {tr(lang, `At ${mcYears}Y`, `ครบ ${mcYears} ปี`)}
                      </div>
                    </div>
                  </div>

                  <div className="mt-4 h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={scenarioSim.fanChart}>
                        <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                        <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                        <YAxis
                          tick={{ fontSize: 11 }}
                          tickFormatter={(v) =>
                            chartCurrency === "THB"
                              ? `฿${Math.round(v).toLocaleString()}`
                              : `$${Number(v).toFixed(0)}`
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

              {/* Key Factors Moving This Card's Price */}
              {drivers.length > 0 && (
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
                        data={drivers}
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
                          {drivers.map((d, i) => (
                            <Cell key={i} fill={d.deltaPct >= 0 ? "#10b981" : "#f43f5e"} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              {/* Grading Profitability (PSA vs CGC) for Japanese Cards */}
              <GradingRoiCard
                market="jp"
                rawPriceThb={card.price_thb}
                expectedReturn4wPct={card.expected_return_4w_pct}
                usdToThb={usdToThb}
                lang={lang}
              />
            </>
          )}
        </div>
      </div>
    </div>
  );
}
