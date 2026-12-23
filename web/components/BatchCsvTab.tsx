"use client";

import React, { useMemo, useRef, useState } from "react";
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
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Loader2,
  Sparkles,
  TrendingDown,
  TrendingUp,
  UploadCloud,
} from "lucide-react";
import { fmtThb, fmtUsd, predictPortfolioCsv } from "@/lib/apiClient";
import type { PortfolioBatchReport, PortfolioRowPrediction } from "@/lib/types";

const CSV_HORIZON_PRESETS = [
  { label: "1 Month", weeks: 4 },
  { label: "3 Months", weeks: 13 },
  { label: "6 Months", weeks: 26 },
  { label: "1 Year", weeks: 52 },
  { label: "2 Years", weeks: 104 },
  { label: "3 Years", weeks: 156 },
  { label: "5 Years", weeks: 260 },
] as const;

function formatHorizonEn(weeks: number): string {
  if (weeks < 4) return `${weeks} wk${weeks === 1 ? "" : "s"}`;
  if (weeks === 4) return "1 Month";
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

export default function BatchCsvTab({ isDark = false }: { isDark?: boolean }) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const lastFileRef = useRef<File | null>(null);
  const [horizonWeeks, setHorizonWeeks] = useState<number>(52);
  const [fileName, setFileName] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [results, setResults] = useState<PortfolioRowPrediction[]>([]);
  const [report, setReport] = useState<PortfolioBatchReport | null>(null);
  const [signalFilter, setSignalFilter] = useState<
    "ALL" | "Bullish" | "Neutral" | "Bearish" | "Fair Value"
  >("ALL");
  const [searchQuery, setSearchQuery] = useState("");

  const horizonText = formatHorizonEn(horizonWeeks);

  async function handleFile(file: File, targetWeeks = horizonWeeks) {
    if (!/\.(csv|xlsx|xls)$/i.test(file.name)) {
      setError("Please upload a .csv or Excel (.xlsx / .xls) file only.");
      return;
    }
    lastFileRef.current = file;
    setError(null);
    setFileName(file.name);
    setIsRunning(true);
    try {
      const { predictions, report: rep } = await predictPortfolioCsv(file, targetWeeks);
      setResults(predictions);
      setReport(rep);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to evaluate portfolio file.");
      setResults([]);
      setReport(null);
    } finally {
      setIsRunning(false);
    }
  }

  function handleHorizonChange(weeks: number) {
    setHorizonWeeks(weeks);
    if (lastFileRef.current && !isRunning) {
      handleFile(lastFileRef.current, weeks);
    }
  }

  async function loadSample(path: string, label: string) {
    setError(null);
    setIsRunning(true);
    try {
      const res = await fetch(path);
      if (!res.ok) throw new Error(`Failed to load sample file (${res.status})`);
      const blob = await res.blob();
      await handleFile(new File([blob], label, { type: "text/csv" }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load sample file.");
      setIsRunning(false);
    }
  }

  function handleDownloadCsv() {
    if (results.length === 0) return;
    const rows = results.map((r) => ({
      ...r.rawRow,
      forecast_horizon: horizonText,
      prediction_mode: r.mode,
      current_price_usd: r.current_price_usd,
      current_price_thb: r.current_price_thb,
      predicted_price_usd: r.predicted_price_usd,
      predicted_price_thb: r.predicted_price_thb,
      p10_usd: r.price_p10_usd,
      p90_usd: r.price_p90_usd,
      p10_thb: r.price_p10_thb,
      p90_thb: r.price_p90_thb,
      expected_return_pct: r.expected_return_pct,
      bullish_prob: r.bullish_prob,
      signal: r.signal,
    }));
    const csv = Papa.unparse(rows);
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(fileName ?? "pokemon_portfolio").replace(/\.(csv|xlsx|xls)$/i, "")}_forecast.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const chartData = useMemo(() => {
    return results
      .filter((r) => r.mode === "Forecast" || r.mode === "4W-Forecast")
      .slice(0, 20)
      .map((r) => ({
        name: r.card_name.length > 14 ? `${r.card_name.slice(0, 14)}…` : r.card_name,
        retPct: r.expected_return_pct,
      }));
  }, [results]);

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return results.filter((r) => {
      if (signalFilter !== "ALL" && r.signal !== signalFilter) return false;
      if (!q) return true;
      return (
        r.card_name.toLowerCase().includes(q) ||
        r.rarity.toLowerCase().includes(q) ||
        r.series.toLowerCase().includes(q) ||
        r.card_id.toLowerCase().includes(q)
      );
    });
  }, [results, signalFilter, searchQuery]);

  const signalBadge = (sig: PortfolioRowPrediction["signal"]) => {
    if (sig === "Bullish")
      return "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200";
    if (sig === "Bearish")
      return "bg-rose-50 text-rose-700 ring-1 ring-rose-200";
    if (sig === "Fair Value")
      return "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200";
    return "bg-slate-100 text-slate-700 ring-1 ring-slate-200";
  };

  const signalLabelEn = (sig: PortfolioRowPrediction["signal"] | "ALL") => {
    if (sig === "ALL") return "All";
    if (sig === "Bullish") return "Upward";
    if (sig === "Bearish") return "Downward";
    if (sig === "Fair Value") return "Fair Value";
    return "Steady";
  };

  return (
    <div className="space-y-6">
      {/* Upload Card */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">
              Upload Your Card Portfolio (Excel or CSV) for Future Value Estimates
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Shown in both <strong>USD ($)</strong> and <strong>THB (฿)</strong> — cards with
              market prices get a{" "}
              <span className="font-medium text-emerald-700">future price forecast</span>, while
              unpriced cards get a{" "}
              <span className="font-medium text-indigo-700">fair value estimate</span> from their
              attributes.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={isRunning}
              onClick={() =>
                loadSample(
                  "/samples/sample_portfolio_mixed.csv",
                  "sample_portfolio_mixed.csv"
                )
              }
              className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 px-3.5 py-2 text-xs font-semibold text-slate-950 shadow-sm transition hover:bg-amber-400 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Try 25 Popular Cards (Charizard / Pikachu)
            </button>
            <button
              type="button"
              disabled={isRunning}
              onClick={() =>
                loadSample(
                  "/samples/sample_portfolio_coldstart.csv",
                  "sample_portfolio_coldstart.csv"
                )
              }
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" />
              Try Unpriced Cards Sample
            </button>
            <a
              href="/samples/sample_portfolio_mixed.csv"
              download="pokemon_portfolio_template.csv"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-600 transition hover:bg-slate-100"
            >
              <Download className="h-3.5 w-3.5" />
              CSV Template
            </a>
          </div>
        </div>

        {/* Horizon Picker for Portfolio CSV */}
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
            <CalendarClock className="h-4 w-4 text-amber-600" />
            Forecast Horizon:
          </span>
          <div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1 text-xs font-semibold">
            {CSV_HORIZON_PRESETS.map((preset) => (
              <button
                key={preset.weeks}
                type="button"
                disabled={isRunning}
                onClick={() => handleHorizonChange(preset.weeks)}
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

        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            const f = e.dataTransfer.files?.[0];
            if (f) handleFile(f);
          }}
          onClick={() => fileInputRef.current?.click()}
          className={`mt-5 flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition ${
            isDragging
              ? "border-amber-500 bg-amber-50/50"
              : "border-slate-300 bg-slate-50/60 hover:border-amber-400 hover:bg-slate-50"
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,.xlsx,.xls"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleFile(f);
              e.target.value = "";
            }}
          />
          {isRunning ? (
            <div className="flex flex-col items-center gap-3">
              <Loader2 className="h-8 w-8 animate-spin text-amber-500" />
              <div className="text-sm font-medium text-slate-700">
                Evaluating portfolio {fileName}...
              </div>
            </div>
          ) : (
            <>
              <UploadCloud className="h-9 w-9 text-slate-400" />
              <p className="mt-2 text-sm font-medium text-slate-700">
                Drag and drop your Excel (.xlsx / .xls) or CSV portfolio file here, or{" "}
                <span className="text-amber-600 underline">click to browse</span>
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Automatically recognizes English or Thai column names (e.g., Card Name, Price
                USD/THB, Quantity, Set, Rarity) and keeps all extra columns in your exported report.
              </p>
            </>
          )}
        </div>

        {error && (
          <div className="mt-4 flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}
      </div>

      {/* Results */}
      {report && results.length > 0 && (
        <>
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-start gap-3">
                <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">
                    Evaluated {report.totalRows.toLocaleString()} cards from{" "}
                    <span className="font-mono text-amber-600">{fileName}</span> in{" "}
                    <span className="font-semibold">{report.inferenceTimeMs} ms</span>
                  </h3>
                  <div className="mt-1.5 flex flex-wrap gap-2 text-xs">
                    <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 font-medium text-emerald-700 ring-1 ring-emerald-200">
                      Price Forecast ({horizonText}): {report.forecastRows} cards
                    </span>
                    <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 font-medium text-indigo-700 ring-1 ring-indigo-200">
                      Attribute Fair Value: {report.fairValueRows} cards
                    </span>
                    {typeof report.catalogMatchedRows === "number" && report.catalogMatchedRows > 0 && (
                      <span className="rounded-full bg-amber-50 px-2.5 py-0.5 font-medium text-amber-800 ring-1 ring-amber-200">
                        Auto-matched from catalog: {report.catalogMatchedRows} cards
                      </span>
                    )}
                  </div>
                  {report.detectedColumns && Object.keys(report.detectedColumns).length > 0 && (
                    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                      <span className="font-semibold text-slate-600">Detected columns:</span>
                      {Object.entries(report.detectedColumns).map(([k, colName]) => (
                        <span
                          key={k}
                          className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                        >
                          {colName}
                        </span>
                      ))}
                      {report.extraColumns && report.extraColumns.length > 0 && (
                        <span className="text-[10px] text-slate-400">
                          (+{report.extraColumns.length} extra columns preserved)
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={handleDownloadCsv}
                className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-slate-800"
              >
                <Download className="h-4 w-4" />
                Download Portfolio CSV
              </button>
            </div>
          </div>

          {/* Dual-Currency Portfolio KPIs */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="text-xs font-medium text-slate-500">Current Portfolio Value</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">
                {fmtUsd(report.portfolioCurrentUsd)}
              </div>
              <div className="mt-0.5 text-sm font-semibold text-slate-600">
                {fmtThb(report.portfolioCurrentThb)}
              </div>
            </div>

            <div className="rounded-2xl border border-amber-200 bg-amber-50/40 p-5 shadow-sm">
              <div className="text-xs font-medium text-amber-800">
                Expected Value in {horizonText}
              </div>
              <div className="mt-1 text-2xl font-bold text-slate-900">
                {fmtUsd(report.portfolioForecastUsd)}
              </div>
              <div className="mt-0.5 text-sm font-semibold text-amber-800">
                {fmtThb(report.portfolioForecastThb)}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="text-xs font-medium text-slate-500">
                Expected Gain / Loss ({horizonText})
              </div>
              <div
                className={`mt-1 flex items-center gap-1.5 text-2xl font-bold ${
                  report.portfolioPnlUsd >= 0 ? "text-emerald-600" : "text-rose-600"
                }`}
              >
                {report.portfolioPnlUsd >= 0 ? (
                  <TrendingUp className="h-5 w-5" />
                ) : (
                  <TrendingDown className="h-5 w-5" />
                )}
                {report.portfolioPnlUsd >= 0 ? "+" : ""}
                {fmtUsd(report.portfolioPnlUsd)} ({report.portfolioPnlPct >= 0 ? "+" : ""}
                {report.portfolioPnlPct.toFixed(2)}%)
              </div>
              <div className="mt-0.5 text-sm font-medium text-slate-600">
                {report.portfolioPnlThb >= 0 ? "+" : ""}
                {fmtThb(report.portfolioPnlThb)}
              </div>
            </div>
          </div>

          {/* Expected Return Bar Chart */}
          {chartData.length > 0 && (
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-900">
                Expected Price Change per Card in {horizonText} (%)
              </h3>
              <div className="mt-4 h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke={isDark ? "#1e293b" : "#e2e8f0"} />
                    <XAxis dataKey="name" tick={{ fontSize: 10 }} interval={0} angle={-20} textAnchor="end" height={55} />
                    <YAxis unit="%" tick={{ fontSize: 11 }} />
                    <ReferenceLine y={0} stroke="#64748b" />
                    <Tooltip formatter={(v: number) => [`${v >= 0 ? "+" : ""}${v}%`, `Expected Change (${horizonText})`]} />
                    <Bar dataKey="retPct" radius={[4, 4, 0, 0]}>
                      {chartData.map((d, i) => (
                        <Cell key={i} fill={d.retPct >= 0 ? "#10b981" : "#f43f5e"} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {/* Table */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                Portfolio Breakdown ({filtered.length} cards)
              </h3>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search card name, rarity, or series..."
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs focus:border-amber-500 focus:outline-none"
                />
                {(["ALL", "Bullish", "Neutral", "Bearish", "Fair Value"] as const).map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => setSignalFilter(s)}
                    className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                      signalFilter === s
                        ? "bg-slate-900 text-white"
                        : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    {signalLabelEn(s)}
                  </button>
                ))}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2.5 pr-3 font-medium">Card</th>
                    <th className="py-2.5 pr-3 font-medium">Rarity / Series</th>
                    <th className="py-2.5 pr-3 text-center font-medium">Qty</th>
                    <th className="py-2.5 pr-3 text-right font-medium">Current ($ / ฿)</th>
                    <th className="py-2.5 pr-3 text-right font-medium">
                      {horizonText} Est. ($ / ฿)
                    </th>
                    <th className="py-2.5 pr-3 text-right font-medium">Expected Range ($)</th>
                    <th className="py-2.5 pr-3 text-right font-medium">Change</th>
                    <th className="py-2.5 text-right font-medium">Outlook</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filtered.slice(0, 100).map((row) => (
                    <tr key={row.rowIndex} className="hover:bg-slate-50">
                      <td className="py-2.5 pr-3">
                        <div className="flex items-center gap-2.5">
                          {row.images_url ? (
                            <img
                              src={row.images_url}
                              alt={row.card_name}
                              className="h-10 w-7 rounded object-cover shadow-sm"
                              loading="lazy"
                            />
                          ) : (
                            <div className="h-10 w-7 rounded bg-slate-200" />
                          )}
                          <div>
                            <div className="font-semibold text-slate-900">{row.card_name}</div>
                            <div className="font-mono text-[10px] text-slate-400">{row.card_id}</div>
                          </div>
                        </div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="text-slate-700">{row.rarity}</div>
                        <div className="text-[11px] text-slate-400">{row.series}</div>
                      </td>
                      <td className="py-2.5 pr-3 text-center font-mono text-slate-700">
                        ×{row.quantity_owned}
                      </td>
                      <td className="py-2.5 pr-3 text-right">
                        <div className="font-mono font-medium text-slate-800">
                          {fmtUsd(row.current_price_usd)}
                        </div>
                        <div className="font-mono text-[11px] text-slate-400">
                          {fmtThb(row.current_price_thb)}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 text-right">
                        <div className="font-mono font-bold text-slate-900">
                          {fmtUsd(row.predicted_price_usd)}
                        </div>
                        <div className="font-mono text-[11px] text-amber-700">
                          {fmtThb(row.predicted_price_thb)}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-[11px] text-slate-500">
                        {fmtUsd(row.price_p10_usd)} – {fmtUsd(row.price_p90_usd)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono font-semibold">
                        <span
                          className={
                            row.expected_return_pct >= 0 ? "text-emerald-600" : "text-rose-600"
                          }
                        >
                          {row.expected_return_pct >= 0 ? "+" : ""}
                          {row.expected_return_pct.toFixed(1)}%
                        </span>
                      </td>
                      <td className="py-2.5 text-right">
                        <span
                          className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ${signalBadge(
                            row.signal
                          )}`}
                        >
                          {signalLabelEn(row.signal)}
                        </span>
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
  );
}
