"use client";

import React from "react";
import { Award, CalendarClock, Search } from "lucide-react";
import { formatHorizonPresetLabel, tr, type UiLang } from "@/lib/i18n";
import { HORIZON_PRESETS, ONE_DAY_WEEKS } from "@/lib/marketAnalytics";
import type { CardGrade } from "@/lib/types";

interface Props {
  lang: UiLang;
  catalogBadgeLabel: string;
  selectedSet: string;
  onChangeSet: (next: string) => void;
  sets: string[];
  formatSetLabel: (s: string) => string;
  selectedRarity: string;
  onChangeRarity: (next: string) => void;
  rarities: string[];
  usdToThb: number;
  horizonWeeks: number;
  horizonText: string;
  onSelectHorizon: (weeks: number) => void;
  grade: CardGrade;
  onChangeGrade: (g: CardGrade) => void;
  dataSourcePill: string;
}

export default function MarketControlBar({
  lang,
  catalogBadgeLabel,
  selectedSet,
  onChangeSet,
  sets,
  formatSetLabel,
  selectedRarity,
  onChangeRarity,
  rarities,
  usdToThb,
  horizonWeeks,
  horizonText,
  onSelectHorizon,
  grade,
  onChangeGrade,
  dataSourcePill,
}: Props) {
  return (
    <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white shadow-sm">
            <Search className="h-3.5 w-3.5" />
            {catalogBadgeLabel}
          </span>
          <select
            value={selectedSet}
            onChange={(e) => onChangeSet(e.target.value)}
            className="w-52 shrink-0 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-amber-500 focus:bg-white focus:outline-none"
          >
            <option value="">{tr(lang, "All Sets", "ทุกชุดการ์ด")}</option>
            {sets.map((s) => (
              <option key={s} value={s}>
                {formatSetLabel(s)}
              </option>
            ))}
          </select>
          <select
            value={selectedRarity}
            onChange={(e) => onChangeRarity(e.target.value)}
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
          <strong className="font-mono text-slate-800">1 USD = ฿{usdToThb}</strong>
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
                onClick={() => onSelectHorizon(preset.weeks)}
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
              onSelectHorizon(v === 0 ? ONE_DAY_WEEKS : v);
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
                onClick={() => onChangeGrade(gKey)}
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
          {dataSourcePill}
        </span>
      </div>
    </div>
  );
}
