"use client";

import React, { useEffect, useMemo, useState } from "react";
import Papa from "papaparse";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Briefcase,
  CalendarClock,
  Download,
  Loader2,
  Minus,
  Plus,
  Search,
  Sparkles,
  Trash2,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import {
  fmtThb,
  fmtUsd,
  searchCatalogCards,
  searchJpCards,
  searchThaiCards,
} from "@/lib/apiClient";
import {
  formatHorizon,
  formatHorizonPresetLabel,
  formatSignal,
  tr,
  type UiLang,
} from "@/lib/i18n";
import { ONE_DAY_WEEKS, scaleForecastToHorizon } from "@/lib/marketAnalytics";
import { formatEnSetName, formatJpSetName, formatThaiSetName } from "@/lib/setNames";
import type { CardGrade } from "@/lib/types";

type MarketKey = "th" | "jp" | "en";

interface SearchCandidate {
  uid: string;
  market: MarketKey;
  name: string;
  nameTh?: string;
  setLabel: string;
  rarity: string;
  imageUrl: string;
  rawPriceThb: number;
  p10_4w_thb: number;
  p50_4w_thb: number;
  p90_4w_thb: number;
  bullishProb?: number;
}

interface PortfolioItem extends SearchCandidate {
  entryId: string;
  grade: CardGrade;
  quantity: number;
}

const PORTFOLIO_STORAGE_KEY = "pokemon-tcg-custom-portfolio-v1";
const HORIZON_WEEKS_LIST = [ONE_DAY_WEEKS, 1, 4, 13, 26, 52, 104, 156, 208, 260] as const;

const MARKET_BADGE: Record<MarketKey, { en: string; th: string; cls: string }> = {
  th: { en: "🇹🇭 TH", th: "🇹🇭 ไทย", cls: "bg-amber-50 text-amber-800 ring-1 ring-amber-200" },
  jp: { en: "🇯🇵 JP", th: "🇯🇵 ญี่ปุ่น", cls: "bg-rose-50 text-rose-800 ring-1 ring-rose-200" },
  en: { en: "🇺🇸 EN", th: "🇺🇸 อังกฤษ", cls: "bg-indigo-50 text-indigo-800 ring-1 ring-indigo-200" },
};

export default function BatchCsvTab({
  isDark = false,
  lang = "en",
  usdToThb = 34.5,
}: {
  isDark?: boolean;
  lang?: UiLang;
  usdToThb?: number;
}) {
  const [horizonWeeks, setHorizonWeeks] = useState<number>(52);
  const [searchMarket, setSearchMarket] = useState<MarketKey>("th");
  const [query, setQuery] = useState<string>("");
  const [submittedQuery, setSubmittedQuery] = useState<string>("");
  const [addGrade, setAddGrade] = useState<CardGrade>("raw");
  const [candidates, setCandidates] = useState<SearchCandidate[]>([]);
  const [searching, setSearching] = useState<boolean>(false);
  const [loadingSample, setLoadingSample] = useState<boolean>(false);
  const [items, setItems] = useState<PortfolioItem[]>([]);

  const horizonText = formatHorizon(horizonWeeks, lang);

  // Load saved custom portfolio from localStorage
  useEffect(() => {
    try {
      const raw = localStorage.getItem(PORTFOLIO_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) setItems(parsed);
      }
    } catch {
      // ignore storage errors
    }
  }, []);

  // Persist custom portfolio to localStorage
  useEffect(() => {
    try {
      localStorage.setItem(PORTFOLIO_STORAGE_KEY, JSON.stringify(items));
    } catch {
      // ignore storage errors
    }
  }, [items]);

  // Search catalog cards when market or submittedQuery changes
  useEffect(() => {
    let cancelled = false;
    (async () => {
      setSearching(true);
      try {
        if (searchMarket === "th") {
          const res = await searchThaiCards(submittedQuery, "", "", 12);
          if (!cancelled) {
            setCandidates(
              res.cards.map((c) => ({
                uid: `th:${c.card_uid}`,
                market: "th",
                name: c.name_en || c.name_th,
                nameTh: c.name_th,
                setLabel: formatThaiSetName(c.set_code, lang, c.set_name_th),
                rarity: c.rarity,
                imageUrl: c.image_url,
                rawPriceThb: c.price_thb,
                p10_4w_thb: c.forecast_4w_p10_thb,
                p50_4w_thb: c.forecast_4w_p50_thb,
                p90_4w_thb: c.forecast_4w_p90_thb,
              }))
            );
          }
        } else if (searchMarket === "jp") {
          const res = await searchJpCards(submittedQuery, "", "", 12);
          if (!cancelled) {
            setCandidates(
              res.cards.map((c) => ({
                uid: `jp:${c.product_id}`,
                market: "jp",
                name: c.name_en,
                setLabel: formatJpSetName(c.jp_set_code),
                rarity: c.rarity,
                imageUrl: c.image_url,
                rawPriceThb: c.price_thb,
                p10_4w_thb: c.forecast_4w_p10_thb,
                p50_4w_thb: c.forecast_4w_p50_thb,
                p90_4w_thb: c.forecast_4w_p90_thb,
                bullishProb: c.bullish_prob,
              }))
            );
          }
        } else {
          const res = await searchCatalogCards(submittedQuery, 12);
          if (!cancelled) {
            const fx = res.usd_to_thb || usdToThb;
            const codes = res.set_codes || {};
            setCandidates(
              res.cards.map((c) => {
                const p0 = c.latest_price_thb || c.latest_price_usd * fx;
                // Gentle 4W drift proxy from recent return for instant client-side portfolio projection
                const ret4w = Math.max(-0.08, Math.min(0.08, (c.return_4w_pct || 0) * 0.0025));
                return {
                  uid: `en:${c.card_variant_id}`,
                  market: "en",
                  name: c.name,
                  setLabel: formatEnSetName(c.collection, codes[c.collection]),
                  rarity: c.rarity,
                  imageUrl: c.images_url,
                  rawPriceThb: p0,
                  p10_4w_thb: p0 * Math.exp(ret4w - 0.1),
                  p50_4w_thb: p0 * Math.exp(ret4w),
                  p90_4w_thb: p0 * Math.exp(ret4w + 0.1),
                };
              })
            );
          }
        }
      } catch {
        if (!cancelled) setCandidates([]);
      } finally {
        if (!cancelled) setSearching(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [searchMarket, submittedQuery, lang, usdToThb]);

  const handleAddCard = (cand: SearchCandidate) => {
    setItems((prev) => {
      const existing = prev.find((it) => it.uid === cand.uid && it.grade === addGrade);
      if (existing) {
        return prev.map((it) =>
          it.entryId === existing.entryId ? { ...it, quantity: it.quantity + 1 } : it
        );
      }
      return [
        {
          ...cand,
          entryId: `${cand.uid}:${addGrade}:${Date.now()}`,
          grade: addGrade,
          quantity: 1,
        },
        ...prev,
      ];
    });
  };

  const handleLoadSamplePortfolio = async () => {
    setLoadingSample(true);
    try {
      const [thRes, jpRes, enRes] = await Promise.all([
        searchThaiCards("Umbreon", "", "", 2),
        searchJpCards("Pikachu", "", "", 2),
        searchCatalogCards("Charizard", 2),
      ]);
      const sample: PortfolioItem[] = [];
      for (const c of thRes.cards.slice(0, 2)) {
        sample.push({
          entryId: `th:${c.card_uid}:raw`,
          uid: `th:${c.card_uid}`,
          market: "th",
          name: c.name_en || c.name_th,
          nameTh: c.name_th,
          setLabel: formatThaiSetName(c.set_code, lang, c.set_name_th),
          rarity: c.rarity,
          imageUrl: c.image_url,
          rawPriceThb: c.price_thb,
          p10_4w_thb: c.forecast_4w_p10_thb,
          p50_4w_thb: c.forecast_4w_p50_thb,
          p90_4w_thb: c.forecast_4w_p90_thb,
          grade: "raw",
          quantity: 1,
        });
      }
      for (const c of jpRes.cards.slice(0, 2)) {
        sample.push({
          entryId: `jp:${c.product_id}:psa10`,
          uid: `jp:${c.product_id}`,
          market: "jp",
          name: c.name_en,
          setLabel: formatJpSetName(c.jp_set_code),
          rarity: c.rarity,
          imageUrl: c.image_url,
          rawPriceThb: c.price_thb,
          p10_4w_thb: c.forecast_4w_p10_thb,
          p50_4w_thb: c.forecast_4w_p50_thb,
          p90_4w_thb: c.forecast_4w_p90_thb,
          bullishProb: c.bullish_prob,
          grade: "psa10",
          quantity: 1,
        });
      }
      const fx = enRes.usd_to_thb || usdToThb;
      const codes = enRes.set_codes || {};
      for (const c of enRes.cards.slice(0, 2)) {
        const p0 = c.latest_price_thb || c.latest_price_usd * fx;
        const ret4w = Math.max(-0.08, Math.min(0.08, (c.return_4w_pct || 0) * 0.0025));
        sample.push({
          entryId: `en:${c.card_variant_id}:psa9`,
          uid: `en:${c.card_variant_id}`,
          market: "en",
          name: c.name,
          setLabel: formatEnSetName(c.collection, codes[c.collection]),
          rarity: c.rarity,
          imageUrl: c.images_url,
          rawPriceThb: p0,
          p10_4w_thb: p0 * Math.exp(ret4w - 0.1),
          p50_4w_thb: p0 * Math.exp(ret4w),
          p90_4w_thb: p0 * Math.exp(ret4w + 0.1),
          grade: "psa9",
          quantity: 1,
        });
      }
      setItems(sample);
    } catch {
      // ignore transient errors
    } finally {
      setLoadingSample(false);
    }
  };

  const updateQty = (entryId: string, delta: number) => {
    setItems((prev) =>
      prev
        .map((it) =>
          it.entryId === entryId ? { ...it, quantity: Math.max(0, it.quantity + delta) } : it
        )
        .filter((it) => it.quantity > 0)
    );
  };

  const updateGrade = (entryId: string, nextGrade: CardGrade) => {
    setItems((prev) =>
      prev.map((it) => (it.entryId === entryId ? { ...it, grade: nextGrade } : it))
    );
  };

  const removeItem = (entryId: string) => {
    setItems((prev) => prev.filter((it) => it.entryId !== entryId));
  };

  // Compute live forecasts for every card in the portfolio
  const evaluated = useMemo(() => {
    return items.map((it) => {
      const fc = scaleForecastToHorizon({
        rawPriceThb: it.rawPriceThb,
        p10_4w_thb: it.p10_4w_thb,
        p50_4w_thb: it.p50_4w_thb,
        p90_4w_thb: it.p90_4w_thb,
        horizonWeeks,
        grade: it.grade,
        market: it.market === "th" ? "th" : "jp",
        usdToThb,
        baseBullishProb: it.bullishProb,
      });
      return {
        ...it,
        unitCurrentThb: fc.currentThb,
        unitPredictedThb: fc.predictedThb,
        totalCurrentThb: fc.currentThb * it.quantity,
        totalPredictedThb: fc.predictedThb * it.quantity,
        totalP10Thb: fc.p10Thb * it.quantity,
        totalP90Thb: fc.p90Thb * it.quantity,
        expectedReturnPct: fc.expectedReturnPct,
        signal: fc.signal,
      };
    });
  }, [items, horizonWeeks, usdToThb]);

  const totals = useMemo(() => {
    const curThb = evaluated.reduce((acc, r) => acc + r.totalCurrentThb, 0);
    const predThb = evaluated.reduce((acc, r) => acc + r.totalPredictedThb, 0);
    const pnlThb = predThb - curThb;
    const pnlPct = curThb > 0 ? (pnlThb / curThb) * 100 : 0;
    const totalQty = evaluated.reduce((acc, r) => acc + r.quantity, 0);
    return {
      curThb,
      curUsd: curThb / usdToThb,
      predThb,
      predUsd: predThb / usdToThb,
      pnlThb,
      pnlUsd: pnlThb / usdToThb,
      pnlPct,
      totalQty,
    };
  }, [evaluated, usdToThb]);

  const chartData = useMemo(() => {
    return evaluated.slice(0, 20).map((r) => {
      const displayName =
        lang === "th" && r.market === "th" && r.nameTh ? r.nameTh : r.name;
      return {
        name: displayName.length > 14 ? `${displayName.slice(0, 14)}…` : displayName,
        retPct: r.expectedReturnPct,
      };
    });
  }, [evaluated, lang]);

  const handleExportCsv = () => {
    if (evaluated.length === 0) return;
    const rows = evaluated.map((r) => ({
      market: r.market.toUpperCase(),
      card_name: lang === "th" && r.nameTh ? r.nameTh : r.name,
      set: r.setLabel,
      rarity: r.rarity,
      grade: r.grade.toUpperCase(),
      quantity: r.quantity,
      horizon: horizonText,
      current_total_thb: Math.round(r.totalCurrentThb),
      predicted_total_thb: Math.round(r.totalPredictedThb),
      p10_total_thb: Math.round(r.totalP10Thb),
      p90_total_thb: Math.round(r.totalP90Thb),
      expected_return_pct: r.expectedReturnPct,
      signal: r.signal,
    }));
    const csv = Papa.unparse(rows);
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `my_pokemon_portfolio_${horizonWeeks}w.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const signalBadge = (sig: "Bullish" | "Neutral" | "Bearish") => {
    if (sig === "Bullish") return "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200";
    if (sig === "Bearish") return "bg-rose-50 text-rose-700 ring-1 ring-rose-200";
    return "bg-slate-100 text-slate-700 ring-1 ring-slate-200";
  };

  return (
    <div className="space-y-6">
      {/* Header + Horizon Controls */}
      <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 className="flex items-center gap-2 text-lg font-semibold text-slate-900">
              <Briefcase className="h-5 w-5 text-amber-500" />
              {tr(
                lang,
                "Custom Card Portfolio Builder & Forecaster",
                "จัดพอร์ตการ์ดของคุณเอง เพื่อประเมินมูลค่าล่วงหน้า (สูงสุด 5 ปี)"
              )}
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              {tr(
                lang,
                "Search and pick cards from Thai, Japanese, and English markets • Choose Raw / PSA 9 / PSA 10 & quantity • Instant combined forecast in THB & USD",
                "ค้นหาและเลือกการ์ดจากตลาดไทย ญี่ปุ่น และอังกฤษมาจัดพอร์ตเอง • เลือกเกรด Raw / PSA 9 / PSA 10 และจำนวน • คำนวณมูลค่ารวมและกำไร/ขาดทุนล่วงหน้าทันที"
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={loadingSample}
              onClick={handleLoadSamplePortfolio}
              className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 px-3.5 py-2 text-xs font-semibold text-slate-950 shadow-sm transition hover:bg-amber-400 disabled:opacity-50"
            >
              {loadingSample ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {tr(lang, "Load Sample Portfolio", "ลองพอร์ตตัวอย่าง (ไทย+ญี่ปุ่น+อังกฤษ)")}
            </button>
            {items.length > 0 && (
              <>
                <button
                  type="button"
                  onClick={handleExportCsv}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
                >
                  <Download className="h-3.5 w-3.5" />
                  {tr(lang, "Export CSV", "ส่งออก CSV")}
                </button>
                <button
                  type="button"
                  onClick={() => setItems([])}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700 transition hover:bg-rose-100"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  {tr(lang, "Clear", "ล้างพอร์ต")}
                </button>
              </>
            )}
          </div>
        </div>

        {/* Horizon Picker */}
        <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
            <CalendarClock className="h-4 w-4 text-amber-600" />
            {tr(lang, "Forecast Horizon:", "ระยะเวลาทำนายพอร์ต:")}
          </span>
          <div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1 text-xs font-semibold">
            {HORIZON_WEEKS_LIST.map((wks) => (
              <button
                key={wks}
                type="button"
                onClick={() => setHorizonWeeks(wks)}
                className={`rounded-lg px-2.5 py-1 transition ${
                  Math.abs(horizonWeeks - wks) < 0.01
                    ? "bg-amber-500 text-slate-950 shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {formatHorizonPresetLabel(wks, lang)}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Add Card Search Picker */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-slate-700">
              {tr(lang, "1. Pick Market:", "1. เลือกตลาด:")}
            </span>
            <div className="flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
              {(
                [
                  ["th", tr(lang, "🇹🇭 Thai", "🇹🇭 การ์ดไทย")],
                  ["jp", tr(lang, "🇯🇵 Japanese", "🇯🇵 การ์ดญี่ปุ่น")],
                  ["en", tr(lang, "🇺🇸 English", "🇺🇸 การ์ดอังกฤษ")],
                ] as const
              ).map(([mk, label]) => (
                <button
                  key={mk}
                  type="button"
                  onClick={() => {
                    setSearchMarket(mk);
                    setQuery("");
                    setSubmittedQuery("");
                  }}
                  className={`rounded-lg px-3 py-1 transition ${
                    searchMarket === mk
                      ? "bg-slate-900 text-white shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <span className="ml-1 text-xs font-semibold text-slate-700">
              {tr(lang, "Grade:", "เกรด:")}
            </span>
            <div className="flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
              {(
                [
                  ["raw", tr(lang, "Raw", "การ์ดดิบ")],
                  ["psa9", "PSA 9"],
                  ["psa10", "PSA 10"],
                ] as const
              ).map(([gKey, gLabel]) => (
                <button
                  key={gKey}
                  type="button"
                  onClick={() => setAddGrade(gKey)}
                  className={`rounded-lg px-2.5 py-1 transition ${
                    addGrade === gKey
                      ? "bg-indigo-600 text-white shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {gLabel}
                </button>
              ))}
            </div>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              setSubmittedQuery(query);
            }}
            className="flex items-center gap-1.5 lg:w-96"
          >
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={tr(
                  lang,
                  "Search card name or set to add...",
                  "พิมพ์ชื่อการ์ดหรือรหัสชุดเพื่อเพิ่มเข้าพอร์ต..."
                )}
                className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-xs focus:border-amber-500 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              className="inline-flex shrink-0 items-center gap-1 rounded-xl bg-amber-500 px-3.5 py-2 text-xs font-semibold text-slate-950 shadow-sm transition hover:bg-amber-400"
            >
              <Search className="h-3.5 w-3.5" />
              {tr(lang, "Search", "ค้นหา")}
            </button>
          </form>
        </div>

        {/* Search Results Grid */}
        <div className="mt-4">
          {searching ? (
            <div className="flex items-center justify-center py-8 text-xs text-slate-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin text-amber-500" />
              {tr(lang, "Searching cards...", "กำลังค้นหาการ์ด...")}
            </div>
          ) : candidates.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-500">
              {tr(lang, "No cards found. Try another keyword.", "ไม่พบการ์ดที่ตรงกับคำค้นหา")}
            </p>
          ) : (
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {candidates.map((cand) => {
                const title =
                  lang === "th" && cand.market === "th" && cand.nameTh
                    ? cand.nameTh
                    : cand.name;
                return (
                  <div
                    key={cand.uid}
                    className="flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/50 p-2.5 transition hover:border-amber-400 hover:bg-white"
                  >
                    {cand.imageUrl ? (
                      <img
                        src={cand.imageUrl}
                        alt={title}
                        className="h-14 w-10 shrink-0 rounded object-cover shadow-sm"
                        loading="lazy"
                      />
                    ) : (
                      <div className="flex h-14 w-10 shrink-0 items-center justify-center rounded bg-slate-200 text-[10px] font-semibold text-slate-500">
                        {cand.market.toUpperCase()}
                      </div>
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-bold text-slate-900">{title}</div>
                      <div className="truncate text-[11px] text-slate-500">
                        {cand.setLabel} • {cand.rarity}
                      </div>
                      <div className="mt-0.5 font-mono text-xs font-semibold text-slate-800">
                        {fmtThb(cand.rawPriceThb)}{" "}
                        <span className="text-[10px] font-normal text-slate-400">
                          ({fmtUsd(cand.rawPriceThb / usdToThb)})
                        </span>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleAddCard(cand)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1.5 text-[11px] font-semibold text-white transition hover:bg-amber-500 hover:text-slate-950"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      {tr(lang, "Add", "เพิ่ม")}
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Portfolio KPIs + Chart + Table */}
      {evaluated.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white py-14 text-center shadow-sm">
          <Briefcase className="mx-auto h-9 w-9 text-slate-300" />
          <p className="mt-3 text-sm font-semibold text-slate-700">
            {tr(
              lang,
              "Your custom portfolio is empty",
              "ยังไม่มีการ์ดในพอร์ตของคุณ"
            )}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {tr(
              lang,
              "Search and click '+ Add' on any card above, or click 'Load Sample Portfolio' to try it out.",
              "ค้นหาและกดปุ่ม '+ เพิ่ม' ที่การ์ดด้านบน หรือกด 'ลองพอร์ตตัวอย่าง' เพื่อดูผลทำนายทันที"
            )}
          </p>
        </div>
      ) : (
        <>
          {/* 3 Dual-Currency KPIs (THB big on top, USD below) */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="text-xs font-medium text-slate-500">
                {tr(
                  lang,
                  `Current Portfolio Value (${totals.totalQty} cards)`,
                  `มูลค่าพอร์ตปัจจุบัน (${totals.totalQty} ใบ)`
                )}
              </div>
              <div className="mt-1 text-2xl font-bold tabular-nums text-slate-900">
                {fmtThb(totals.curThb)}
              </div>
              <div className="mt-0.5 text-sm font-semibold tabular-nums text-slate-600">
                {fmtUsd(totals.curUsd)}
              </div>
            </div>

            <div className="rounded-2xl border border-amber-200 bg-amber-50/40 p-5 shadow-sm">
              <div className="text-xs font-medium text-amber-800">
                {tr(
                  lang,
                  `Expected Value in ${horizonText}`,
                  `คาดการณ์มูลค่าพอร์ตในอีก ${horizonText}`
                )}
              </div>
              <div className="mt-1 text-2xl font-bold tabular-nums text-slate-900">
                {fmtThb(totals.predThb)}
              </div>
              <div className="mt-0.5 text-sm font-semibold tabular-nums text-amber-800">
                {fmtUsd(totals.predUsd)}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="text-xs font-medium text-slate-500">
                {tr(
                  lang,
                  `Expected Gain / Loss (${horizonText})`,
                  `กำไร / ขาดทุนที่คาดการณ์ (${horizonText})`
                )}
              </div>
              <div
                className={`mt-1 flex items-center gap-1.5 text-2xl font-bold tabular-nums ${
                  totals.pnlThb >= 0 ? "text-emerald-600" : "text-rose-600"
                }`}
              >
                {totals.pnlThb >= 0 ? (
                  <TrendingUp className="h-5 w-5" />
                ) : (
                  <TrendingDown className="h-5 w-5" />
                )}
                {totals.pnlThb >= 0 ? "+" : ""}
                {fmtThb(totals.pnlThb)} ({totals.pnlPct >= 0 ? "+" : ""}
                {totals.pnlPct.toFixed(1)}%)
              </div>
              <div className="mt-0.5 text-sm font-medium tabular-nums text-slate-600">
                {totals.pnlUsd >= 0 ? "+" : ""}
                {fmtUsd(totals.pnlUsd)}
              </div>
            </div>
          </div>

          {/* Expected Return Bar Chart */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="text-sm font-semibold text-slate-900">
              {tr(
                lang,
                `Expected Price Change per Card in ${horizonText} (%)`,
                `แนวโน้มการเปลี่ยนแปลงราคารายใบในอีก ${horizonText} (%)`
              )}
            </h3>
            <div className="mt-4 h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke={isDark ? "#1e293b" : "#e2e8f0"} />
                  <XAxis
                    dataKey="name"
                    tick={{ fontSize: 10 }}
                    interval={0}
                    angle={-20}
                    textAnchor="end"
                    height={55}
                  />
                  <YAxis unit="%" tick={{ fontSize: 11 }} />
                  <ReferenceLine y={0} stroke="#64748b" />
                  <Tooltip
                    formatter={(v: number) => [
                      `${v >= 0 ? "+" : ""}${v}%`,
                      tr(lang, `Expected Change (${horizonText})`, `เปลี่ยนแปลงที่คาด (${horizonText})`),
                    ]}
                  />
                  <Bar dataKey="retPct" radius={[4, 4, 0, 0]}>
                    {chartData.map((d, i) => (
                      <Cell key={i} fill={d.retPct >= 0 ? "#10b981" : "#f43f5e"} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Portfolio Table */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="mb-4 text-sm font-semibold text-slate-900">
              {tr(
                lang,
                `Your Portfolio Cards (${evaluated.length} entries • ${totals.totalQty} total cards)`,
                `รายการการ์ดในพอร์ต (${evaluated.length} รายการ • รวม ${totals.totalQty} ใบ)`
              )}
            </h3>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2.5 pr-3 font-medium">{tr(lang, "Card", "การ์ด")}</th>
                    <th className="py-2.5 pr-3 font-medium">{tr(lang, "Market", "ตลาด")}</th>
                    <th className="py-2.5 pr-3 font-medium">{tr(lang, "Grade", "เกรด")}</th>
                    <th className="py-2.5 pr-3 text-center font-medium">{tr(lang, "Qty", "จำนวน")}</th>
                    <th className="py-2.5 pr-3 text-right font-medium">
                      {tr(lang, "Current Total", "มูลค่าปัจจุบัน")}
                    </th>
                    <th className="py-2.5 pr-3 text-right font-medium">
                      {tr(lang, `${horizonText} Est.`, `คาดการณ์ ${horizonText}`)}
                    </th>
                    <th className="py-2.5 pr-3 text-right font-medium">
                      {tr(lang, "Change", "เปลี่ยนแปลง")}
                    </th>
                    <th className="py-2.5 pr-2 text-right font-medium">
                      {tr(lang, "Outlook", "แนวโน้ม")}
                    </th>
                    <th className="py-2.5 text-right font-medium" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {evaluated.map((row) => {
                    const displayName =
                      lang === "th" && row.market === "th" && row.nameTh ? row.nameTh : row.name;
                    const mk = MARKET_BADGE[row.market];
                    return (
                      <tr key={row.entryId} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-3">
                          <div className="flex items-center gap-2.5">
                            {row.imageUrl ? (
                              <img
                                src={row.imageUrl}
                                alt={displayName}
                                className="h-11 w-8 shrink-0 rounded object-cover shadow-sm"
                                loading="lazy"
                              />
                            ) : (
                              <div className="h-11 w-8 shrink-0 rounded bg-slate-200" />
                            )}
                            <div className="min-w-0">
                              <div className="font-semibold text-slate-900">{displayName}</div>
                              <div className="text-[11px] text-slate-400">
                                {row.setLabel} • {row.rarity}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="py-2.5 pr-3">
                          <span
                            className={`inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-[10px] font-semibold ${mk.cls}`}
                          >
                            {lang === "th" ? mk.th : mk.en}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3">
                          <select
                            value={row.grade}
                            onChange={(e) => updateGrade(row.entryId, e.target.value as CardGrade)}
                            className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-800"
                          >
                            <option value="raw">{tr(lang, "Raw", "การ์ดดิบ")}</option>
                            <option value="psa9">PSA 9</option>
                            <option value="psa10">PSA 10</option>
                          </select>
                        </td>
                        <td className="py-2.5 pr-3">
                          <div className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-1 py-0.5">
                            <button
                              type="button"
                              onClick={() => updateQty(row.entryId, -1)}
                              className="rounded p-0.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                            >
                              <Minus className="h-3 w-3" />
                            </button>
                            <span className="min-w-[20px] text-center font-mono font-semibold text-slate-800">
                              {row.quantity}
                            </span>
                            <button
                              type="button"
                              onClick={() => updateQty(row.entryId, 1)}
                              className="rounded p-0.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                            >
                              <Plus className="h-3 w-3" />
                            </button>
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 text-right">
                          <div className="font-mono font-semibold text-slate-900">
                            {fmtThb(row.totalCurrentThb)}
                          </div>
                          <div className="font-mono text-[10px] text-slate-400">
                            {fmtUsd(row.totalCurrentThb / usdToThb)}
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 text-right">
                          <div className="font-mono font-bold text-slate-900">
                            {fmtThb(row.totalPredictedThb)}
                          </div>
                          <div className="font-mono text-[10px] text-amber-700">
                            {fmtThb(row.totalP10Thb)} – {fmtThb(row.totalP90Thb)}
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono font-semibold">
                          <span
                            className={
                              row.expectedReturnPct >= 0 ? "text-emerald-600" : "text-rose-600"
                            }
                          >
                            {row.expectedReturnPct >= 0 ? "+" : ""}
                            {row.expectedReturnPct.toFixed(1)}%
                          </span>
                        </td>
                        <td className="py-2.5 pr-2 text-right">
                          <span
                            className={`inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold ${signalBadge(
                              row.signal
                            )}`}
                          >
                            {formatSignal(row.signal, lang)}
                          </span>
                        </td>
                        <td className="py-2.5 text-right">
                          <button
                            type="button"
                            onClick={() => removeItem(row.entryId)}
                            aria-label="Remove card"
                            className="rounded-lg p-1 text-slate-400 transition hover:bg-rose-50 hover:text-rose-600"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
