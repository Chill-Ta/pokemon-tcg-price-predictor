export type UiLang = "en" | "th";

export function tr(lang: UiLang, en: string, th: string): string {
  return lang === "th" ? th : en;
}

export function formatHorizon(weeks: number, lang: UiLang): string {
  if (lang === "th") {
    if (weeks < 0.5) return "1 วัน";
    if (weeks < 1) return `${Math.max(1, Math.round(weeks * 7))} วัน`;
    if (weeks < 4) return `${Math.round(weeks)} สัปดาห์`;
    if (weeks === 4) return "1 เดือน";
    if (weeks === 13) return "3 เดือน";
    if (weeks === 26) return "6 เดือน";
    if (weeks === 39) return "9 เดือน";
    if (weeks % 52 === 0) return `${weeks / 52} ปี`;
    if (weeks > 52) {
      const yrs = Math.floor(weeks / 52);
      const mos = Math.round((weeks % 52) / 4.333);
      if (mos <= 0) return `${yrs} ปี`;
      if (mos >= 12) return `${yrs + 1} ปี`;
      return `${yrs} ปี ${mos} เดือน`;
    }
    if (weeks % 4 === 0) return `${weeks / 4} เดือน`;
    return `${Math.round(weeks)} สัปดาห์`;
  }
  if (weeks < 0.5) return "1 Day";
  if (weeks < 1) {
    const d = Math.max(1, Math.round(weeks * 7));
    return `${d} Day${d === 1 ? "" : "s"}`;
  }
  if (weeks < 4) {
    const w = Math.round(weeks);
    return `${w} Week${w === 1 ? "" : "s"}`;
  }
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
  return `${Math.round(weeks)} Weeks`;
}

export function formatHorizonPresetLabel(weeks: number, lang: UiLang): string {
  if (lang === "th") {
    if (weeks < 0.5) return "1 วัน";
    if (weeks === 1) return "1 สัปดาห์";
    if (weeks === 4) return "1 เดือน";
    if (weeks === 13) return "3 เดือน";
    if (weeks === 26) return "6 เดือน";
    if (weeks % 52 === 0) return `${weeks / 52} ปี`;
    return `${Math.round(weeks)} สัปดาห์`;
  }
  if (weeks < 0.5) return "1D";
  if (weeks === 1) return "1W";
  if (weeks === 4) return "1M";
  if (weeks === 13) return "3M";
  if (weeks === 26) return "6M";
  if (weeks % 52 === 0) return `${weeks / 52}Y`;
  return `${Math.round(weeks)}W`;
}

export function formatSignal(sig: string | undefined, lang: UiLang): string {
  if (sig === "Bullish" || sig === "แนวโน้มขึ้น") {
    return lang === "th" ? "มีแนวโน้มขึ้น" : "Upward Trend";
  }
  if (sig === "Bearish" || sig === "แนวโน้มลง") {
    return lang === "th" ? "มีแนวโน้มลง" : "Downward Trend";
  }
  if (sig === "Fair Value") {
    return lang === "th" ? "ราคาประเมิน" : "Fair Value";
  }
  return lang === "th" ? "ทรงตัว" : "Steady";
}

export function formatDriverLabel(label: string, lang: UiLang): string {
  const lower = label.toLowerCase();
  if (lang === "th") {
    if (lower.includes("fair market value")) return "ส่วนต่างจากราคาประเมินพื้นฐาน";
    if (lower.includes("japanese price parity")) return "สัดส่วนราคาเทียบตลาดญี่ปุ่น";
    if (lower.includes("set release")) return "กระแสความต้องการของชุดการ์ด";
    if (lower.includes("rarity")) return "ระดับความหายากของการ์ด";
    if (lower.includes("liquidity")) return "สภาพคล่องในตลาดไทย";
    if (lower.includes("age") || lower.includes("vintage")) return "อายุการ์ดและความหายากตามกาลเวลา";
    if (lower.includes("4-week") || lower.includes("4w")) return "แนวโน้มราคาช่วง 4 สัปดาห์";
    if (lower.includes("1-week") || lower.includes("1w")) return "แนวโน้มราคาช่วง 1 สัปดาห์";
    if (lower.includes("japanese market demand")) return "แรงซื้อในตลาดญี่ปุ่น";
    if (lower.includes("trading") || lower.includes("volume")) return "ความคึกคักและยอดซื้อขาย";
    if (lower.includes("volatility")) return "ความผันผวนของราคา";
    if (lower.includes("popularity")) return "ความนิยมของโปเกมอน";
    if (lower.includes("high")) return "ระยะห่างจากจุดสูงสุดเดิม";
    if (lower.includes("current price")) return "ระดับราคาปัจจุบัน";
    return label;
  }
  if (!/[\u0E00-\u0E7F]/.test(label)) return label;
  if (lower.includes("4w") || label.includes("4 สัปดาห์")) return "4-Week Price Momentum";
  if (lower.includes("1w") || label.includes("1 สัปดาห์")) return "1-Week Price Momentum";
  if (lower.includes("vol") || label.includes("ซื้อขาย") || label.includes("วอลุ่ม")) {
    return "Trading Activity & Volume Surge";
  }
  if (label.includes("ผันผวน") || lower.includes("volatility")) return "Price Volatility";
  if (label.includes("อายุ") || lower.includes("age")) return "Card Age & Vintage Factor";
  if (label.includes("หายาก") || lower.includes("rarity")) return "Card Rarity Tier";
  if (label.includes("นิยม") || lower.includes("popularity")) return "Pokémon Popularity";
  if (label.includes("จุดสูงสุด") || label.includes("สูงสุด")) return "Distance from Recent High";
  if (label.includes("โมเมนตัม") || label.includes("แนวโน้ม")) return "Recent Price Trend";
  if (label.includes("ราคา")) return "Current Price Level";
  return "Market Trend Factor";
}

export function formatScenarioAxisLabel(label: string, lang: UiLang): string {
  if (lang === "th") {
    if (label === "Today") return "วันนี้";
    const mM = label.match(/^(\d+)M$/);
    if (mM) return `${mM[1]} ด.`;
    const mY = label.match(/^Year\s*(\d+)$/);
    if (mY) return `ปีที่ ${mY[1]}`;
    return label;
  }
  if (label === "วันนี้") return "Today";
  const mMonth = label.match(/^(\d+)\s*ด\.?$/);
  if (mMonth) return `${mMonth[1]}M`;
  const mYear = label.match(/^ปีที่\s*(\d+)$/);
  if (mYear) return `Year ${mYear[1]}`;
  return label;
}
