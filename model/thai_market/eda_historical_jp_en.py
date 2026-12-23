"""
Comprehensive EDA on the Newly Fetched Real Historical Datasets (2025-2026):
  1. Real Japanese Pokémon Weekly Time-Series (`jp_weekly_history_2025_2026.csv.gz`)
  2. Real English Pokémon Weekly Time-Series (`en_weekly_history_2025_2026.csv.gz`)
  3. TickerMint Pokémon 100 Daily Macro Index (`tickermint_pokemon_index.csv`)
  4. CardHunt PSA 10 Gem-Rate & Grading Profitability Report (`cardhunt_grading_report.csv`)

Saves structured JSON summary to `model/data/thai_market/eda_historical_jp_en.json`.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data" / "thai_market"


def _analyze_weekly_panel(df: pd.DataFrame, label: str, set_col: str) -> dict:
    df = df.sort_values(["product_id", "date"]).reset_index(drop=True)
    missing_pct = {c: round(float(df[c].isna().mean() * 100.0), 2) for c in df.columns}

    # Compute 4-week forward log-return & 4-week past momentum per product
    df["log_p"] = np.log(df["market_price_thb"].clip(lower=1.0))
    g = df.groupby("product_id")["log_p"]
    df["ret_4w_past"] = g.diff(4)
    df["ret_4w_fwd"] = g.shift(-4) - df["log_p"]

    # Non-bulk subset (median >= ฿100) for clean investable return stats
    med_p = df.groupby("product_id")["market_price_thb"].transform("median")
    inv = df[med_p >= 100.0].copy()
    fwd = inv["ret_4w_fwd"].dropna()
    fwd_clean = fwd[fwd.between(-1.2, 1.2)]

    corr_df = inv[["ret_4w_past", "ret_4w_fwd"]].dropna()
    corr_df = corr_df[corr_df["ret_4w_past"].between(-1.2, 1.2) & corr_df["ret_4w_fwd"].between(-1.2, 1.2)]
    autocorr = float(corr_df["ret_4w_past"].corr(corr_df["ret_4w_fwd"])) if len(corr_df) > 10 else np.nan

    # Weekly market median price trend (investable cards)
    mkt_trend = (
        inv.groupby("date")["market_price_thb"]
        .agg(["count", "median", "mean"])
        .reset_index()
        .sort_values("date")
    )
    start_med = float(mkt_trend["median"].iloc[0]) if not mkt_trend.empty else np.nan
    end_med = float(mkt_trend["median"].iloc[-1]) if not mkt_trend.empty else np.nan

    # Spread stats
    sp = inv.dropna(subset=["low_price_usd", "high_price_usd", "market_price_usd"]).copy()
    sp = sp[sp["market_price_usd"] > 0]
    rel_sp = ((sp["high_price_usd"] - sp["low_price_usd"]) / sp["market_price_usd"]).clip(lower=0.0)

    # Weeks per card distribution
    w_per_card = df.groupby("product_id")["date"].count()

    return {
        "label": label,
        "total_rows": int(len(df)),
        "unique_cards": int(df["product_id"].nunique()),
        "unique_sets": int(df[set_col].nunique()),
        "date_range": f"{df['date'].min()} -> {df['date'].max()}",
        "weeks_per_card_median": int(w_per_card.median()),
        "weeks_per_card_max": int(w_per_card.max()),
        "missing_pct": missing_pct,
        "investable_cards_ge_100thb": int(inv["product_id"].nunique()),
        "investable_rows": int(len(inv)),
        "investable_median_start_thb": round(start_med, 2) if np.isfinite(start_med) else None,
        "investable_median_end_thb": round(end_med, 2) if np.isfinite(end_med) else None,
        "investable_rel_spread_median": round(float(rel_sp.median()), 3) if len(rel_sp) else None,
        "fwd_4w_log_return_investable": {
            "n_obs": int(len(fwd_clean)),
            "mean": round(float(fwd_clean.mean()), 4),
            "median": round(float(fwd_clean.median()), 4),
            "std": round(float(fwd_clean.std()), 4),
            "p10": round(float(np.percentile(fwd_clean, 10)), 4),
            "p90": round(float(np.percentile(fwd_clean, 90)), 4),
            "bullish_ge_5pct": round(float((fwd_clean >= np.log(1.05)).mean() * 100.0), 2),
            "bearish_le_neg5pct": round(float((fwd_clean <= np.log(0.95)).mean() * 100.0), 2),
            "autocorr_4w": round(autocorr, 4) if np.isfinite(autocorr) else None,
        },
    }


def run_eda() -> dict:
    df_jp = pd.read_csv(DATA_DIR / "jp_weekly_history_2025_2026.csv.gz")
    df_en = pd.read_csv(DATA_DIR / "en_weekly_history_2025_2026.csv.gz")
    df_tm = pd.read_csv(DATA_DIR / "tickermint_pokemon_index.csv")
    df_ch = pd.read_csv(DATA_DIR / "cardhunt_grading_report.csv")

    jp_eda = _analyze_weekly_panel(df_jp, "JP Real Weekly (TCGCSV Cat 85, 2025-2026)", "jp_set_code")
    en_eda = _analyze_weekly_panel(df_en, "EN Real Weekly (TCGCSV Cat 3, 2025-2026)", "en_set_code")

    # JP top sets by investable card count & 2025-2026 return
    jp_sets_summary = (
        df_jp.groupby("jp_set_code")
        .agg(
            cards=("product_id", "nunique"),
            weeks=("date", "nunique"),
            median_thb=("market_price_thb", "median"),
            p90_thb=("market_price_thb", lambda s: np.percentile(s, 90)),
            max_thb=("market_price_thb", "max"),
        )
        .sort_values("p90_thb", ascending=False)
        .head(12)
        .round(2)
        .reset_index()
    )

    # TickerMint Macro Index EDA
    df_tm["date"] = pd.to_datetime(df_tm["date"])
    df_tm = df_tm.sort_values("date").reset_index(drop=True)
    df_tm["ret_30d"] = np.log(df_tm["level"] / df_tm["level"].shift(30)) * 100.0
    cum_max = df_tm["level"].cummax()
    dd = (df_tm["level"] / cum_max - 1.0) * 100.0
    tm_eda = {
        "n_days": int(len(df_tm)),
        "date_range": f"{df_tm['date'].min().date()} -> {df_tm['date'].max().date()}",
        "start_level": round(float(df_tm["level"].iloc[0]), 2),
        "peak_level": round(float(df_tm["level"].max()), 2),
        "latest_level": round(float(df_tm["level"].iloc[-1]), 2),
        "total_return_pct": round(float((df_tm["level"].iloc[-1] / df_tm["level"].iloc[0] - 1.0) * 100.0), 2),
        "max_drawdown_pct": round(float(dd.min()), 2),
        "ret_30d_std_pct": round(float(df_tm["ret_30d"].dropna().std()), 2),
    }

    # CardHunt PSA 10 Grading EDA
    ch_eda = {
        "n_cards": int(len(df_ch)),
        "median_raw_usd": round(float(df_ch["raw_price_usd"].median()), 2),
        "median_psa10_usd": round(float(df_ch["psa10_price_usd"].median()), 2),
        "median_psa10_mult": round(float((df_ch["psa10_price_usd"] / df_ch["raw_price_usd"].clip(lower=1.0)).median()), 2),
        "median_gem10_rate_pct": round(float(df_ch["chance_of_psa10_pct"].median()), 1),
        "p25_gem10_rate_pct": round(float(df_ch["chance_of_psa10_pct"].quantile(0.25)), 1),
        "p75_gem10_rate_pct": round(float(df_ch["chance_of_psa10_pct"].quantile(0.75)), 1),
        "median_psa_pop": int(df_ch["graded_copies"].median()),
    }

    out = {
        "jp_weekly_eda": jp_eda,
        "en_weekly_eda": en_eda,
        "jp_top_sets": jp_sets_summary.to_dict(orient="records"),
        "tickermint_macro_eda": tm_eda,
        "cardhunt_psa_eda": ch_eda,
    }
    out_path = DATA_DIR / "eda_historical_jp_en.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print("=== 1. JP REAL WEEKLY HISTORY (2025-2026) ===")
    print(json.dumps(jp_eda, indent=2, ensure_ascii=False))
    print("\n=== 2. EN REAL WEEKLY HISTORY (2025-2026) ===")
    print(json.dumps(en_eda, indent=2, ensure_ascii=False))
    print("\n=== 3. TOP 12 JP SETS BY P90 PRICE (THB) ===")
    print(jp_sets_summary.to_string(index=False))
    print("\n=== 4. TICKERMINT POKEMON 100 MACRO INDEX ===")
    print(json.dumps(tm_eda, indent=2))
    print("\n=== 5. CARDHUNT PSA 10 GEM-RATE & MULTIPLIER ===")
    print(json.dumps(ch_eda, indent=2))
    return out


if __name__ == "__main__":
    run_eda()
