"use client";

import React, { useEffect, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Loader2, Search, TrendingDown, TrendingUp } from "lucide-react";
import { fetchJpCardDetail, fmtThb, fmtUsd, searchJpCards } from "@/lib/apiClient";
import type { JpCardDetailResponse, JpCardItem } from "@/lib/types";

interface Props {
  isDark?: boolean;
}

const SIGNAL_EN: Record<string, string> = {
  แนวโน้มขึ้น: "Trending Up",
  แนวโน้มลง: "Trending Down",
  ทรงตัว: "Steady",
};

export default function JapanMarketTab({ isDark = false }: Props) {
  const gridColor = isDark ? "#1e293b" : "#e2e8f0";
  const [query, setQuery] = useState("");
  const [setCode, setSetCode] = useState("");
  const [rarity, setRarity] = useState("");
  const [sets, setSets] = useState<string[]>([]);
  const [rarities, setRarities] = useState<string[]>([]);
  const [cards, setCards] = useState<JpCardItem[]>([]);
  const [totalCatalog, setTotalCatalog] = useState(0);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<JpCardDetailResponse | null>(null);
  const [loadingList, setLoadingList] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(async () => {
      setLoadingList(true);
      try {
        const res = await searchJpCards(query, setCode, rarity, 24);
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
    }, 200);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query, setCode, rarity]);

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

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-rose-200 bg-rose-50/60 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Japanese Pokémon Card Prices (68-Week Real History)
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Browse {totalCatalog.toLocaleString()} investable Japanese cards (SV8a, SV2a 151, S6a, M2a, M3, etc.) •
              Weekly price charts &amp; 1-month outlook in THB (a key leading indicator for Thai card prices)
            </p>
          </div>
          <span className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-rose-800 ring-1 ring-rose-200">
            68-Week Real Data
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
            placeholder="Search Japanese card name or set code (e.g. Umbreon, Pikachu, Charizard, SV8a)..."
            className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm text-slate-900 focus:border-rose-500 focus:bg-white focus:outline-none"
          />
        </div>
        <select
          value={setCode}
          onChange={(e) => setSetCode(e.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-800 focus:border-rose-500 focus:bg-white focus:outline-none"
        >
          <option value="">All Japanese Sets</option>
          {sets.map((s) => (
            <option key={s} value={s}>
              Set {s}
            </option>
          ))}
        </select>
        <select
          value={rarity}
          onChange={(e) => setRarity(e.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-800 focus:border-rose-500 focus:bg-white focus:outline-none"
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
        {/* Left List */}
        <div className="lg:col-span-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-3 shadow-sm">
            <div className="mb-2 flex items-center justify-between px-1">
              <span className="text-xs font-semibold text-slate-600">
                Japanese Cards ({cards.length} shown)
              </span>
              {loadingList && <Loader2 className="h-3.5 w-3.5 animate-spin text-rose-500" />}
            </div>
            <div className="max-h-[600px] space-y-2 overflow-y-auto pr-1">
              {cards.map((c) => {
                const active = c.product_id === selectedId;
                return (
                  <button
                    key={c.product_id}
                    type="button"
                    onClick={() => setSelectedId(c.product_id)}
                    className={`flex w-full items-center justify-between gap-3 rounded-xl border p-3 text-left transition ${
                      active
                        ? "border-rose-500 bg-rose-50/70 ring-1 ring-rose-400"
                        : "border-slate-100 bg-white hover:border-slate-300 hover:bg-slate-50"
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-bold text-slate-900">{c.name_en}</p>
                      <p className="truncate text-[11px] text-slate-500">
                        Set {c.jp_set_code} #{c.card_number} • {c.rarity}
                      </p>
                      <p className="mt-1 text-[11px] text-slate-500">
                        Past 1M:{" "}
                        <span
                          className={
                            c.return_4w_pct >= 0
                              ? "font-semibold text-emerald-600"
                              : "font-semibold text-rose-600"
                          }
                        >
                          {c.return_4w_pct >= 0 ? "+" : ""}
                          {c.return_4w_pct}%
                        </span>
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-sm font-extrabold text-slate-900">
                        {fmtThb(c.price_thb)}
                      </p>
                      <p className="text-[11px] text-slate-400">{fmtUsd(c.price_usd)}</p>
                      <p
                        className={`text-[11px] font-semibold ${
                          c.expected_return_4w_pct >= 2
                            ? "text-emerald-600"
                            : c.expected_return_4w_pct <= -2
                            ? "text-rose-600"
                            : "text-slate-500"
                        }`}
                      >
                        1M Est: {c.expected_return_4w_pct >= 0 ? "+" : ""}
                        {c.expected_return_4w_pct}%
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right Detail & Chart */}
        <div className="space-y-5 lg:col-span-7">
          {loadingDetail && !card && (
            <div className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-20">
              <Loader2 className="h-6 w-6 animate-spin text-rose-500" />
            </div>
          )}

          {card && detail && (
            <>
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="rounded-full bg-rose-100 px-2.5 py-0.5 text-xs font-bold text-rose-800">
                      Japan • {card.jp_set_code} • {card.rarity}
                    </span>
                    <h3 className="mt-1.5 text-xl font-extrabold text-slate-900">
                      {card.name_en}
                    </h3>
                    <p className="text-xs text-slate-500">
                      Card #{card.card_number} • Released {card.release_date}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="text-xs text-slate-500">1-Month Outlook</p>
                    <p className="mt-0.5 inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 text-xs font-bold text-slate-800">
                      {card.expected_return_4w_pct >= 0 ? (
                        <TrendingUp className="h-3.5 w-3.5 text-emerald-600" />
                      ) : (
                        <TrendingDown className="h-3.5 w-3.5 text-rose-600" />
                      )}
                      {SIGNAL_EN[card.signal] || card.signal} ({Math.round(card.bullish_prob * 100)}% upside chance)
                    </p>
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-xl bg-slate-50 p-3">
                    <p className="text-[11px] text-slate-500">Latest Price (THB)</p>
                    <p className="mt-0.5 text-lg font-extrabold text-slate-900">
                      {fmtThb(card.price_thb)}
                    </p>
                    <p className="text-[10px] text-slate-400">{fmtUsd(card.price_usd)}</p>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3">
                    <p className="text-[11px] text-slate-500">Conservative (1M)</p>
                    <p className="mt-0.5 text-base font-bold text-slate-700">
                      {fmtThb(card.forecast_4w_p10_thb)}
                    </p>
                  </div>
                  <div className="rounded-xl bg-rose-50/80 p-3">
                    <p className="text-[11px] font-medium text-rose-800">Base Forecast (1M)</p>
                    <p className="mt-0.5 text-lg font-extrabold text-rose-900">
                      {fmtThb(card.forecast_4w_p50_thb)}
                    </p>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3">
                    <p className="text-[11px] text-slate-500">Optimistic (1M)</p>
                    <p className="mt-0.5 text-base font-bold text-emerald-700">
                      {fmtThb(card.forecast_4w_p90_thb)}
                    </p>
                  </div>
                </div>
              </div>

              {/* Real 68-Week Price History + 1-Month Forecast Chart */}
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <h4 className="text-sm font-bold text-slate-900">
                  Weekly Price History &amp; 1-Month Forecast Range (THB)
                </h4>
                <p className="mt-0.5 text-xs text-slate-500">
                  Solid line = real historical price • Dashed line &amp; shaded band = 4-week expected range
                </p>
                <div className="mt-4 h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart
                      data={detail.chartSeries.map((pt) => ({
                        ...pt,
                        date: pt.date.replace("สัปดาห์)", "w)"),
                      }))}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                      <XAxis
                        dataKey="date"
                        tick={{ fontSize: 10, fill: "#64748b" }}
                        minTickGap={28}
                      />
                      <YAxis
                        tick={{ fontSize: 11, fill: "#64748b" }}
                        tickFormatter={(v) => `฿${Number(v).toLocaleString()}`}
                        width={70}
                      />
                      <Tooltip
                        formatter={(value: number | string) => [fmtThb(Number(value)), "Price"]}
                        contentStyle={{
                          borderRadius: 12,
                          fontSize: 12,
                          backgroundColor: isDark ? "#0f172a" : "#ffffff",
                          borderColor: gridColor,
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="p90_thb"
                        stroke="none"
                        fill="#fb7185"
                        fillOpacity={0.18}
                        name="Optimistic"
                      />
                      <Area
                        type="monotone"
                        dataKey="p10_thb"
                        stroke="none"
                        fill={isDark ? "#0f172a" : "#ffffff"}
                        fillOpacity={0.9}
                        name="Conservative"
                      />
                      <Line
                        type="monotone"
                        dataKey="actual_thb"
                        stroke="#0f172a"
                        strokeWidth={2.2}
                        dot={false}
                        name="Actual Price"
                      />
                      <Line
                        type="monotone"
                        dataKey="forecast_thb"
                        stroke="#e11d48"
                        strokeWidth={2.4}
                        strokeDasharray="5 4"
                        dot={{ r: 3 }}
                        name="Base Forecast"
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
