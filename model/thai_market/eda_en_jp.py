"""
Comprehensive EDA for the English (EN) Weekly Panel & Japanese (JP) TCGCSV Datasets,
plus a 3-Market Comparison (TH vs JP vs EN).

Saves structured results to `ml/data/thai_market/eda_en_jp_summary.json`.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
ML_DIR = BASE_DIR.parent
DATA_DIR = ML_DIR / "data"
TH_DIR = DATA_DIR / "thai_market"


def analyze_jp(usd_to_thb: float) -> dict:
    jp = pd.read_csv(TH_DIR / "jp_tcgcsv_prices.csv")
    p_thb = jp["jp_market_price_thb"]
    lp_thb = np.log(p_thb)

    missing_pct = {c: round(float(jp[c].isna().mean() * 100.0), 2) for c in jp.columns}

    # Spread proxy from JP TCGCSV low / high
    valid_spread = jp.dropna(subset=["jp_low_price_usd", "jp_high_price_usd", "jp_market_price_usd"]).copy()
    valid_spread = valid_spread[valid_spread["jp_market_price_usd"] > 0]
    valid_spread["rel_spread"] = (
        (valid_spread["jp_high_price_usd"] - valid_spread["jp_low_price_usd"])
        / valid_spread["jp_market_price_usd"]
    ).clip(lower=0.0)
    non_bulk_sp = valid_spread[valid_spread["jp_market_price_thb"] >= 100.0]

    bins = [0, 20, 100, 500, 3000, np.inf]
    labels = ["Bulk (<฿20)", "Low (฿20-100)", "Mid (฿100-500)", "High (฿500-3,000)", "Chase/Grail (>=฿3,000)"]
    jp["tier"] = pd.cut(p_thb, bins=bins, labels=labels, right=False)
    tiers = jp.groupby("tier", observed=False)["jp_market_price_thb"].agg(["count", "median", "sum"]).reset_index()
    tiers["card_share_pct"] = (tiers["count"] / len(jp) * 100.0).round(2)
    tiers["value_share_pct"] = (tiers["sum"] / p_thb.sum() * 100.0).round(2)

    rar = (
        jp.groupby("rarity")
        .agg(
            cards=("jp_product_id", "count"),
            median_thb=("jp_market_price_thb", "median"),
            p90_thb=("jp_market_price_thb", lambda s: np.percentile(s, 90)),
            max_thb=("jp_market_price_thb", "max"),
        )
        .query("cards >= 25")
        .sort_values("median_thb", ascending=False)
        .reset_index()
    )

    top_cards = (
        jp.sort_values("jp_market_price_thb", ascending=False)
        .head(8)[["jp_set_code", "card_number", "rarity", "name_en", "jp_market_price_usd", "jp_market_price_thb"]]
        .to_dict(orient="records")
    )

    return {
        "n_cards": int(len(jp)),
        "n_sets": int(jp["jp_set_code"].nunique()),
        "date_range_release": f"{jp['jp_release_date'].min()} -> {jp['jp_release_date'].max()}",
        "missing_pct": missing_pct,
        "mean_thb": round(float(p_thb.mean()), 2),
        "std_thb": round(float(p_thb.std()), 2),
        "skew_raw_thb": round(float(p_thb.skew()), 2),
        "skew_log_thb": round(float(lp_thb.skew()), 2),
        "quantiles_thb": {
            k: round(float(np.percentile(p_thb, q)), 2)
            for k, q in [("min", 0), ("p10", 10), ("p25", 25), ("p50", 50), ("p75", 75), ("p90", 90), ("p99", 99), ("max", 100)]
        },
        "spread_stats": {
            "pct_nonzero_spread": round(float((valid_spread["rel_spread"] > 0).mean() * 100.0), 1),
            "median_rel_spread_all": round(float(valid_spread["rel_spread"].median()), 3),
            "median_rel_spread_non_bulk": round(float(non_bulk_sp["rel_spread"].median()), 3),
            "p90_rel_spread_non_bulk": round(float(non_bulk_sp["rel_spread"].quantile(0.90)), 3),
        },
        "price_tiers": tiers.round(2).to_dict(orient="records"),
        "rarity_hierarchy": rar.round(2).to_dict(orient="records"),
        "top_cards": top_cards,
    }


def analyze_en(usd_to_thb: float) -> dict:
    cards = pd.read_csv(DATA_DIR / "pokemon_cards.csv")
    cards_missing = {c: round(float(cards[c].isna().mean() * 100.0), 2) for c in cards.columns}

    hist_dir = DATA_DIR / "price_history"
    csv_files = list(hist_dir.rglob("*.csv"))

    frames = []
    skipped = 0
    for fpath in csv_files:
        try:
            df = pd.read_csv(fpath)
        except Exception:
            skipped += 1
            continue
        if len(df) < 16 or "price" not in df.columns or "end_date" not in df.columns:
            skipped += 1
            continue
        df["price"] = pd.to_numeric(df["price"], errors="coerce")
        df["quantity_sold"] = pd.to_numeric(df.get("quantity_sold", 0), errors="coerce").fillna(0.0)
        df["end_date"] = pd.to_datetime(df["end_date"], errors="coerce")
        df = df.dropna(subset=["end_date", "price"]).sort_values("end_date").reset_index(drop=True)
        df = df[df["price"] >= 0.25].copy()
        if len(df) < 16:
            skipped += 1
            continue

        s_logp = np.log(df["price"])
        df["card_variant_id"] = fpath.stem
        df["sales_tier"] = fpath.parent.name
        df["return_4w"] = s_logp.diff(4)
        df["target_log_return_4w"] = s_logp.shift(-4) - s_logp
        frames.append(df[["card_variant_id", "sales_tier", "end_date", "price", "quantity_sold", "return_4w", "target_log_return_4w"]])

    panel = pd.concat(frames, ignore_index=True)
    panel["price_thb"] = panel["price"] * usd_to_thb

    latest = panel.sort_values("end_date").groupby("card_variant_id").last().reset_index()
    p_thb = latest["price_thb"]
    lp_thb = np.log(p_thb)

    # Sales tier liquidity & zero-sale weeks
    tier_liq = (
        panel.groupby("sales_tier")
        .agg(
            rows=("price", "count"),
            unique_cards=("card_variant_id", "nunique"),
            median_price_thb=("price_thb", "median"),
            median_weekly_vol=("quantity_sold", "median"),
            zero_sale_week_pct=("quantity_sold", lambda s: round(float((s <= 0).mean() * 100.0), 2)),
        )
        .reset_index()
    )

    # 4-week forward log-return distribution
    ret = panel["target_log_return_4w"].dropna()
    ret_clean = ret[ret.between(-1.2, 1.2)]
    corr_df = panel[["return_4w", "target_log_return_4w"]].dropna()
    corr_df = corr_df[corr_df["target_log_return_4w"].between(-1.2, 1.2) & corr_df["return_4w"].between(-1.2, 1.2)]
    mom_corr = float(corr_df["return_4w"].corr(corr_df["target_log_return_4w"]))

    bins = [0, 20, 100, 500, 3000, np.inf]
    labels = ["Bulk (<฿20)", "Low (฿20-100)", "Mid (฿100-500)", "High (฿500-3,000)", "Chase/Grail (>=฿3,000)"]
    latest["tier"] = pd.cut(p_thb, bins=bins, labels=labels, right=False)
    p_tiers = latest.groupby("tier", observed=False)["price_thb"].agg(["count", "median", "sum"]).reset_index()
    p_tiers["card_share_pct"] = (p_tiers["count"] / len(latest) * 100.0).round(2)
    p_tiers["value_share_pct"] = (p_tiers["sum"] / p_thb.sum() * 100.0).round(2)

    return {
        "catalog_metadata_rows": int(len(cards)),
        "catalog_missing_pct": cards_missing,
        "history_files_total": int(len(csv_files)),
        "history_files_skipped": int(skipped),
        "weekly_panel_rows": int(len(panel)),
        "unique_card_variants": int(panel["card_variant_id"].nunique()),
        "date_range": f"{panel['end_date'].min().date()} -> {panel['end_date'].max().date()}",
        "latest_mean_thb": round(float(p_thb.mean()), 2),
        "latest_std_thb": round(float(p_thb.std()), 2),
        "latest_skew_raw_thb": round(float(p_thb.skew()), 2),
        "latest_skew_log_thb": round(float(lp_thb.skew()), 2),
        "latest_quantiles_thb": {
            k: round(float(np.percentile(p_thb, q)), 2)
            for k, q in [("min", 0), ("p10", 10), ("p25", 25), ("p50", 50), ("p75", 75), ("p90", 90), ("p99", 99), ("max", 100)]
        },
        "price_tiers": p_tiers.round(2).to_dict(orient="records"),
        "sales_tier_liquidity": tier_liq.round(2).to_dict(orient="records"),
        "return_4w_stats": {
            "n_obs": int(len(ret_clean)),
            "mean_log_ret": round(float(ret_clean.mean()), 4),
            "median_log_ret": round(float(ret_clean.median()), 4),
            "std_log_ret": round(float(ret_clean.std()), 4),
            "p10_log_ret": round(float(np.percentile(ret_clean, 10)), 4),
            "p90_log_ret": round(float(np.percentile(ret_clean, 90)), 4),
            "pct_bullish_ge_5pct": round(float((ret_clean >= np.log(1.05)).mean() * 100.0), 2),
            "pct_bearish_le_neg5pct": round(float((ret_clean <= np.log(0.95)).mean() * 100.0), 2),
            "autocorr_past4w_vs_fwd4w": round(mom_corr, 4),
        },
    }


def main() -> None:
    fx = pd.read_csv(TH_DIR / "fx_daily.csv")
    usd_to_thb = float(fx["usd_to_thb"].iloc[-1])

    jp_res = analyze_jp(usd_to_thb)
    en_res = analyze_en(usd_to_thb)

    out = {"usd_to_thb_used": usd_to_thb, "jp_eda": jp_res, "en_eda": en_res}
    out_path = TH_DIR / "eda_en_jp_summary.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print("=== JP DATASET EDA (TCGCSV Cat 85) ===")
    print(f"Cards: {jp_res['n_cards']:,} | Sets: {jp_res['n_sets']} | Release: {jp_res['date_range_release']}")
    print(f"THB Mean={jp_res['mean_thb']} | Median={jp_res['quantiles_thb']['p50']} | P90={jp_res['quantiles_thb']['p90']} | Max={jp_res['quantiles_thb']['max']}")
    print(f"Skew raw={jp_res['skew_raw_thb']} -> log={jp_res['skew_log_thb']}")
    print(f"Spread: {jp_res['spread_stats']}")
    print("\nJP Price Tiers:")
    print(pd.DataFrame(jp_res["price_tiers"]).to_string(index=False))
    print("\nJP Rarity Hierarchy (top 8):")
    print(pd.DataFrame(jp_res["rarity_hierarchy"]).head(8).to_string(index=False))

    print("\n=== EN DATASET EDA (TCGplayer 52W Panel) ===")
    print(f"Weekly rows: {en_res['weekly_panel_rows']:,} | Unique cards: {en_res['unique_card_variants']:,} | Skipped files: {en_res['history_files_skipped']}")
    print(f"Date range: {en_res['date_range']}")
    print(f"Latest THB Mean={en_res['latest_mean_thb']} | Median={en_res['latest_quantiles_thb']['p50']} | P90={en_res['latest_quantiles_thb']['p90']} | Max={en_res['latest_quantiles_thb']['max']}")
    print(f"Skew raw={en_res['latest_skew_raw_thb']} -> log={en_res['latest_skew_log_thb']}")
    print("\nEN Sales Tier Liquidity:")
    print(pd.DataFrame(en_res["sales_tier_liquidity"]).to_string(index=False))
    print("\nEN 4-Week Forward Return Stats:")
    print(json.dumps(en_res["return_4w_stats"], indent=2))
    print(f"\nSaved -> {out_path}")


if __name__ == "__main__":
    main()
