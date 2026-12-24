"use client";

import React, { useMemo, useState } from "react";
import { Award, CheckCircle2 } from "lucide-react";
import { fmtThb, fmtUsd } from "@/lib/apiClient";
import { tr, type UiLang } from "@/lib/i18n";
import { computeGradingRoiOptions } from "@/lib/marketAnalytics";

interface Props {
  market: "th" | "jp" | "en";
  rawPriceThb: number;
  expectedReturn4wPct: number;
  psa9ThbOverride?: number;
  psa10ThbOverride?: number;
  usdToThb: number;
  lang: UiLang;
}

const PLATFORM_EN: Record<string, string> = {
  facebook_local: "Facebook / Local Meetup",
  shopee_lazada: "Shopee / Lazada",
  ebay_intl: "eBay International",
};

export default function GradingRoiCard({
  market,
  rawPriceThb,
  expectedReturn4wPct,
  psa9ThbOverride,
  psa10ThbOverride,
  usdToThb,
  lang,
}: Props) {
  // Realistic Gem-10 presets calibrated per market print quality
  const presets =
    market === "th"
      ? {
          clean: 50,
          tough: 34,
          cleanLabelEn: "Clean NM (~50% Gem 10)",
          cleanLabelTh: "การ์ดสวยคม (~50% ได้ 10)",
          toughLabelEn: "Tough to Grade (~34% Gem 10)",
          toughLabelTh: "การ์ดเกรดยาก (~34% ได้ 10)",
        }
      : market === "jp"
        ? {
            clean: 70,
            tough: 48,
            cleanLabelEn: "Clean NM (~70% Gem 10)",
            cleanLabelTh: "การ์ดญี่ปุ่นสวยคม (~70% ได้ 10)",
            toughLabelEn: "Tough / Older (~48% Gem 10)",
            toughLabelTh: "การ์ดเกรดยาก / รุ่นเก่า (~48% ได้ 10)",
          }
        : {
            clean: 45,
            tough: 28,
            cleanLabelEn: "Clean NM (~45% Gem 10)",
            cleanLabelTh: "การ์ดอังกฤษสวยคม (~45% ได้ 10)",
            toughLabelEn: "Tough / Vintage (~28% Gem 10)",
            toughLabelTh: "การ์ดเกรดยาก / วินเทจ (~28% ได้ 10)",
          };

  const [gem10Prob, setGem10Prob] = useState<number>(presets.clean);

  const options = useMemo(
    () =>
      computeGradingRoiOptions({
        market,
        rawPriceThb,
        expectedReturn4wPct,
        gem10ProbPct: gem10Prob,
        psa9ThbOverride,
        psa10ThbOverride,
      }),
    [market, rawPriceThb, expectedReturn4wPct, gem10Prob, psa9ThbOverride, psa10ThbOverride]
  );

  const best = options[0] ?? null;

  const formatPlatform = (key: string, fallbackTh: string) =>
    lang === "th" ? fallbackTh : PLATFORM_EN[key] || fallbackTh;

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <Award className="h-4 w-4 text-amber-500" />
            {tr(
              lang,
              "Grading Profitability (PSA vs. CGC) — Full Thailand Cost Breakdown",
              "คำนวณความคุ้มค่าส่งเกรด (PSA vs. CGC) — รวมค่าใช้จ่ายจริงในไทย"
            )}
          </h4>
          <p className="mt-0.5 text-xs text-slate-500">
            {tr(
              lang,
              "Includes Thai middleman grading fees, round-trip shipping & insurance, customs/VAT risk, and selling fees",
              "รวมค่าบริการตัวแทนส่งเกรด ค่าส่งไป-กลับและประกัน ความเสี่ยงภาษีนำเข้า และค่าธรรมเนียมแพลตฟอร์มขาย"
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setGem10Prob(presets.clean)}
            className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
              gem10Prob === presets.clean
                ? "bg-slate-900 text-white"
                : "bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
          >
            {lang === "th" ? presets.cleanLabelTh : presets.cleanLabelEn}
          </button>
          <button
            type="button"
            onClick={() => setGem10Prob(presets.tough)}
            className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
              gem10Prob === presets.tough
                ? "bg-slate-900 text-white"
                : "bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
          >
            {lang === "th" ? presets.toughLabelTh : presets.toughLabelEn}
          </button>
        </div>
      </div>

      {best && (
        <div
          className={`mt-3 flex items-center gap-2 rounded-xl px-3.5 py-2.5 text-xs font-medium ${
            best.is_worth_grading
              ? "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200"
              : "bg-rose-50 text-rose-800 ring-1 ring-rose-200"
          }`}
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {best.is_worth_grading ? (
            lang === "th" ? (
              <span>
                <b>คุ้มค่าส่งเกรด:</b> ทางเลือกดีที่สุดคือ <b>{best.company}</b> ขายผ่าน{" "}
                <b>{formatPlatform(best.exit_platform, best.exit_platform_th)}</b> คาดกำไรสุทธิ{" "}
                <b>+{fmtThb(best.expected_profit_thb)}</b> ({best.expected_roi_pct >= 0 ? "+" : ""}
                {best.expected_roi_pct}%)
              </span>
            ) : (
              <span>
                <b>Worth Grading:</b> Best option is <b>{best.company}</b> sold via{" "}
                <b>{formatPlatform(best.exit_platform, best.exit_platform_th)}</b> with estimated
                net profit of <b>+{fmtThb(best.expected_profit_thb)}</b> (
                {fmtUsd(best.expected_profit_thb / usdToThb)} •{" "}
                {best.expected_roi_pct >= 0 ? "+" : ""}
                {best.expected_roi_pct}%)
              </span>
            )
          ) : lang === "th" ? (
            <span>
              <b>เก็บเป็นการ์ดดิบคุ้มกว่า:</b> ค่าส่งเกรดและค่าขนส่งรวมสูงกว่าส่วนต่างราคาเกรดที่คาดว่าจะได้
            </span>
          ) : (
            <span>
              <b>Better Kept Raw:</b> Total grading and shipping costs outweigh the expected graded
              upside at this price point.
            </span>
          )}
        </div>
      )}

      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-200 text-slate-500">
              <th className="py-2 pr-3 font-semibold">
                {tr(lang, "Grader / Sales Channel", "สถาบันเกรด / ช่องทางขาย")}
              </th>
              <th className="px-2 py-2 text-right font-semibold">
                {tr(lang, "Total Cost", "ต้นทุนรวม")}
              </th>
              <th className="px-2 py-2 text-right font-semibold">
                {tr(lang, "Net if Grade 10", "รับสุทธิถ้าได้ 10")}
              </th>
              <th className="px-2 py-2 text-right font-semibold">
                {tr(lang, "Est. Net Profit", "กำไรสุทธิที่คาด")}
              </th>
              <th className="px-2 py-2 text-right font-semibold">
                {tr(lang, "Min Gem-10 %", "โอกาสได้ 10 ขั้นต่ำ")}
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {options.map((opt) => (
              <tr key={`${opt.company}-${opt.exit_platform}`} className="hover:bg-slate-50">
                <td className="py-2.5 pr-3">
                  <span className="font-bold text-slate-900">{opt.company}</span>
                  <span className="ml-1.5 text-slate-600">
                    {formatPlatform(opt.exit_platform, opt.exit_platform_th)}
                  </span>
                  <div className="text-[10px] text-slate-400">
                    {lang === "th"
                      ? `รอเกรด ~${opt.turnaround_weeks} สัปดาห์ • ค่าเกรด+ขนส่ง ${fmtThb(opt.grading_overhead_thb)}`
                      : `~${opt.turnaround_weeks}w turnaround • Fees & shipping ${fmtThb(opt.grading_overhead_thb)}`}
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
                    ? tr(lang, "Not worth", "ไม่คุ้ม")
                    : `${opt.breakeven_gem10_pct}%`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
