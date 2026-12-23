"use client";

import React, { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertCircle, Award, CheckCircle2, Cpu, Layers, ShieldAlert } from "lucide-react";
import { fmtThb, fmtUsd } from "@/lib/apiClient";
import type { PokemonMetadata } from "@/lib/types";

interface Props {
  meta: PokemonMetadata;
  isDark?: boolean;
}

function translateBenchmarkNote(note: string, idx: number): string {
  if (!/[\u0E00-\u0E7F]/.test(note)) return note;
  if (idx === 0) return "Best overall accuracy using price trends, trading volume, and card attributes";
  if (note.toLowerCase().includes("random") || note.includes("คงเดิม")) {
    return "Simple baseline assuming prices stay unchanged";
  }
  if (note.toLowerCase().includes("ridge") || note.toLowerCase().includes("linear")) {
    return "Linear trend baseline";
  }
  return "Comparison benchmark model";
}

export default function ModelInsightsTab({ meta, isDark = false }: Props) {
  const gridColor = isDark ? "#1e293b" : "#e2e8f0";
  const [fiTab, setFiTab] = useState<"forecast" | "bullish" | "fair_value">("forecast");

  const fiData =
    fiTab === "forecast"
      ? meta.feature_importance_forecast
      : fiTab === "bullish"
      ? meta.feature_importance_bullish
      : meta.feature_importance_fair_value;

  return (
    <div className="space-y-6">
      {/* Open-Source Data Attribution + Disclaimer */}
      <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-4 text-xs leading-relaxed text-amber-950">
        <div>
          <strong>Data Sources:</strong> Built on real market prices and weekly trading history
          from <strong>CardStreet</strong> (Thai market), <strong>TCGCSV / TCGplayer</strong>{" "}
          (Japanese &amp; English markets —{" "}
          <strong>{meta.eda.total_weekly_rows.toLocaleString()} weekly price records</strong> across{" "}
          {meta.eda.unique_cards.toLocaleString()} English cards), and{" "}
          <a
            href="https://github.com/nayelsdk/Quantitative_Portfolio_Pokemon_Card"
            target="_blank"
            rel="noreferrer"
            className="font-semibold underline hover:text-amber-700"
          >
            Quantitative_Portfolio_Pokemon_Card
          </a>
          , with card artwork from{" "}
          <a
            href="https://pokemontcg.io/"
            target="_blank"
            rel="noreferrer"
            className="underline hover:text-amber-700"
          >
            Pokémon TCG API
          </a>
          .
        </div>
        <div className="mt-1.5 flex items-start gap-1.5 text-amber-900">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            <strong>Disclaimer:</strong> Collectible card markets are volatile and can move
            sharply on news outside historical data (such as reprints, tournament meta shifts, or
            social media hype). This tool is for educational and collector research purposes only
            and is <strong>not financial advice</strong>.
          </span>
        </div>
      </div>

      {/* KPIs */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Weekly Market Records</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">
            {meta.eda.total_weekly_rows.toLocaleString()}
          </div>
          <div className="mt-0.5 text-xs text-slate-400">
            {meta.eda.unique_cards.toLocaleString()} English cards (TCGplayer)
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Average Price Error</div>
          <div className="mt-1 text-2xl font-bold text-emerald-600">
            {meta.benchmarks[0]?.mape_pct}%
          </div>
          <div className="mt-0.5 text-xs text-emerald-700">
            Outperforms assuming prices stay flat
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Uptrend Detection Score</div>
          <div className="mt-1 text-2xl font-bold text-amber-600">
            {(meta.bullish_classifier_metrics.roc_auc * 100).toFixed(1)}%
          </div>
          <div className="mt-0.5 text-xs text-slate-400">
            Accuracy spotting rising cards (ROC-AUC)
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">Price Range Reliability</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">
            {meta.quantile_coverage_pct}%
          </div>
          <div className="mt-0.5 text-xs text-slate-400">
            Real prices landing inside expected range (80% target)
          </div>
        </div>
      </div>

      {/* Benchmark Table */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-center gap-2">
          <Award className="h-5 w-5 text-amber-500" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Backtest Accuracy Comparison
            </h3>
            <p className="text-xs text-slate-500">
              Evaluated strictly on future dates with a 4-week safety gap so the model never peeks
              at upcoming prices.
            </p>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="py-2.5 pr-4 font-medium">Method / Model</th>
                <th className="py-2.5 pr-4 text-right font-medium">Error Score (Log)</th>
                <th className="py-2.5 pr-4 text-right font-medium">Avg Error ($ / ฿)</th>
                <th className="py-2.5 pr-4 text-right font-medium">Avg Error (%)</th>
                <th className="py-2.5 font-medium">Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {meta.benchmarks.map((b, i) => (
                <tr key={b.model} className={i === 0 ? "bg-emerald-50/50 font-medium" : ""}>
                  <td className="py-2.5 pr-4 text-slate-900">
                    {i === 0 && (
                      <span className="mr-1.5 inline-block rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                        Best
                      </span>
                    )}
                    {b.model}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono font-semibold text-slate-900">
                    {b.rmse_log_return.toFixed(4)}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-700">
                    {fmtUsd(b.rmse_usd)} ({fmtThb(b.rmse_usd * meta.usd_to_thb)})
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-600">
                    {b.mape_pct.toFixed(2)}%
                  </td>
                  <td className="py-2.5 text-slate-600">
                    {translateBenchmarkNote(b.notes, i)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900">
              Top Factors Driving Price Estimates (%)
            </h3>
            <div className="flex rounded-lg bg-slate-100 p-0.5 text-xs">
              {(
                [
                  ["forecast", "Price Trend"],
                  ["bullish", "Upside Chance"],
                  ["fair_value", "Fair Value"],
                ] as const
              ).map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setFiTab(k)}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${
                    fiTab === k ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={fiData}
                layout="vertical"
                margin={{ top: 5, right: 20, left: 10, bottom: 5 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                <XAxis type="number" unit="%" tick={{ fontSize: 11 }} />
                <YAxis
                  type="category"
                  dataKey="feature"
                  width={150}
                  tick={{ fontSize: 11, fill: isDark ? "#cbd5e1" : "#334155" }}
                />
                <Tooltip formatter={(v: number) => [`${v}%`, "Importance Share"]} />
                <Bar
                  dataKey="importance_pct"
                  fill={fiTab === "bullish" ? "#10b981" : fiTab === "fair_value" ? "#4f46e5" : "#d97706"}
                  radius={[0, 4, 4, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="mb-3 text-sm font-semibold text-slate-900">
            Average Weekly Pokémon Card Market Price (THB)
          </h3>
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={meta.eda.market_trend}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                <XAxis dataKey="date" tick={{ fontSize: 10 }} minTickGap={25} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `฿${v}`} />
                <Tooltip
                  formatter={(v: number) => [
                    `${fmtThb(v)} (${fmtUsd(v / meta.usd_to_thb)})`,
                    "Market Average",
                  ]}
                />
                <Line
                  type="monotone"
                  dataKey="avg_price_thb"
                  name="Average Market Price (THB)"
                  stroke="#d97706"
                  strokeWidth={2.5}
                  dot={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Highlights */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <ShieldAlert className="h-5 w-5 text-amber-500" />
          <h4 className="mt-2.5 text-sm font-semibold text-slate-900">
            Leak-Free Future Testing
          </h4>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            Training and test periods are strictly separated by date with a 4-week gap, so accuracy
            metrics reflect real forward-looking performance without hindsight bias.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <Layers className="h-5 w-5 text-emerald-600" />
          <h4 className="mt-2.5 text-sm font-semibold text-slate-900">
            Price History + Card Attributes
          </h4>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            Combines recent momentum, price swings, trading activity, and previous highs with card
            traits such as age, rarity, illustrator, and Pokémon popularity.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <Cpu className="h-5 w-5 text-indigo-600" />
          <h4 className="mt-2.5 text-sm font-semibold text-slate-900">
            Live Market Sync + Dual Currency
          </h4>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            Supports daily raw price updates from TCGCSV and PSA 9 / PSA 10 price history uploads
            from PriceCharting, with automatic USD and THB conversion throughout.
          </p>
        </div>
      </div>

      <div className="rounded-2xl border border-slate-200 bg-slate-900 p-5 text-white shadow-sm">
        <h4 className="text-sm font-semibold">Key Platform Capabilities</h4>
        <div className="mt-3 grid grid-cols-1 gap-2.5 text-xs text-slate-300 sm:grid-cols-2">
          {[
            "Separate views for Thai (THB), Japanese (JPY/THB), and English (USD/THB) Pokémon cards",
            "Expected price ranges (Conservative, Base, Optimistic) calibrated to ~80% real-world coverage",
            "Thai PSA vs. CGC grading profit calculator including middleman, shipping, customs, and selling fees",
            "Forecast horizons from 1 week up to 5 years with long-term market scenario simulations",
            "Single-card lookup plus bulk Excel/CSV portfolio valuation with automatic column matching",
            "Live raw price refresh from TCGCSV and PSA 9 / PSA 10 support via PriceCharting files",
          ].map((item) => (
            <div key={item} className="flex items-start gap-2">
              <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
              <span>{item}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
