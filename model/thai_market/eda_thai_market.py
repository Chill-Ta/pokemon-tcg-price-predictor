"""
Comprehensive Exploratory Data Analysis (EDA) for the Thai Pokémon TCG Dataset.

Analyzes:
  1. Coverage, missingness, and spread quality (`low == high` check)
  2. Price distribution, heavy-tail skewness (THB vs log-THB), and price tiers
  3. Era / Series / Card Age & Rarity pricing hierarchy
  4. Cross-market TH vs JP matching, empirical TH/JP ratios, EN-mapping bias detection, and release lag
  5. Historical FX volatility (`THB/USD`, `THB/JPY`) vs hardcoded 34.5 assumption

Saves structured summary to `ml/data/thai_market/eda_summary.json`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data" / "thai_market"


# Map Thai combined/localized set codes -> JP counterpart set code(s)
TH_TO_JP_SET_MAP: Dict[str, List[str]] = {
    "ma1": ["m1l", "m1s"],
    "ma2": ["m2"],
    "ma3": ["m2a"],
    "ma6": ["m6a"],
    "sv8a": ["sv8a"],
    "sv8s": ["sv8"],
    "sv7s": ["sv7", "sv7a"],
    "sv9s": ["sv9", "sv9a"],
    "sv10s": ["sv10"],
    "sv6": ["sv6", "sv6a"],
    "sv5a": ["sv5a"],
    "sv4a": ["sv4a"],
    "sv3a": ["sv3a"],
    "sv3": ["sv3"],
    "sv2a": ["sv2a"],
    "sv1a": ["sv1a"],
    "s12a": ["s12a"],
    "s12": ["s12"],
    "s11a": ["s11a"],
    "s11": ["s11"],
    "s10b": ["s10b"],
    "s10a": ["s10a"],
    "s10d": ["s10d"],
    "s10p": ["s10p"],
    "s9a": ["s9a"],
    "s9": ["s9"],
    "s8b": ["s8b"],
}


def _norm_num(val: object) -> str:
    s = str(val or "").split("/")[0].strip().lower()
    s = re.sub(r"[^a-z0-9]", "", s)
    return str(int(s)) if s.isdigit() else s


def _norm_name(val: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(val or "").lower()).strip()


def run_eda() -> dict:
    th = pd.read_csv(DATA_DIR / "thai_cards_clean.csv")
    sets = pd.read_csv(DATA_DIR / "thai_sets_summary.csv")
    jp = pd.read_csv(DATA_DIR / "jp_tcgcsv_prices.csv")
    fx = pd.read_csv(DATA_DIR / "fx_daily.csv")

    th["release_dt"] = pd.to_datetime(th["release_date"], errors="coerce")
    snap_dt = pd.to_datetime(th["snapshot_date"].iloc[0])
    th["card_age_years"] = ((snap_dt - th["release_dt"]).dt.days / 365.25).clip(lower=0.0)
    th["log_price_thb"] = np.log(th["market_price_thb"])

    # 1. Price Distribution & Skewness
    p = th["market_price_thb"]
    lp = th["log_price_thb"]
    dist = {
        "n_cards": int(len(th)),
        "n_sets_kept": int(th["set_id"].nunique()),
        "n_sets_dropped": int((sets["status"] == "DROPPED").sum()),
        "mean_thb": round(float(p.mean()), 2),
        "std_thb": round(float(p.std()), 2),
        "skew_raw_thb": round(float(p.skew()), 2),
        "skew_log_thb": round(float(lp.skew()), 2),
        "quantiles_thb": {
            q_lbl: round(float(np.percentile(p, q)), 2)
            for q_lbl, q in [("min", 0), ("p10", 10), ("p25", 25), ("p50", 50), ("p75", 75), ("p90", 90), ("p95", 95), ("p99", 99), ("max", 100)]
        },
        "spread_zero_pct": round(float((th["low_price_thb"] == th["high_price_thb"]).mean() * 100.0), 2),
        "missing_name_en_pct": round(float(th["name_en"].isna().mean() * 100.0), 2),
    }

    # Price tiers
    bins = [0, 20, 100, 500, 3000, np.inf]
    labels = ["Bulk (<฿20)", "Low (฿20-100)", "Mid (฿100-500)", "High (฿500-3,000)", "Chase/Grail (>=฿3,000)"]
    th["price_tier"] = pd.cut(th["market_price_thb"], bins=bins, labels=labels, right=False)
    tier_stats = (
        th.groupby("price_tier", observed=False)["market_price_thb"]
        .agg(["count", "median", "sum"])
        .reset_index()
    )
    tier_stats["card_share_pct"] = (tier_stats["count"] / len(th) * 100.0).round(2)
    tier_stats["value_share_pct"] = (tier_stats["sum"] / th["market_price_thb"].sum() * 100.0).round(2)

    # 2. Series / Era Breakdown
    series_stats = (
        th.groupby("series")
        .agg(
            sets=("set_id", "nunique"),
            cards=("card_uid", "count"),
            median_thb=("market_price_thb", "median"),
            p90_thb=("market_price_thb", lambda s: np.percentile(s, 90)),
            max_thb=("market_price_thb", "max"),
            chase_500_plus=("market_price_thb", lambda s: int((s >= 500).sum())),
        )
        .sort_values("cards", ascending=False)
        .reset_index()
    )

    # 3. Rarity Hierarchy (top rarities with >= 30 cards)
    rar_stats = (
        th.groupby("rarity")
        .agg(
            cards=("card_uid", "count"),
            median_thb=("market_price_thb", "median"),
            p90_thb=("market_price_thb", lambda s: np.percentile(s, 90)),
            max_thb=("market_price_thb", "max"),
            pct_ge_500=("market_price_thb", lambda s: round(float((s >= 500).mean() * 100.0), 1)),
        )
        .query("cards >= 30")
        .sort_values("median_thb", ascending=False)
        .reset_index()
    )

    # 4. Cross-Market TH vs JP Matching & Bias Audit
    th["set_key"] = th["set_code"].str.lower().str.strip()
    th["num_key"] = th["card_number"].apply(_norm_num)
    th["en_key"] = th["name_en"].apply(_norm_name)

    jp["jp_set_key"] = jp["jp_set_code"].str.lower().str.strip()
    jp["num_key"] = jp["card_number"].apply(_norm_num)
    jp["en_key"] = jp["name_en"].apply(_norm_name)
    jp["jp_release_dt"] = pd.to_datetime(jp["jp_release_date"], errors="coerce")

    # Build JP lookup by (jp_set_key, num_key) and (jp_set_key, en_key)
    jp_by_num = (
        jp.groupby(["jp_set_key", "num_key"])
        .agg(jp_price_thb=("jp_market_price_thb", "max"), jp_release_dt=("jp_release_dt", "first"))
        .reset_index()
    )
    jp_by_name = (
        jp[jp["en_key"] != ""]
        .groupby(["jp_set_key", "en_key"])
        .agg(jp_price_thb=("jp_market_price_thb", "max"), jp_release_dt=("jp_release_dt", "first"))
        .reset_index()
    )

    jp_num_map = {(r["jp_set_key"], r["num_key"]): (r["jp_price_thb"], r["jp_release_dt"]) for _, r in jp_by_num.iterrows()}
    jp_name_map = {(r["jp_set_key"], r["en_key"]): (r["jp_price_thb"], r["jp_release_dt"]) for _, r in jp_by_name.iterrows()}

    matched_rows = []
    for _, r in th.iterrows():
        sk = r["set_key"]
        jp_sets = TH_TO_JP_SET_MAP.get(sk, [sk])
        hit = None
        match_method = None
        for jsk in jp_sets:
            # Prefer exact (set, number) when 1-to-1 set, else (set, en_name) for combined sets
            if len(jp_sets) == 1 and (jsk, r["num_key"]) in jp_num_map:
                hit = jp_num_map[(jsk, r["num_key"])]
                match_method = "set+number"
                break
            if r["en_key"] and (jsk, r["en_key"]) in jp_name_map:
                hit = jp_name_map[(jsk, r["en_key"])]
                match_method = "set+name_en"
                break
        if hit is not None:
            jp_p, jp_dt = hit
            lag_days = (r["release_dt"] - jp_dt).days if (pd.notna(r["release_dt"]) and pd.notna(jp_dt)) else np.nan
            matched_rows.append(
                {
                    "set_code": r["set_code"],
                    "name_th": r["name_th"],
                    "name_en": r["name_en"],
                    "rarity": r["rarity"],
                    "th_thb": r["market_price_thb"],
                    "jp_thb": jp_p,
                    "th_to_jp_ratio": r["market_price_thb"] / jp_p,
                    "release_lag_days": lag_days,
                    "match_method": match_method,
                }
            )

    df_m = pd.DataFrame(matched_rows)
    df_m_hi = df_m[df_m["jp_thb"] >= 100.0].copy()  # Non-bulk cards (JP >= ฿100)

    ratio_audit = {}
    if not df_m.empty:
        ratio_audit = {
            "total_matched_cards": int(len(df_m)),
            "matched_pct_of_th": round(float(len(df_m) / len(th) * 100.0), 2),
            "non_bulk_matched_cards": int(len(df_m_hi)),
            "all_median_th_to_jp": round(float(df_m["th_to_jp_ratio"].median()), 3),
            "non_bulk_median_th_to_jp": round(float(df_m_hi["th_to_jp_ratio"].median()), 3),
            "non_bulk_ratio_lt_0_8_pct": round(float((df_m_hi["th_to_jp_ratio"] <= 0.80).mean() * 100.0), 1),
            "non_bulk_ratio_0_8_to_1_2_pct": round(float(df_m_hi["th_to_jp_ratio"].between(0.80, 1.20).mean() * 100.0), 1),
            "non_bulk_ratio_gt_1_2_en_bias_pct": round(float((df_m_hi["th_to_jp_ratio"] > 1.20).mean() * 100.0), 1),
            "median_release_lag_days_jp_to_th": round(float(df_m["release_lag_days"].dropna().median()), 1),
            "p25_release_lag_days": round(float(df_m["release_lag_days"].dropna().quantile(0.25)), 1),
            "p75_release_lag_days": round(float(df_m["release_lag_days"].dropna().quantile(0.75)), 1),
        }

    # Ratio breakdown by rarity on non-bulk matched cards
    rar_ratio = (
        df_m_hi.groupby("rarity")
        .agg(
            n=("th_to_jp_ratio", "count"),
            med_th_thb=("th_thb", "median"),
            med_jp_thb=("jp_thb", "median"),
            med_ratio=("th_to_jp_ratio", "median"),
            pct_gt_1_2=("th_to_jp_ratio", lambda s: round(float((s > 1.2).mean() * 100.0), 1)),
        )
        .query("n >= 10")
        .sort_values("med_th_thb", ascending=False)
        .reset_index()
    )

    # 5. FX Volatility Analysis
    fx["date"] = pd.to_datetime(fx["date"])
    fx["usd_thb_ret30"] = np.log(fx["usd_to_thb"] / fx["usd_to_thb"].shift(30)) * 100.0
    fx["jpy_thb_ret30"] = np.log(fx["jpy_to_thb"] / fx["jpy_to_thb"].shift(30)) * 100.0
    fx_stats = {
        "date_range": f"{fx['date'].min().date()} -> {fx['date'].max().date()}",
        "usd_to_thb_min": round(float(fx["usd_to_thb"].min()), 3),
        "usd_to_thb_max": round(float(fx["usd_to_thb"].max()), 3),
        "usd_to_thb_latest": round(float(fx["usd_to_thb"].iloc[-1]), 3),
        "usd_to_thb_range_pct": round(float((fx["usd_to_thb"].max() / fx["usd_to_thb"].min() - 1) * 100.0), 2),
        "jpy_to_thb_min": round(float(fx["jpy_to_thb"].min()), 4),
        "jpy_to_thb_max": round(float(fx["jpy_to_thb"].max()), 4),
        "jpy_to_thb_latest": round(float(fx["jpy_to_thb"].iloc[-1]), 4),
        "jpy_to_thb_range_pct": round(float((fx["jpy_to_thb"].max() / fx["jpy_to_thb"].min() - 1) * 100.0), 2),
    }

    summary = {
        "distribution": dist,
        "price_tiers": tier_stats.to_dict(orient="records"),
        "series_breakdown": series_stats.round(2).to_dict(orient="records"),
        "rarity_hierarchy": rar_stats.round(2).to_dict(orient="records"),
        "cross_market_audit": ratio_audit,
        "rarity_th_to_jp": rar_ratio.round(3).to_dict(orient="records"),
        "fx_stats": fx_stats,
    }

    with open(DATA_DIR / "eda_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print("=== 1. DISTRIBUTION & SKEWNESS ===")
    print(json.dumps(dist, indent=2, ensure_ascii=False))
    print("\n=== 2. PRICE TIERS (PARETO CONCENTRATION) ===")
    print(tier_stats.to_string(index=False))
    print("\n=== 3. SERIES / ERA BREAKDOWN ===")
    print(series_stats.to_string(index=False))
    print("\n=== 4. RARITY HIERARCHY (n >= 30) ===")
    print(rar_stats.to_string(index=False))
    print("\n=== 5. CROSS-MARKET TH vs JP AUDIT ===")
    print(json.dumps(ratio_audit, indent=2, ensure_ascii=False))
    print("\n=== 6. TH/JP RATIO BY RARITY (Non-Bulk JP >= ฿100) ===")
    print(rar_ratio.to_string(index=False))
    print("\n=== 7. FX REGIME (2023-2026) ===")
    print(json.dumps(fx_stats, indent=2, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    run_eda()
