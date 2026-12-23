"use client";

import React, { useEffect, useState } from "react";
import {
  Award,
  CheckCircle2,
  Loader2,
  Scale,
  Search,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { fetchThaiCardDetail, fmtThb, searchThaiCards } from "@/lib/apiClient";
import type { ThaiCardDetailResponse, ThaiCardItem } from "@/lib/types";

const SIGNAL_EN: Record<string, string> = {
  แนวโน้มขึ้น: "Trending Up",
  แนวโน้มลง: "Trending Down",
  ทรงตัว: "Steady",
};

const LIQUIDITY_EN: Record<string, string> = {
  "หายาก (ซื้อขายน้อย)": "Rare / Low Liquidity",
  ปานกลาง: "Moderate Liquidity",
  "ซื้อง่าย คล่องตัว": "Easy to Trade",
};

const PLATFORM_EN: Record<string, string> = {
  facebook_local: "Facebook / Local Meetup",
  shopee_lazada: "Shopee / Lazada",
  ebay_intl: "eBay International",
};

export default function ThaiMarketTab() {
  const [query, setQuery] = useState("");
  const [setCode, setSetCode] = useState("");
  const [rarity, setRarity] = useState("");
  const [sets, setSets] = useState<string[]>([]);
  const [rarities, setRarities] = useState<string[]>([]);
  const [cards, setCards] = useState<ThaiCardItem[]>([]);
  const [totalCatalog, setTotalCatalog] = useState(0);
  const [selectedUid, setSelectedUid] = useState<string | null>(null);
  const [detail, setDetail] = useState<ThaiCardDetailResponse | null>(null);
  const [gem10Prob, setGem10Prob] = useState<number>(50);
  const [loadingList, setLoadingList] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(async () => {
      setLoadingList(true);
      try {
        const res = await searchThaiCards(query, setCode, rarity, 24);
        if (!cancelled) {
          setCards(res.cards);
          setTotalCatalog(res.total_catalog);
          if (sets.length === 0) setSets(res.sets);
          if (rarities.length === 0) setRarities(res.rarities);
          if (res.cards.length > 0 && !selectedUid) {
            setSelectedUid(res.cards[0].card_uid);
          }
        }
      } catch {
        // ignore transient errors
      } finally {
        if (!cancelled) setLoadingList(false);
      }
    }, 200);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query, setCode, rarity]);

  useEffect(() => {
    if (!selectedUid) return;
    let cancelled = false;
    (async () => {
      setLoadingDetail(true);
      try {
        const res = await fetchThaiCardDetail(selectedUid, gem10Prob);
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
  }, [selectedUid, gem10Prob]);

  const selectedCard = detail?.card;

  return (
    <div className="space-y-6">
      {/* Intro Banner */}
      <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Thai Pokémon Card Prices (THB) &amp; Grading Profitability
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Browse {totalCatalog.toLocaleString()} Thai-language cards (SV8a, MA1–MA7, Sun &amp; Moon, etc.) •
              Compare against Japanese prices • Estimate net PSA vs. CGC grading profit after Thai fees &amp; shipping
            </p>
          </div>
          <span className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-amber-800 ring-1 ring-amber-200">
            Currency: Thai Baht (฿)
          </span>
        </div>
      </div>

      {/* Search & Filters */}
      <div className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:grid-cols-4">
        <div className="relative sm:col-span-2">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by English/Thai card name or set code (e.g. Umbreon, Pikachu, SV8a, MA1)..."
            className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm text-slate-900 focus:border-amber-500 focus:bg-white focus:outline-none"
          />
        </div>
        <select
          value={setCode}
          onChange={(e) => setSetCode(e.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-800 focus:border-amber-500 focus:bg-white focus:outline-none"
        >
          <option value="">All Thai Sets</option>
          {sets.map((s) => (
            <option key={s} value={s}>
              Set {s}
            </option>
          ))}
        </select>
        <select
          value={rarity}
          onChange={(e) => setRarity(e.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-800 focus:border-amber-500 focus:bg-white focus:outline-none"
        >
          <option value="">All Rarities</option>
          {rarities.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Card List */}
        <div className="lg:col-span-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-3 shadow-sm">
            <div className="mb-2 flex items-center justify-between px-1">
              <span className="text-xs font-semibold text-slate-600">
                Thai Cards ({cards.length} shown)
              </span>
              {loadingList && <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-500" />}
            </div>
            <div className="max-h-[640px] space-y-2 overflow-y-auto pr-1">
              {cards.map((c) => {
                const active = c.card_uid === selectedUid;
                return (
                  <button
                    key={c.card_uid}
                    type="button"
                    onClick={() => setSelectedUid(c.card_uid)}
                    className={`flex w-full items-center gap-3 rounded-xl border p-2.5 text-left transition ${
                      active
                        ? "border-amber-500 bg-amber-50/70 ring-1 ring-amber-400"
                        : "border-slate-100 bg-white hover:border-slate-300 hover:bg-slate-50"
                    }`}
                  >
                    {c.image_url ? (
                      <img
                        src={c.image_url}
                        alt={c.name_en || c.name_th}
                        className="h-14 w-10 shrink-0 rounded-md object-cover shadow-sm"
                        loading="lazy"
                      />
                    ) : (
                      <div className="flex h-14 w-10 shrink-0 items-center justify-center rounded-md bg-slate-100 text-[10px] text-slate-400">
                        TH
                      </div>
                    )}
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-bold text-slate-900">
                        {c.name_en || c.name_th}
                      </p>
                      <p className="truncate text-[11px] text-slate-500">
                        {c.set_code} #{c.card_number} • {c.rarity}
                        {c.name_en && c.name_th !== c.name_en ? ` • ${c.name_th}` : ""}
                      </p>
                      <div className="mt-1 flex items-center gap-2 text-[11px]">
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-600">
                          {LIQUIDITY_EN[c.liquidity_label] || c.liquidity_label}
                        </span>
                        {c.jp_price_thb && (
                          <span className="text-slate-500">
                            JP {fmtThb(c.jp_price_thb)}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="text-right">
                      <p className="text-sm font-extrabold text-slate-900">
                        {fmtThb(c.price_thb)}
                      </p>
                      <p
                        className={`text-[11px] font-semibold ${
                          c.expected_return_4w_pct >= 2
                            ? "text-emerald-600"
                            : c.expected_return_4w_pct <= -2
                            ? "text-rose-600"
                            : "text-slate-500"
                        }`}
                      >
                        1M: {c.expected_return_4w_pct >= 0 ? "+" : ""}
                        {c.expected_return_4w_pct}%
                      </p>
                    </div>
                  </button>
                );
              })}
              {!loadingList && cards.length === 0 && (
                <p className="py-10 text-center text-xs text-slate-500">
                  No matching Thai cards found. Try another keyword or clear your filters.
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Right: Detail + Forecast + Grading ROI */}
        <div className="space-y-5 lg:col-span-7">
          {loadingDetail && !selectedCard && (
            <div className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-20">
              <Loader2 className="h-6 w-6 animate-spin text-amber-500" />
            </div>
          )}

          {selectedCard && detail && (
            <>
              {/* Card Header & Price Summary */}
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex flex-col gap-4 sm:flex-row">
                  {selectedCard.image_url && (
                    <img
                      src={selectedCard.image_url}
                      alt={selectedCard.name_en || selectedCard.name_th}
                      className="h-44 w-32 shrink-0 self-center rounded-xl object-cover shadow-md sm:self-start"
                    />
                  )}
                  <div className="flex-1 space-y-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-bold text-amber-800">
                          {selectedCard.set_code} • {selectedCard.rarity}
                        </span>
                        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                          {LIQUIDITY_EN[selectedCard.liquidity_label] || selectedCard.liquidity_label}
                        </span>
                      </div>
                      <h3 className="mt-1.5 text-xl font-extrabold text-slate-900">
                        {selectedCard.name_en || selectedCard.name_th}
                      </h3>
                      <p className="text-xs text-slate-500">
                        {selectedCard.name_th} • Set {selectedCard.set_code} (#{selectedCard.card_number}) • Released{" "}
                        {selectedCard.release_date}
                      </p>
                    </div>

                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                      <div className="rounded-xl bg-slate-50 p-3">
                        <p className="text-[11px] font-medium text-slate-500">Current Thai Price</p>
                        <p className="mt-0.5 text-lg font-extrabold text-slate-900">
                          {fmtThb(selectedCard.price_thb)}
                        </p>
                        {selectedCard.price_adjusted_note && (
                          <p className="mt-0.5 text-[10px] text-amber-700">
                            Adjusted to local Thai market parity
                          </p>
                        )}
                      </div>

                      <div className="rounded-xl bg-amber-50/80 p-3">
                        <p className="text-[11px] font-medium text-amber-800">
                          1-Month Forecast (Base)
                        </p>
                        <p className="mt-0.5 text-lg font-extrabold text-amber-900">
                          {fmtThb(selectedCard.forecast_4w_p50_thb)}
                        </p>
                        <p className="mt-0.5 flex items-center gap-1 text-[11px] font-semibold text-slate-700">
                          {selectedCard.expected_return_4w_pct >= 0 ? (
                            <TrendingUp className="h-3 w-3 text-emerald-600" />
                          ) : (
                            <TrendingDown className="h-3 w-3 text-rose-600" />
                          )}
                          {SIGNAL_EN[selectedCard.signal] || selectedCard.signal} (
                          {selectedCard.expected_return_4w_pct >= 0 ? "+" : ""}
                          {selectedCard.expected_return_4w_pct}%)
                        </p>
                      </div>

                      <div className="col-span-2 rounded-xl bg-slate-50 p-3 sm:col-span-1">
                        <p className="text-[11px] font-medium text-slate-500">Japanese Counterpart</p>
                        {selectedCard.jp_price_thb ? (
                          <>
                            <p className="mt-0.5 text-lg font-extrabold text-slate-900">
                              {fmtThb(selectedCard.jp_price_thb)}
                            </p>
                            <p className="mt-0.5 text-[11px] text-slate-600">
                              Thai is {Math.round((selectedCard.th_to_jp_ratio || 0) * 100)}% of Japan
                            </p>
                          </>
                        ) : (
                          <p className="mt-1 text-xs text-slate-400">No Japanese match yet</p>
                        )}
                      </div>
                    </div>

                    {/* Plain-language Price Range */}
                    <div className="grid gap-3 rounded-xl border border-slate-100 bg-slate-50/70 p-3 sm:grid-cols-2">
                      <div>
                        <p className="flex items-center gap-1 text-xs font-semibold text-slate-700">
                          <Sparkles className="h-3.5 w-3.5 text-amber-500" />
                          1-Month Expected Range
                        </p>
                        <p className="mt-1 text-xs text-slate-600">
                          Conservative: <b>{fmtThb(selectedCard.forecast_4w_p10_thb)}</b> • Base:{" "}
                          <b>{fmtThb(selectedCard.forecast_4w_p50_thb)}</b> • Optimistic:{" "}
                          <b>{fmtThb(selectedCard.forecast_4w_p90_thb)}</b>
                        </p>
                      </div>
                      <div>
                        <p className="flex items-center gap-1 text-xs font-semibold text-slate-700">
                          <Scale className="h-3.5 w-3.5 text-indigo-500" />
                          Estimated Fair Market Value
                        </p>
                        <p className="mt-1 text-xs text-slate-600">
                          Range <b>{fmtThb(selectedCard.fair_value_p10_thb)}</b> –{" "}
                          <b>{fmtThb(selectedCard.fair_value_p90_thb)}</b> (Mid{" "}
                          <b>{fmtThb(selectedCard.fair_value_p50_thb)}</b>)
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* Thai Grading ROI Calculator (PSA vs CGC) */}
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="flex items-center gap-2 text-sm font-bold text-slate-900">
                      <Award className="h-4 w-4 text-amber-500" />
                      Grading Profitability (PSA vs. CGC) — Full Thailand Cost Breakdown
                    </h4>
                    <p className="mt-0.5 text-xs text-slate-500">
                      Includes Thai middleman grading fees, round-trip shipping &amp; insurance, customs/VAT risk, and selling fees
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setGem10Prob(50)}
                      className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                        gem10Prob === 50
                          ? "bg-slate-900 text-white"
                          : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                      }`}
                    >
                      Clean NM (~50% Gem 10)
                    </button>
                    <button
                      type="button"
                      onClick={() => setGem10Prob(34)}
                      className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                        gem10Prob === 34
                          ? "bg-slate-900 text-white"
                          : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                      }`}
                    >
                      Tough to Grade (~34% Gem 10)
                    </button>
                  </div>
                </div>

                {detail.bestGrading && (
                  <div
                    className={`mt-3 flex items-center gap-2 rounded-xl px-3.5 py-2.5 text-xs font-medium ${
                      detail.bestGrading.is_worth_grading
                        ? "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200"
                        : "bg-rose-50 text-rose-800 ring-1 ring-rose-200"
                    }`}
                  >
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                    {detail.bestGrading.is_worth_grading ? (
                      <span>
                        <b>Worth Grading:</b> Best option is <b>{detail.bestGrading.company}</b> sold via{" "}
                        <b>{PLATFORM_EN[detail.bestGrading.exit_platform] || detail.bestGrading.exit_platform_th}</b> with
                        estimated net profit of <b>+{fmtThb(detail.bestGrading.expected_profit_thb)}</b> (
                        {detail.bestGrading.expected_roi_pct >= 0 ? "+" : ""}
                        {detail.bestGrading.expected_roi_pct}%)
                      </span>
                    ) : (
                      <span>
                        <b>Better Kept Raw:</b> Total grading and shipping costs outweigh the expected graded upside at this price point.
                      </span>
                    )}
                  </div>
                )}

                <div className="mt-4 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="py-2 pr-3 font-semibold">Grader / Sales Channel</th>
                        <th className="px-2 py-2 text-right font-semibold">Total Cost</th>
                        <th className="px-2 py-2 text-right font-semibold">Net if Grade 10</th>
                        <th className="px-2 py-2 text-right font-semibold">Est. Net Profit</th>
                        <th className="px-2 py-2 text-right font-semibold">Min Gem-10 %</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {detail.gradingOptions.map((opt) => (
                        <tr key={`${opt.company}-${opt.exit_platform}`} className="hover:bg-slate-50">
                          <td className="py-2.5 pr-3">
                            <span className="font-bold text-slate-900">{opt.company}</span>
                            <span className="ml-1.5 text-slate-600">
                              {PLATFORM_EN[opt.exit_platform] || opt.exit_platform_th}
                            </span>
                            <div className="text-[10px] text-slate-400">
                              ~{opt.turnaround_weeks}w turnaround • Fees &amp; shipping {fmtThb(opt.grading_overhead_thb)}
                            </div>
                          </td>
                          <td className="px-2 py-2.5 text-right font-medium text-slate-700">
                            {fmtThb(opt.total_cost_thb)}
                          </td>
                          <td className="px-2 py-2.5 text-right font-semibold text-slate-800">
                            {fmtThb(opt.grade10_net_thb)}
                          </td>
                          <td
                            className={`px-2 py-2.5 text-right font-bold ${
                              opt.expected_profit_thb >= 0 ? "text-emerald-600" : "text-rose-600"
                            }`}
                          >
                            {opt.expected_profit_thb >= 0 ? "+" : ""}
                            {fmtThb(opt.expected_profit_thb)}
                            <div className="text-[10px] font-normal text-slate-400">
                              ({opt.expected_roi_pct >= 0 ? "+" : ""}
                              {opt.expected_roi_pct}%)
                            </div>
                          </td>
                          <td className="px-2 py-2.5 text-right font-semibold text-slate-700">
                            {opt.breakeven_gem10_pct >= 100
                              ? "Not worth"
                              : `${opt.breakeven_gem10_pct}%`}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
