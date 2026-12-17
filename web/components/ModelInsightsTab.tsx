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
          <strong>แหล่งที่มาของข้อมูล (Open-Source Data Attribution):</strong>{" "}
          เทรนจากข้อมูลราคาซื้อขายและวอลุ่มจริงรายสัปดาห์จาก <strong>TCGplayer</strong> จำนวน{" "}
          <strong>{meta.eda.total_weekly_rows.toLocaleString()} แถว</strong> (ครอบคลุม{" "}
          {meta.eda.unique_cards.toLocaleString()} การ์ด Pokémon) ผ่านชุดข้อมูลสาธารณะ{" "}
          <a
            href="https://github.com/nayelsdk/Quantitative_Portfolio_Pokemon_Card"
            target="_blank"
            rel="noreferrer"
            className="font-semibold underline hover:text-amber-700"
          >
            Quantitative_Portfolio_Pokemon_Card (GitHub / TCGplayer &amp; Pokémon TCG API)
          </a>{" "}
          พร้อมรูปการ์ดความละเอียดสูงจาก{" "}
          <a
            href="https://pokemontcg.io/"
            target="_blank"
            rel="noreferrer"
            className="underline hover:text-amber-700"
          >
            Pokémon TCG API
          </a>
        </div>
        <div className="mt-1.5 flex items-start gap-1.5 text-amber-900">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            <strong>ข้อจำกัดและคำเตือน (Disclaimer):</strong>{" "}
            ตลาดการ์ดสะสมมีความผันผวนสูงและได้รับผลกระทบจากข่าวช็อกนอกข้อมูล (เช่น การ Reprint,
            กระแสโซเชียล หรือ Meta การแข่งขัน) ระบบนี้สร้างขึ้นเพื่อการศึกษาด้าน Time-Series ML
            และ Quantitative Finance เท่านั้น <strong>ไม่ใช่คำแนะนำการลงทุน</strong>
          </span>
        </div>
      </div>

      {/* KPIs */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">ข้อมูลราคารายสัปดาห์จริง</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">
            {meta.eda.total_weekly_rows.toLocaleString()}
          </div>
          <div className="mt-0.5 text-xs text-slate-400">
            {meta.eda.unique_cards.toLocaleString()} การ์ด (TCGplayer)
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">ความคลาดเคลื่อนเฉลี่ย</div>
          <div className="mt-1 text-2xl font-bold text-emerald-600">
            {meta.benchmarks[0]?.mape_pct}%
          </div>
          <div className="mt-0.5 text-xs text-emerald-700">
            แม่นยำกว่าการเดาว่าราคาคงเดิม
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">ความแม่นยำทายแนวโน้มขึ้น</div>
          <div className="mt-1 text-2xl font-bold text-amber-600">
            {(meta.bullish_classifier_metrics.roc_auc * 100).toFixed(1)}%
          </div>
          <div className="mt-0.5 text-xs text-slate-400">
            คะแนนแยกแยะการ์ดขาขึ้น (ROC-AUC)
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">ความแม่นยำของช่วงราคาที่คาด</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">
            {meta.quantile_coverage_pct}%
          </div>
          <div className="mt-0.5 text-xs text-slate-400">ราคาจริงตกในกรอบ (เป้าหมาย 80%)</div>
        </div>
      </div>

      {/* Benchmark Table */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-center gap-2">
          <Award className="h-5 w-5 text-amber-500" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              เปรียบเทียบความแม่นยำบนข้อมูลทดสอบจริง
            </h3>
            <p className="text-xs text-slate-500">
              แยกข้อมูลฝึกสอนกับข้อมูลทดสอบตามเวลาจริง โดยเว้นระยะห่าง 4 สัปดาห์เพื่อไม่ให้โมเดลแอบเห็นราคาอนาคต
            </p>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="py-2.5 pr-4 font-medium">วิธีคำนวณ / โมเดล</th>
                <th className="py-2.5 pr-4 text-right font-medium">ค่าความคลาดเคลื่อน (Log)</th>
                <th className="py-2.5 pr-4 text-right font-medium">คลาดเคลื่อนเฉลี่ย ($ / ฿)</th>
                <th className="py-2.5 pr-4 text-right font-medium">คลาดเคลื่อน (%)</th>
                <th className="py-2.5 font-medium">คำอธิบาย</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {meta.benchmarks.map((b, i) => (
                <tr key={b.model} className={i === 0 ? "bg-emerald-50/50 font-medium" : ""}>
                  <td className="py-2.5 pr-4 text-slate-900">
                    {i === 0 && (
                      <span className="mr-1.5 inline-block rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                        ดีที่สุด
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
                  <td className="py-2.5 text-slate-600">{b.notes}</td>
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
              ปัจจัยที่มีผลต่อการคำนวณราคามากที่สุด (%)
            </h3>
            <div className="flex rounded-lg bg-slate-100 p-0.5 text-xs">
              {(
                [
                  ["forecast", "แนวโน้มราคา"],
                  ["bullish", "โอกาสขาขึ้น"],
                  ["fair_value", "ราคาประเมินพื้นฐาน"],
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
                <Tooltip formatter={(v: number) => [`${v}%`, "สัดส่วน Gain"]} />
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
            แนวโน้มราคาเฉลี่ยตลาดการ์ด Pokémon รายสัปดาห์ (THB)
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
                    "ราคาเฉลี่ยตลาด",
                  ]}
                />
                <Line
                  type="monotone"
                  dataKey="avg_price_thb"
                  name="ราคาเฉลี่ยตลาด (บาท)"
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
            ทดสอบกับอนาคตจริง (ไม่แอบดูคำตอบ)
          </h4>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            แบ่งข้อมูลฝึกสอนกับข้อมูลทดสอบตามเวลาจริง และเว้นระยะห่าง 4 สัปดาห์
            เพื่อให้มั่นใจว่าผลความแม่นยำที่เห็นไม่ได้เกิดจากการแอบเห็นข้อมูลล่วงหน้า
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <Layers className="h-5 w-5 text-emerald-600" />
          <h4 className="mt-2.5 text-sm font-semibold text-slate-900">
            ดูทั้งสถิติราคา + คุณสมบัติของการ์ด
          </h4>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            วิเคราะห์ร่วมกันทั้งความผันผวน ยอดซื้อขาย และจุดสูงสุดเดิม คู่กับคุณสมบัติการ์ด
            เช่น อายุการ์ด ความหายาก นักวาด และความนิยมของโปเกมอน
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <Cpu className="h-5 w-5 text-indigo-600" />
          <h4 className="mt-2.5 text-sm font-semibold text-slate-900">
            อัปเดตราคาตลาด + แสดงทั้งดอลลาร์และบาท
          </h4>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            รองรับการอัปเดตราคาการ์ดล่าสุดรายวันจาก TCGCSV และไฟล์ประวัติราคา PSA 9 / PSA 10
            จาก PriceCharting พร้อมแปลงเป็นเงินบาทให้ดูง่ายทุกหน้า
          </p>
        </div>
      </div>

      <div className="rounded-2xl border border-slate-200 bg-slate-900 p-5 text-white shadow-sm">
        <h4 className="text-sm font-semibold">สรุปความสามารถหลักของระบบ</h4>
        <div className="mt-3 grid grid-cols-1 gap-2.5 text-xs text-slate-300 sm:grid-cols-2">
          {[
            "คาดการณ์แนวโน้มราคาได้ตั้งแต่ 1 สัปดาห์ สูงสุดถึง 5 ปีข้างหน้า",
            "แสดงช่วงราคาต่ำสุด–สูงสุดที่เป็นไปได้ (ครอบคลุมราคาจริง 76.4% จากเป้า 80%)",
            "ประเมินโอกาสที่ราคาจะปรับขึ้นเกิน 5% เพื่อช่วยคัดกรองการ์ดน่าสนใจ",
            "รองรับทั้งการค้นหาการ์ดทีละใบ และการอัปโหลดไฟล์ CSV เพื่อประเมินพอร์ตทั้งชุด",
            "แสดงราคาคู่ทั้ง USD ($) ตามตลาดต่างประเทศ และเงินบาทไทย (฿) ครบทุกหน้า",
            "รองรับราคาการ์ดดิบ (อัปเดตรายวันจาก TCGCSV) และเกรด PSA 9 / PSA 10",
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
