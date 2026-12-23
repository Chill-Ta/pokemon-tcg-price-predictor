"use client";

import React, { useEffect, useState } from "react";
import {
  BarChart3,
  FileSpreadsheet,
  Loader2,
  Moon,
  Search,
  Server,
  Sparkles,
  Sun,
} from "lucide-react";
import BatchCsvTab from "@/components/BatchCsvTab";
import CardForecasterTab from "@/components/CardForecasterTab";
import JapanMarketTab from "@/components/JapanMarketTab";
import ModelInsightsTab from "@/components/ModelInsightsTab";
import ThaiMarketTab from "@/components/ThaiMarketTab";
import { API_BASE_URL, fetchMetadata } from "@/lib/apiClient";
import type { PokemonMetadata } from "@/lib/types";

type TabId = "thai" | "japan" | "english" | "portfolio" | "insights";

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<TabId>("thai");
  const [meta, setMeta] = useState<PokemonMetadata | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [isDark, setIsDark] = useState<boolean>(false);

  useEffect(() => {
    const dark = document.documentElement.classList.contains("dark");
    setIsDark(dark);
  }, []);

  const toggleTheme = () => {
    setIsDark((prev) => {
      const next = !prev;
      document.documentElement.classList.toggle("dark", next);
      try {
        localStorage.setItem("pokemon-tcg-theme", next ? "dark" : "light");
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await fetchMetadata();
        if (!cancelled) {
          setMeta(data);
          setStatus("ready");
        }
      } catch (err) {
        if (!cancelled) {
          setStatus("error");
          setErrMsg(
            err instanceof Error ? err.message : "Could not connect to FastAPI Backend"
          );
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto max-w-6xl px-4 py-5 sm:px-6">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="flex items-center gap-2.5">
                <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-amber-500 text-slate-950 shadow-sm">
                  <Sparkles className="h-4 w-4" />
                </span>
                <h1 className="text-xl font-bold tracking-tight text-slate-900">
                  Pokémon TCG Price Tracker &amp; Forecaster (TH • JP • EN)
                </h1>
              </div>
              <p className="mt-1 text-xs text-slate-600">
                Browse Thai, Japanese, and English card prices in THB &amp; USD • Check PSA vs. CGC grading profitability •
                Value your Excel / CSV card portfolio
              </p>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={toggleTheme}
                aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
                className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-200"
              >
                {isDark ? (
                  <>
                    <Sun className="h-3.5 w-3.5 text-amber-400" />
                    Light Mode
                  </>
                ) : (
                  <>
                    <Moon className="h-3.5 w-3.5 text-indigo-600" />
                    Dark Mode
                  </>
                )}
              </button>

              {status === "loading" && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-700 ring-1 ring-amber-200">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Connecting...
                </span>
              )}
              {status === "ready" && (
                <a
                  href={`${API_BASE_URL}/docs`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 ring-1 ring-emerald-200 transition hover:bg-emerald-100"
                >
                  <Server className="h-3.5 w-3.5" />
                  API Ready • Docs
                </a>
              )}
              {status === "error" && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-red-50 px-3 py-1 text-xs font-medium text-red-700 ring-1 ring-red-200">
                  Backend Offline
                </span>
              )}
            </div>
          </div>

          <nav className="mt-5 flex gap-1.5 overflow-x-auto">
            {(
              [
                { id: "thai", label: "🇹🇭 Thai Cards", icon: Sparkles },
                { id: "japan", label: "🇯🇵 Japanese Cards", icon: Search },
                { id: "english", label: "🇺🇸 English Cards", icon: Search },
                { id: "portfolio", label: "Portfolio (Excel / CSV)", icon: FileSpreadsheet },
                { id: "insights", label: "Overview & Data Sources", icon: BarChart3 },
              ] as const
            ).map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                onClick={() => setActiveTab(id)}
                className={`inline-flex shrink-0 items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition sm:text-sm ${
                  activeTab === id
                    ? "bg-slate-900 text-white shadow-sm"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
        {status === "error" && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-5 text-sm text-red-700">
            <p className="font-semibold">
              Unable to connect to FastAPI Backend ({API_BASE_URL})
            </p>
            <p className="mt-1 text-xs">{errMsg}</p>
            <p className="mt-2 font-mono text-xs text-red-800">
              Run locally: cd api &amp;&amp; uvicorn main:app --reload --port 8000
            </p>
          </div>
        )}

        {status === "loading" && !meta && (
          <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-200 bg-white py-20 shadow-sm">
            <Loader2 className="h-8 w-8 animate-spin text-amber-500" />
            <p className="mt-3 text-sm font-medium text-slate-700">
              Loading Pokémon card catalogs and market data...
            </p>
          </div>
        )}

        {meta && (
          <>
            {activeTab === "thai" && <ThaiMarketTab />}
            {activeTab === "japan" && <JapanMarketTab isDark={isDark} />}
            {activeTab === "english" && <CardForecasterTab meta={meta} isDark={isDark} />}
            {activeTab === "portfolio" && <BatchCsvTab isDark={isDark} />}
            {activeTab === "insights" && <ModelInsightsTab meta={meta} isDark={isDark} />}
          </>
        )}
      </main>

      <footer className="mt-12 border-t border-slate-200 bg-white py-5 text-center text-xs text-slate-500">
        <div>
          Pokémon TCG Price Tracker &amp; Forecaster (Thai • Japanese • English | THB &amp; USD)
        </div>
        <div className="mt-1">
          Data sources: CardStreet (TH), TCGCSV (JP &amp; EN), Frankfurter ECB FX, TickerMint &amp;{" "}
          <a
            href="https://github.com/nayelsdk/Quantitative_Portfolio_Pokemon_Card"
            target="_blank"
            rel="noreferrer"
            className="font-medium text-amber-700 underline hover:text-amber-800"
          >
            TCGplayer Open Dataset
          </a>{" "}
          • For educational purposes only — not financial advice.
        </div>
      </footer>
    </div>
  );
}
