"use client";

import React, { useEffect, useState } from "react";
import {
  BarChart3,
  Briefcase,
  Globe,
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
import { tr, type UiLang } from "@/lib/i18n";
import type { PokemonMetadata } from "@/lib/types";

type TabId = "thai" | "japan" | "english" | "portfolio" | "insights";

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<TabId>("thai");
  const [visitedTabs, setVisitedTabs] = useState<Set<TabId>>(() => new Set<TabId>(["thai"]));
  const [meta, setMeta] = useState<PokemonMetadata | null>(null);

  const handleSelectTab = (tab: TabId) => {
    setActiveTab(tab);
    setVisitedTabs((prev) => {
      if (prev.has(tab)) return prev;
      const next = new Set(prev);
      next.add(tab);
      return next;
    });
  };
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [isDark, setIsDark] = useState<boolean>(false);
  const [lang, setLang] = useState<UiLang>("en");

  useEffect(() => {
    const dark = document.documentElement.classList.contains("dark");
    setIsDark(dark);
    try {
      const savedLang = localStorage.getItem("pokemon-tcg-lang");
      if (savedLang === "th" || savedLang === "en") {
        setLang(savedLang);
        document.documentElement.lang = savedLang;
      }
    } catch {
      // ignore storage errors
    }
  }, []);

  const handleSelectLang = (next: UiLang) => {
    setLang(next);
    document.documentElement.lang = next;
    try {
      localStorage.setItem("pokemon-tcg-lang", next);
    } catch {
      // ignore storage errors
    }
  };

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
            <div className="min-w-0">
              <div className="flex items-center gap-2.5">
                <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-amber-500 text-slate-950 shadow-sm">
                  <Sparkles className="h-4 w-4" />
                </span>
                <h1 className="text-xl font-bold tracking-tight text-slate-900">
                  {tr(
                    lang,
                    "Pokémon TCG Price Tracker & Forecaster (TH • JP • EN)",
                    "ระบบเช็คและทำนายราคาการ์ดโปเกมอน (ไทย • ญี่ปุ่น • อังกฤษ)"
                  )}
                </h1>
              </div>
              <p className="mt-1 text-xs text-slate-600">
                {tr(
                  lang,
                  "Browse Thai, Japanese, and English card prices in THB & USD • Check PSA vs. CGC grading profitability • Build & forecast your custom card portfolio",
                  "เช็คราคาและแนวโน้มการ์ดไทย ญี่ปุ่น อังกฤษ (บาท & USD) • คำนวณความคุ้มค่าส่งเกรด PSA vs. CGC • จัดพอร์ตการ์ดเพื่อประเมินมูลค่าล่วงหน้า"
                )}
              </p>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2 sm:flex-nowrap">
              {/* Language Switcher (EN / ไทย) */}
              <div
                className="inline-flex items-center rounded-full border border-slate-200 bg-slate-100 p-0.5 text-xs font-semibold"
                role="group"
                aria-label="Language switcher"
              >
                <span className="pl-2 pr-1 text-slate-500">
                  <Globe className="h-3.5 w-3.5" />
                </span>
                <button
                  type="button"
                  onClick={() => handleSelectLang("en")}
                  className={`w-10 rounded-full py-1 text-center transition ${
                    lang === "en"
                      ? "bg-slate-900 text-white shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  EN
                </button>
                <button
                  type="button"
                  onClick={() => handleSelectLang("th")}
                  className={`w-10 rounded-full py-1 text-center transition ${
                    lang === "th"
                      ? "bg-slate-900 text-white shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  ไทย
                </button>
              </div>

              <button
                type="button"
                onClick={toggleTheme}
                aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
                className="inline-flex w-[108px] shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-full border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-200"
              >
                {isDark ? (
                  <>
                    <Sun className="h-3.5 w-3.5 text-amber-400" />
                    {tr(lang, "Light Mode", "โหมดสว่าง")}
                  </>
                ) : (
                  <>
                    <Moon className="h-3.5 w-3.5 text-indigo-600" />
                    {tr(lang, "Dark Mode", "โหมดมืด")}
                  </>
                )}
              </button>

              {status === "loading" && (
                <span className="inline-flex min-w-[152px] shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-700 ring-1 ring-amber-200">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  {tr(lang, "Connecting...", "กำลังเชื่อมต่อ...")}
                </span>
              )}
              {status === "ready" && (
                <a
                  href={`${API_BASE_URL}/docs`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex min-w-[152px] shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 ring-1 ring-emerald-200 transition hover:bg-emerald-100"
                >
                  <Server className="h-3.5 w-3.5" />
                  {tr(lang, "API Ready • Docs", "API พร้อมใช้งาน • Docs")}
                </a>
              )}
              {status === "error" && (
                <span className="inline-flex min-w-[152px] shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-full bg-red-50 px-3 py-1 text-xs font-medium text-red-700 ring-1 ring-red-200">
                  {tr(lang, "Backend Offline", "เชื่อมต่อ API ไม่ได้")}
                </span>
              )}
            </div>
          </div>

          <nav className="mt-5 flex gap-1.5 overflow-x-auto">
            {(
              [
                {
                  id: "thai",
                  label: tr(lang, "🇹🇭 Thai Cards", "🇹🇭 การ์ดภาษาไทย"),
                  icon: Search,
                },
                {
                  id: "japan",
                  label: tr(lang, "🇯🇵 Japanese Cards", "🇯🇵 การ์ดภาษาญี่ปุ่น"),
                  icon: Search,
                },
                {
                  id: "english",
                  label: tr(lang, "🇺🇸 English Cards", "🇺🇸 การ์ดภาษาอังกฤษ"),
                  icon: Search,
                },
                {
                  id: "portfolio",
                  label: tr(lang, "My Portfolio", "ประเมินพอร์ตการ์ด"),
                  icon: Briefcase,
                },
                {
                  id: "insights",
                  label: tr(lang, "Overview & Data Sources", "ภาพรวมและแหล่งข้อมูล"),
                  icon: BarChart3,
                },
              ] as const
            ).map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                onClick={() => handleSelectTab(id)}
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
              {tr(
                lang,
                `Unable to connect to FastAPI Backend (${API_BASE_URL})`,
                `ไม่สามารถเชื่อมต่อ FastAPI Backend (${API_BASE_URL}) ได้`
              )}
            </p>
            <p className="mt-1 text-xs">{errMsg}</p>
            <p className="mt-2 font-mono text-xs text-red-800">
              {tr(lang, "Run locally:", "รันในเครื่อง:")} cd api &amp;&amp; uvicorn main:app --reload --port 8000
            </p>
          </div>
        )}

        {status === "loading" && !meta && (
          <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-200 bg-white py-20 shadow-sm">
            <Loader2 className="h-8 w-8 animate-spin text-amber-500" />
            <p className="mt-3 text-sm font-medium text-slate-700">
              {tr(
                lang,
                "Loading Pokémon card catalogs and market data...",
                "กำลังโหลดแคตตาล็อกการ์ดโปเกมอนและข้อมูลตลาด..."
              )}
            </p>
          </div>
        )}

        {meta && (
          <>
            {visitedTabs.has("thai") && (
              <div className={activeTab === "thai" ? "" : "hidden"}>
                <ThaiMarketTab isDark={isDark} usdToThb={meta.usd_to_thb} lang={lang} />
              </div>
            )}
            {visitedTabs.has("japan") && (
              <div className={activeTab === "japan" ? "" : "hidden"}>
                <JapanMarketTab isDark={isDark} usdToThb={meta.usd_to_thb} lang={lang} />
              </div>
            )}
            {visitedTabs.has("english") && (
              <div className={activeTab === "english" ? "" : "hidden"}>
                <CardForecasterTab meta={meta} isDark={isDark} lang={lang} />
              </div>
            )}
            {visitedTabs.has("portfolio") && (
              <div className={activeTab === "portfolio" ? "" : "hidden"}>
                <BatchCsvTab isDark={isDark} lang={lang} usdToThb={meta.usd_to_thb} />
              </div>
            )}
            {visitedTabs.has("insights") && (
              <div className={activeTab === "insights" ? "" : "hidden"}>
                <ModelInsightsTab meta={meta} isDark={isDark} lang={lang} />
              </div>
            )}
          </>
        )}
      </main>

      <footer className="mt-12 border-t border-slate-200 bg-white py-5 text-center text-xs text-slate-500">
        <div>
          {tr(
            lang,
            "Pokémon TCG Price Tracker & Forecaster (Thai • Japanese • English | THB & USD)",
            "ระบบเช็คและทำนายราคาการ์ดโปเกมอน (ไทย • ญี่ปุ่น • อังกฤษ | บาท & USD)"
          )}
        </div>
        <div className="mt-1">
          {tr(lang, "Data sources:", "แหล่งข้อมูล:")} CardStreet (TH), TCGCSV (JP &amp; EN),
          Frankfurter ECB FX, TickerMint &amp;{" "}
          <a
            href="https://github.com/nayelsdk/Quantitative_Portfolio_Pokemon_Card"
            target="_blank"
            rel="noreferrer"
            className="font-medium text-amber-700 underline hover:text-amber-800"
          >
            TCGplayer Open Dataset
          </a>{" "}
          •{" "}
          {tr(
            lang,
            "For educational purposes only — not financial advice.",
            "สร้างขึ้นเพื่อการศึกษาเท่านั้น — ไม่ใช่คำแนะนำการลงทุน"
          )}
        </div>
      </footer>
    </div>
  );
}
