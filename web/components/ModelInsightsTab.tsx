"use client";

import React, { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertCircle,
  Award,
  CheckCircle2,
  Cpu,
  Database,
  Globe2,
  Layers,
  ShieldAlert,
} from "lucide-react";
import { tr, type UiLang } from "@/lib/i18n";
import type { PokemonMetadata } from "@/lib/types";

interface Props {
  meta: PokemonMetadata;
  isDark?: boolean;
  lang?: UiLang;
}

const WALK_FORWARD_DATA = [
  { window: "Oct – Dec 2025", Thai: 9.7, Japanese: 16.0, English: 5.6 },
  { window: "Dec 2025 – Jan 2026", Thai: 11.4, Japanese: 9.8, English: 0.0 },
  { window: "Feb – Mar 2026", Thai: 10.0, Japanese: 0.5, English: 10.3 },
];

const FEATURE_IMPORTANCE_BY_MARKET: Record<
  "thai" | "japan",
  { en: string; th: string; importance_pct: number }[]
> = {
  thai: [
    { en: "Japan-to-Thai Price Ratio", th: "สัดส่วนราคาญี่ปุ่นเทียบไทย", importance_pct: 22.6 },
    { en: "Card Rarity Tier", th: "ระดับความหายากของการ์ด", importance_pct: 11.3 },
    { en: "Time Since Set Release", th: "ระยะเวลาหลังชุดการ์ดออก", importance_pct: 8.6 },
    { en: "Card Age (Years)", th: "อายุการ์ด (ปี)", importance_pct: 6.6 },
    { en: "30-Day Japan Momentum", th: "แนวโน้มราคาญี่ปุ่น 30 วัน", importance_pct: 6.4 },
    { en: "7-Day Japan Momentum", th: "แนวโน้มราคาญี่ปุ่น 7 วัน", importance_pct: 5.9 },
    { en: "Local vs. eBay Spread", th: "ส่วนต่างราคาไทยเทียบ eBay", importance_pct: 4.8 },
    { en: "JP-to-TH Release Lag", th: "ระยะห่างวันออกชุด JP → TH", importance_pct: 3.6 },
  ],
  japan: [
    { en: "14-Day Pokémon Index Trend", th: "ดัชนีตลาดโปเกมอน 14 วัน", importance_pct: 12.9 },
    { en: "Distance from Market Peak", th: "ระยะห่างจากจุดสูงสุดตลาด", importance_pct: 11.2 },
    { en: "Card Age (Years)", th: "อายุการ์ด (ปี)", importance_pct: 10.9 },
    { en: "USD/THB 90-Day Trend", th: "แนวโน้มค่าเงิน USD/THB 90 วัน", importance_pct: 7.3 },
    { en: "30-Day Pokémon Index Trend", th: "ดัชนีตลาดโปเกมอน 30 วัน", importance_pct: 7.1 },
    { en: "Distance from 90-Day High", th: "ระยะห่างจากราคาสูงสุด 90 วัน", importance_pct: 6.1 },
    { en: "Card Rarity Tier", th: "ระดับความหายากของการ์ด", importance_pct: 5.6 },
    { en: "4-Week Price Strength", th: "แรงส่งราคาช่วง 4 สัปดาห์", importance_pct: 4.2 },
  ],
};

function formatEnFeatureName(raw: string, lang: UiLang): string {
  const map: Record<string, { en: string; th: string }> = {
    price_lag_1w: { en: "Previous Week Price", th: "ราคาสัปดาห์ก่อนหน้า" },
    log_price: { en: "Current Price Level", th: "ระดับราคาปัจจุบัน" },
    log_price_t: { en: "Current Price Level", th: "ระดับราคาปัจจุบัน" },
    rarity_te: { en: "Card Rarity Tier", th: "ระดับความหายากของการ์ด" },
    rarity_encoded: { en: "Card Rarity Tier", th: "ระดับความหายากของการ์ด" },
    series_te: { en: "Card Series / Era", th: "ซีรีส์และยุคของการ์ด" },
    artist_te: { en: "Card Illustrator", th: "นักวาดภาพประกอบ" },
    vol_ma_4w_log: { en: "4-Week Average Volume", th: "ปริมาณซื้อขายเฉลี่ย 4 สัปดาห์" },
    vol_1w_log: { en: "Weekly Sales Volume", th: "ปริมาณซื้อขายรายสัปดาห์" },
    weekly_volume: { en: "Weekly Sales Volume", th: "ปริมาณซื้อขายรายสัปดาห์" },
    vol_surge_ratio: { en: "Trading Volume Surge", th: "ความคึกคักของยอดซื้อขาย" },
    volatility_8w: { en: "8-Week Price Swing", th: "ความผันผวนช่วง 8 สัปดาห์" },
    volatility_4w: { en: "4-Week Price Swing", th: "ความผันผวนช่วง 4 สัปดาห์" },
    return_8w: { en: "8-Week Price Momentum", th: "แนวโน้มราคา 8 สัปดาห์" },
    return_4w: { en: "4-Week Price Momentum", th: "แนวโน้มราคา 4 สัปดาห์" },
    return_1w: { en: "1-Week Price Momentum", th: "แนวโน้มราคา 1 สัปดาห์" },
    card_age_years: { en: "Card Age (Years)", th: "อายุการ์ด (ปี)" },
    popularity_rank_num: { en: "Pokémon Popularity", th: "ความนิยมของโปเกมอน" },
    dist_from_high: { en: "Distance from Recent High", th: "ระยะห่างจากจุดสูงสุดเดิม" },
    drawdown_12w: { en: "12-Week Pullback from High", th: "ระยะย่อตัวจากจุดสูงสุด 12 สัปดาห์" },
    ma_ratio_4w: { en: "Price vs. 4-Week Average", th: "ราคาเทียบค่าเฉลี่ย 4 สัปดาห์" },
    ma_ratio_12w: { en: "Price vs. 12-Week Average", th: "ราคาเทียบค่าเฉลี่ย 12 สัปดาห์" },
    rsi_4w: { en: "4-Week Price Strength", th: "แรงส่งราคาช่วง 4 สัปดาห์" },
  };
  if (map[raw]) return lang === "th" ? map[raw].th : map[raw].en;
  return raw.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function ModelInsightsTab({
  meta,
  isDark = false,
  lang = "en",
}: Props) {
  const gridColor = isDark ? "#1e293b" : "#e2e8f0";
  const [fiMarket, setFiMarket] = useState<"thai" | "japan" | "english">("thai");

  const marketComparison = [
    {
      market: tr(lang, "🇹🇭 Thai Cards (THB)", "🇹🇭 การ์ดภาษาไทย (THB)"),
      source: tr(lang, "CardStreet snapshot + JP trend", "ราคาตั้งขาย CardStreet + แนวโน้มญี่ปุ่น"),
      catalog: tr(lang, "10,251 source rows (5,000 in app)", "ข้อมูลต้นทาง 10,251 ใบ (เปิดค้นหา 5,000 ใบ)"),
      avgError: "3.5% – 4.2%",
      vsFlat: "+10.4%",
      rangeReliability: "72.4% – 82.4%",
      consistency: tr(lang, "3 / 3 periods", "3 / 3 ช่วงทดสอบ"),
      highlight: true,
    },
    {
      market: tr(lang, "🇯🇵 Japanese Cards (JPY / THB)", "🇯🇵 การ์ดภาษาญี่ปุ่น (JPY / THB)"),
      source: tr(lang, "TCGCSV 68-week archive", "ราคารายสัปดาห์ TCGCSV 68 สัปดาห์"),
      catalog: tr(lang, "454,197 rows + SM/Mega snapshot (5,000 in app)", "454,197 แถว + ชุด SM/Mega (เปิดค้นหา 5,000 ใบ)"),
      avgError: "2.6% – 4.0%",
      vsFlat: "+8.7%",
      rangeReliability: "78.5% – 82.6%*",
      consistency: tr(lang, "3 / 3 periods", "3 / 3 ช่วงทดสอบ"),
      highlight: false,
    },
    {
      market: tr(lang, "🇺🇸 English Cards (USD / THB)", "🇺🇸 การ์ดภาษาอังกฤษ (USD / THB)"),
      source: tr(lang, "TCGplayer 2024 + TCGCSV 2025–26", "TCGplayer 2024 + TCGCSV 2025–26"),
      catalog: tr(lang, "2024 + 2025–26 single cards (5,000 in app)", "การ์ดเดี่ยวปี 2024 + 2025–26 (เปิดค้นหา 5,000 ใบ)"),
      avgError: "3.8% – 5.2%",
      vsFlat: "+5.3%",
      rangeReliability: "70.2% – 83.9%",
      consistency: tr(lang, "2 / 3 periods", "2 / 3 ช่วงทดสอบ"),
      highlight: false,
    },
  ];

  const fiData =
    fiMarket === "english"
      ? meta.feature_importance_forecast.slice(0, 8).map((d) => ({
          feature: formatEnFeatureName(d.feature, lang),
          importance_pct: d.importance_pct,
        }))
      : FEATURE_IMPORTANCE_BY_MARKET[fiMarket].map((d) => ({
          feature: lang === "th" ? d.th : d.en,
          importance_pct: d.importance_pct,
        }));

  return (
    <div className="space-y-6">
      {/* Data Sources Grid */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Database className="h-5 w-5 text-amber-500" />
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                {tr(
                  lang,
                  "Data Sources & Coverage Years",
                  "แหล่งข้อมูลและช่วงปีที่ใช้ในระบบ"
                )}
              </h2>
              <p className="text-xs text-slate-500">
                {tr(
                  lang,
                  "Static price snapshots and weekly historical archives collected from public TCG datasets",
                  "ข้อมูลราคาตลาดและประวัติราคารายสัปดาห์ที่รวบรวมจากชุดข้อมูลสาธารณะ"
                )}
              </p>
            </div>
          </div>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700 ring-1 ring-slate-200">
            {tr(lang, "5 Public Data Sources", "ข้อมูลจาก 5 แหล่งสาธารณะ")}
          </span>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs font-bold text-slate-900">
                {tr(lang, "🇹🇭 Thai Market", "🇹🇭 ตลาดการ์ดไทย")}
              </div>
              <span className="rounded-full bg-amber-100 px-2 py-0.5 font-mono text-[10px] font-semibold text-amber-900">
                2019–2026
              </span>
            </div>
            <div className="mt-1 text-[11px] font-semibold text-amber-800">CardStreet Thailand</div>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
              {tr(
                lang,
                "Snapshot of 10,251 Thai cards across 73 sets (2019–2026; snapshot Dec 2026). 5,000 cards loaded in app (prioritizing higher-value and popular cards); historical line uses JP parity or market index.",
                "ข้อมูลราคาตั้งขายการ์ดไทย 10,251 ใบจาก 73 ชุด (ชุดปี 2019–2026 • ดึงข้อมูล ธ.ค. 2026) เปิดค้นหา 5,000 ใบ (เรียงคัดใบที่มีราคา/ความนิยมก่อน) โดยกราฟย้อนหลังอ้างอิงแนวโน้มตลาดญี่ปุ่นและดัชนีตลาด"
              )}
            </p>
          </div>

          <div className="rounded-xl border border-rose-200 bg-rose-50/40 p-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs font-bold text-slate-900">
                {tr(lang, "🇯🇵 Japanese Market", "🇯🇵 ตลาดการ์ดญี่ปุ่น")}
              </div>
              <span className="rounded-full bg-rose-100 px-2 py-0.5 font-mono text-[10px] font-semibold text-rose-900">
                2025–2026
              </span>
            </div>
            <div className="mt-1 text-[11px] font-semibold text-rose-800">TCGCSV (Category 85)</div>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
              {tr(
                lang,
                "454,197 weekly records (Jan 2025 – Apr 2026) plus Sun & Moon / Mega sets across 100 Japanese sets (2016–2026). 5,000 cards loaded in app (prioritizing higher-value and popular cards).",
                "ข้อมูลราคารายสัปดาห์ 454,197 แถว (ม.ค. 2025 – เม.ย. 2026) รวมกับชุด Sun & Moon และ Mega รวม 100 ชุด (ชุดปี 2016–2026) เปิดค้นหา 5,000 ใบ (เรียงคัดใบที่มีราคา/ความนิยมก่อน)"
              )}
            </p>
          </div>

          <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs font-bold text-slate-900">
                {tr(lang, "🇺🇸 English Market", "🇺🇸 ตลาดการ์ดอังกฤษ")}
              </div>
              <span className="rounded-full bg-indigo-100 px-2 py-0.5 font-mono text-[10px] font-semibold text-indigo-900">
                2024–2026
              </span>
            </div>
            <div className="mt-1 text-[11px] font-semibold text-indigo-800">
              TCGplayer • TCGCSV
            </div>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
              {tr(
                lang,
                `TCGplayer weekly data (2024: ${meta.eda.total_weekly_rows.toLocaleString()} rows) + TCGCSV archive (2025–2026) across 141 sets (1999–2025). 5,000 single cards loaded (sealed packs excluded).`,
                `ข้อมูลรายสัปดาห์ TCGplayer (ปี 2024: ${meta.eda.total_weekly_rows.toLocaleString()} แถว) และ TCGCSV (ปี 2025–2026) จาก 141 ชุด (ชุดปี 1999–2025) เปิดค้นหา 5,000 ใบ (คัดใบที่มีราคา/ความนิยมก่อน และตัดแพคซีลออกทั้งหมด)`
              )}
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs font-bold text-slate-900">
                {tr(lang, "💱 FX & Market Index", "💱 ค่าเงินและดัชนีตลาด")}
              </div>
              <span className="rounded-full bg-slate-200 px-2 py-0.5 font-mono text-[10px] font-semibold text-slate-800">
                2023–2026
              </span>
            </div>
            <div className="mt-1 text-[11px] font-semibold text-slate-700">
              Frankfurter ECB • TickerMint
            </div>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
              {tr(
                lang,
                "Daily THB/USD & THB/JPY rates (2023–2026: 1,454 days) and daily Pokémon market index (2024–2026: 1,024 days).",
                "อัตราแลกเปลี่ยนรายวัน THB/USD & THB/JPY (ปี 2023–2026: 1,454 วัน) และดัชนีตลาดโปเกมอนรายวัน (ปี 2024–2026: 1,024 วัน)"
              )}
            </p>
          </div>
        </div>

        <div className="mt-3 flex items-start gap-1.5 rounded-xl border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-950">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
          <span>
            {lang === "th" ? (
              <>
                <strong>ข้อจำกัดและคำเตือน:</strong> โมเดลฝึกจากข้อมูลราคารายสัปดาห์และคาดการณ์หลักที่ระยะ 4 สัปดาห์ ส่วนการแสดงผลระยะ 1–5 ปีเป็นการประมาณการต่อยอดจากแนวโน้มและความผันผวนในอดีต ราคาการ์ดจริงอาจเปลี่ยนแรงจากข่าว Reprint หรือกระแสตลาด ระบบนี้ทำขึ้นเพื่อการศึกษาเท่านั้น <strong>ไม่ใช่คำแนะนำการลงทุน</strong>
              </>
            ) : (
              <>
                <strong>Limitations &amp; Disclaimer:</strong> The underlying models are trained for 4-week forecasts; longer horizons (up to 5 years) are statistical extrapolations based on historical drift and volatility. Real card prices can shift sharply on reprints or hype. For educational use only — <strong>not financial advice</strong>.
              </>
            )}
          </span>
        </div>
      </div>

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">
            {tr(lang, "Cards in App Catalog", "จำนวนการ์ดในระบบ")}
          </div>
          <div className="mt-1 text-2xl font-bold text-slate-900">15,000</div>
          <div className="mt-0.5 text-xs text-slate-500">
            {tr(lang, "5,000 TH • 5,000 JP • 5,000 EN", "ไทย 5,000 • ญี่ปุ่น 5,000 • อังกฤษ 5,000")}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">
            {tr(lang, "🇹🇭 Thai 4W Test Score", "🇹🇭 ผลทดสอบตลาดไทย (4 สัปดาห์)")}
          </div>
          <div className="mt-1 text-2xl font-bold text-emerald-600">+10.4%</div>
          <div className="mt-0.5 text-xs text-slate-500">
            {tr(lang, "vs. flat-price baseline (avg of 3 tests)", "เทียบฐานราคาคงเดิม (เฉลี่ย 3 ช่วง)")}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">
            {tr(lang, "🇯🇵 Japan 4W Test Score", "🇯🇵 ผลทดสอบตลาดญี่ปุ่น (4 สัปดาห์)")}
          </div>
          <div className="mt-1 text-2xl font-bold text-emerald-600">+8.7%</div>
          <div className="mt-0.5 text-xs text-slate-500">
            {tr(lang, "vs. flat-price baseline (avg of 3 tests)", "เทียบฐานราคาคงเดิม (เฉลี่ย 3 ช่วง)")}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">
            {tr(lang, "🇺🇸 English 4W Test Score", "🇺🇸 ผลทดสอบตลาดอังกฤษ (4 สัปดาห์)")}
          </div>
          <div className="mt-1 text-2xl font-bold text-amber-600">+5.3%</div>
          <div className="mt-0.5 text-xs text-slate-500">
            {tr(lang, "vs. flat-price baseline (avg of 3 tests)", "เทียบฐานราคาคงเดิม (เฉลี่ย 3 ช่วง)")}
          </div>
        </div>
      </div>

      {/* 3-Market Backtest Table */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-center gap-2">
          <Award className="h-5 w-5 text-amber-500" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              {tr(
                lang,
                "4-Week Backtest Results (3 Separate Time Windows)",
                "ผลทดสอบย้อนหลังระยะ 4 สัปดาห์ (แยกทดสอบ 3 ช่วงเวลา)"
              )}
            </h3>
            <p className="text-xs text-slate-500">
              {tr(
                lang,
                "Split chronologically with a 4-week gap between training and test periods to avoid data leakage.",
                "แบ่งข้อมูลฝึกสอนกับข้อมูลทดสอบตามเวลาจริง โดยเว้นช่องว่าง 4 สัปดาห์เพื่อไม่ให้ข้อมูลทับซ้อนกัน"
              )}
            </p>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="py-2.5 pr-4 font-medium">{tr(lang, "Market", "ตลาด")}</th>
                <th className="py-2.5 pr-4 font-medium">{tr(lang, "Training Data", "ข้อมูลที่ใช้")}</th>
                <th className="py-2.5 pr-4 text-right font-medium">
                  {tr(lang, "Median 4W Error", "คลาดเคลื่อนมัธยฐาน (4 สัปดาห์)")}
                </th>
                <th className="py-2.5 pr-4 text-right font-medium">
                  {tr(lang, "vs. Flat Baseline", "เทียบฐานราคาคงเดิม")}
                </th>
                <th className="py-2.5 pr-4 text-right font-medium">
                  {tr(lang, "80% Range Coverage", "ราคาจริงอยู่ในกรอบ (เป้า 80%)")}
                </th>
                <th className="py-2.5 text-right font-medium">
                  {tr(lang, "Above Baseline", "ช่วงที่สูงกว่าฐาน")}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {marketComparison.map((row) => (
                <tr key={row.market} className={row.highlight ? "bg-emerald-50/50 font-medium" : ""}>
                  <td className="py-2.5 pr-4 font-semibold text-slate-900">{row.market}</td>
                  <td className="py-2.5 pr-4 text-slate-600">
                    <div>{row.source}</div>
                    <div className="text-[11px] text-slate-400">{row.catalog}</div>
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono font-semibold text-slate-800">
                    {row.avgError}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono font-bold text-emerald-600">
                    {row.vsFlat}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-slate-700">
                    {row.rangeReliability}
                  </td>
                  <td className="py-2.5 text-right font-semibold text-slate-800">
                    {row.consistency}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-[11px] text-slate-400">
            {tr(
              lang,
              "* Note: In Feb–Mar 2026, Japanese market volatility increased and interval coverage fell to 58.6%. Thai 4-week backtest uses JP/EN weekly movements mapped to Thai cards because long-term Thai weekly history is not publicly archived.",
              "* หมายเหตุ: ช่วง ก.พ.–มี.ค. 2026 ตลาดญี่ปุ่นผันผวนสูงทำให้กรอบราคาครอบคลุมลดเหลือ 58.6% และผลทดสอบ 4 สัปดาห์ของตลาดไทยใช้การเทียบเคลื่อนไหวจากตลาดญี่ปุ่น/อังกฤษร่วมด้วย เนื่องจากยังไม่มีฐานข้อมูลราคาย้อนหลังรายสัปดาห์ของไทยเปิดเผยสาธารณะ"
            )}
          </p>
        </div>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900">
              {tr(
                lang,
                "Top Factors Used by Each Model (%)",
                "ปัจจัยที่โมเดลให้น้ำหนักมากที่สุด (%)"
              )}
            </h3>
            <div className="flex rounded-lg bg-slate-100 p-0.5 text-xs">
              {(
                [
                  ["thai", tr(lang, "🇹🇭 Thai", "🇹🇭 ไทย")],
                  ["japan", tr(lang, "🇯🇵 Japan", "🇯🇵 ญี่ปุ่น")],
                  ["english", tr(lang, "🇺🇸 English", "🇺🇸 อังกฤษ")],
                ] as const
              ).map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setFiMarket(k)}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${
                    fiMarket === k ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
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
                  width={170}
                  tick={{ fontSize: 11, fill: isDark ? "#cbd5e1" : "#334155" }}
                />
                <Tooltip
                  formatter={(v: number) => [
                    `${v}%`,
                    tr(lang, "Weight Share", "สัดส่วนน้ำหนัก"),
                  ]}
                />
                <Bar
                  dataKey="importance_pct"
                  fill={fiMarket === "thai" ? "#d97706" : fiMarket === "japan" ? "#e11d48" : "#4f46e5"}
                  radius={[0, 4, 4, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-3">
            <h3 className="text-sm font-semibold text-slate-900">
              {tr(
                lang,
                "Test Score vs. Flat-Price Baseline by Period (%)",
                "ผลต่างคะแนนเทียบฐานราคาคงเดิมในแต่ละช่วงทดสอบ (%)"
              )}
            </h3>
            <p className="text-xs text-slate-500">
              {tr(
                lang,
                "Evaluated on 3 separate 8-week test windows (0% = same as assuming price stays flat)",
                "วัดผลบน 3 ช่วงทดสอบ ช่วงละ 8 สัปดาห์ (0% = เท่ากับเดาว่าราคาไม่เปลี่ยนแปลง)"
              )}
            </p>
          </div>
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={WALK_FORWARD_DATA} margin={{ top: 5, right: 16, left: 0, bottom: 5 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                <XAxis dataKey="window" tick={{ fontSize: 11 }} />
                <YAxis unit="%" tick={{ fontSize: 11 }} />
                <Tooltip
                  formatter={(v: number, name: string) => [
                    `+${v}%`,
                    lang === "th" ? `ตลาด${name}` : `${name} Market`,
                  ]}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Thai" name={tr(lang, "Thai", "ไทย")} fill="#d97706" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Japanese" name={tr(lang, "Japanese", "ญี่ปุ่น")} fill="#e11d48" radius={[4, 4, 0, 0]} />
                <Bar dataKey="English" name={tr(lang, "English", "อังกฤษ")} fill="#4f46e5" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* How It Works (Factual) */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <ShieldAlert className="h-5 w-5 text-amber-500" />
          <h4 className="mt-2.5 text-sm font-semibold text-slate-900">
            {tr(lang, "Time-Ordered Validation", "การแบ่งข้อมูลทดสอบตามเวลา")}
          </h4>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            {tr(
              lang,
              "Training and test splits are separated by date with a 4-week gap, and raw FX rate levels are excluded so the model uses only short-term changes instead of memorizing dates.",
              "แยกช่วงฝึกสอนและช่วงทดสอบตามลำดับเวลาโดยเว้นระยะ 4 สัปดาห์ และใช้เฉพาะอัตราเปลี่ยนแปลงค่าเงินแทนระดับค่าเงินดิบเพื่อลดการจำวันที่"
            )}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <Globe2 className="h-5 w-5 text-emerald-600" />
          <h4 className="mt-2.5 text-sm font-semibold text-slate-900">
            {tr(lang, "Japanese Price Reference (JP → TH)", "การอ้างอิงราคาญี่ปุ่นช่วยตลาดไทย")}
          </h4>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            {tr(
              lang,
              "Because Thai sets release after Japan and have thinner trading data, the Thai model uses the Japanese counterpart price, set release lag, and rarity tier as reference features.",
              "เนื่องจากชุดการ์ดไทยออกหลังญี่ปุ่นและมีประวัติซื้อขายน้อยกว่า โมเดลฝั่งไทยจึงนำราคาใบเดียวกันในญี่ปุ่น ระยะห่างวันออกชุด และความหายากมาใช้ประกอบการประเมิน"
            )}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <Layers className="h-5 w-5 text-indigo-600" />
          <h4 className="mt-2.5 text-sm font-semibold text-slate-900">
            {tr(lang, "Grading Cost Estimate (THB)", "การประมาณต้นทุนส่งเกรดจากไทย")}
          </h4>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            {tr(
              lang,
              "PSA vs. CGC comparisons estimate net profit using typical Thai middleman fees, round-trip shipping/insurance, a 15% customs/VAT risk assumption, and platform fees (Facebook, Shopee/Lazada, eBay).",
              "ตาราง PSA vs. CGC คำนวณจากค่าบริการตัวแทนส่งเกรด ค่าส่งไป-กลับและประกัน สมมติฐานความเสี่ยงภาษี 15% และค่าธรรมเนียมขายตามแต่ละช่องทาง (Facebook, Shopee/Lazada, eBay)"
            )}
          </p>
        </div>
      </div>

      {/* Capabilities Footer (Factual, matches current app features) */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2">
          <Cpu className="h-4 w-4 text-amber-500" />
          <h4 className="text-sm font-semibold text-slate-900">
            {tr(lang, "What This App Includes", "ฟังก์ชันที่มีในเว็บนี้")}
          </h4>
        </div>
        <div className="mt-3 grid grid-cols-1 gap-2.5 text-xs text-slate-600 sm:grid-cols-2">
          {(lang === "th"
            ? [
                "ค้นหาและดูราคาการ์ดแยก 3 ตลาด: ไทย (5,000 ใบ), ญี่ปุ่น (5,000 ใบ) และอังกฤษ (5,000 ใบ) รวม 15,000 ใบ เรียงคัดจากมูลค่า ความหายาก และความนิยมเป็นหลัก",
                "ใช้โมเดล Quantile Regression (LightGBM + CQR และผสม Ridge ในตลาดญี่ปุ่น) ประมาณช่วงราคาต่ำสุด–ค่ากลาง–สูงสุด ตั้งแต่ 1 วัน ถึง 5 ปี",
                "สลับดูราคาประมาณการตามเกรด (การ์ดดิบ, PSA 9, PSA 10) และคลิกที่รูปการ์ดเพื่อซูมดูรายละเอียด",
                "คำนวณประมาณการกำไร-ขาดทุนการส่งเกรด PSA vs. CGC จากไทย พร้อมแสดงโอกาสได้เกรด 10 ขั้นต่ำที่คุ้มทุน",
                "จัดพอร์ตการ์ดเองจากทั้ง 3 ตลาด เลือกเกรด/จำนวน เก็บไว้ในเบราว์เซอร์ (localStorage) และส่งออกเป็น CSV ได้",
                "รองรับการสลับภาษาไทย/อังกฤษ และโหมดสว่าง/โหมดมืดทั้งหน้าเว็บ",
              ]
            : [
                "Search 15,000 cards across 3 markets: Thai (5,000), Japanese (5,000), and English (5,000), prioritizing market value, chase rarity, and popularity",
                "Uses Quantile Regression (LightGBM + CQR, plus Ridge hybrid for JP) to estimate Low / Base / High price ranges from 1 day to 5 years",
                "Switch between Raw, PSA 9, and PSA 10 price estimates and click any card image to view it zoomed in",
                "Calculate estimated PSA vs. CGC grading costs and breakeven Gem-10 rate for submissions from Thailand",
                "Build a custom multi-market portfolio with grade and quantity controls (saved in browser localStorage) and export to CSV",
                "English / Thai interface toggle and Light / Dark theme support",
              ]
          ).map((item) => (
            <div key={item} className="flex items-start gap-2">
              <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" />
              <span>{item}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
