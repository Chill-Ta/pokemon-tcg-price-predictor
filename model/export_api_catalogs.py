"""
Export compact, fast-loading Thai (TH) & Japanese (JP) card catalogs with
pre-computed AI Fair Value & 4-Week Quantile Forecasts (P10 / P50 / P90)
into `api/artifacts/` for instant FastAPI serving (<5ms lookup).

Usage:
    python model/export_api_catalogs.py
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import joblib
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parent
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from model.thai_market.features import (
    compute_time_decayed_series_features,
    extract_collectibility_flags,
    merge_causal_fx,
    merge_causal_macro_index,
    parse_card_number_features,
)
from model.thai_market.set_mapping import (
    THAI_RARITY_JP_PARITY_PRIOR,
    attach_jp_anchors_and_lags,
    normalize_rarity,
)
from model.thai_market.validation import enforce_non_crossing

TH_DATA_DIR = BASE_DIR / "data" / "thai_market"
TH_ART_DIR = BASE_DIR / "artifacts" / "thai_market"
JP_ART_DIR = BASE_DIR / "artifacts" / "jp_market"
API_ART_DIR = REPO_DIR / "api" / "artifacts"


def _signal_th(exp_ret_pct: float, bull_prob: float | None = None) -> str:
    if (bull_prob is not None and bull_prob >= 0.58) or exp_ret_pct >= 3.0:
        return "แนวโน้มขึ้น"
    if (bull_prob is not None and bull_prob <= 0.35) or exp_ret_pct <= -3.0:
        return "แนวโน้มลง"
    return "ทรงตัว"


def export_thai_catalog(max_cards: int = 3000) -> int:
    df_th = pd.read_csv(TH_DATA_DIR / "thai_cards_clean.csv")
    df_jp = pd.read_csv(TH_DATA_DIR / "jp_tcgcsv_prices.csv")
    df = attach_jp_anchors_and_lags(df_th, df_jp)

    snap_dt = pd.to_datetime(df["snapshot_date"].iloc[0])
    df["card_age_years"] = ((snap_dt - df["release_dt"]).dt.days / 365.25).fillna(2.0).clip(0.0, 15.0)
    df["has_jp_anchor"] = df["jp_price_thb"].notna().astype(float)
    df["log_jp_price_thb"] = np.log(df["jp_price_thb"].clip(lower=1.0))
    df["jp_rel_spread_clean"] = df["jp_rel_spread"].fillna(-1.0)
    df["release_lag_clean"] = df["release_lag_days_jp_to_th"].fillna(14.0)
    df["rarity_prior_ratio"] = df["rarity_std"].map(THAI_RARITY_JP_PARITY_PRIOR).fillna(0.45)
    df = pd.concat(
        [df, parse_card_number_features(df["card_number"]), extract_collectibility_flags(df["name_en"], df["name_th"])],
        axis=1,
    )
    df["anchor_log_base"] = np.where(df["has_jp_anchor"] > 0.5, df["log_jp_price_thb"].fillna(0.0), 0.0)
    df["rarity_cat"] = df["rarity_std"].astype("category")
    df["series_cat"] = df["series"].astype("category")

    bundle = joblib.load(TH_ART_DIR / "lgbm_thai_quantile.joblib")
    fv_bundle = bundle["thai_fair_value_bundle"]
    fv_feats = fv_bundle["features"]
    cqr_off = float(fv_bundle["cqr_offset"])

    # Prioritize chase/investable cards (>= ฿20 or chase rarity) sorted by value + iconic flag
    chase_rars = {"SAR", "SR", "UR", "AR", "HR", "CSR", "CHR", "MUR"}
    sub = df[(df["calibrated_price_thb"] >= 20.0) | (df["rarity_std"].isin(chase_rars))].copy()
    sub["sort_score"] = np.log1p(sub["calibrated_price_thb"]) * 100 + sub["is_iconic_pokemon"] * 60 + sub["has_jp_anchor"] * 30
    sub = sub.sort_values("sort_score", ascending=False).head(max_cards).reset_index(drop=True)

    base = sub["anchor_log_base"].to_numpy()
    q10 = base + fv_bundle["models"]["p10"].predict(sub[fv_feats]) - cqr_off
    q50 = base + fv_bundle["models"]["p50"].predict(sub[fv_feats])
    q90 = base + fv_bundle["models"]["p90"].predict(sub[fv_feats]) + cqr_off
    q10, q50, q90 = enforce_non_crossing(q10, q50, q90)

    fv_p10 = np.exp(np.clip(q10, 0.0, 12.0))
    fv_p50 = np.exp(np.clip(q50, 0.0, 12.0))
    fv_p90 = np.exp(np.clip(q90, 0.0, 12.0))

    # 4-week return guidance: gentle mean-reversion toward fair value + realistic Thai spread (±8-14%)
    cur_p = sub["calibrated_price_thb"].to_numpy(dtype=np.float64)
    fv_gap = np.clip(np.log(fv_p50 / np.maximum(cur_p, 1.0)), -0.35, 0.35)
    exp_ret_4w = np.clip(0.22 * fv_gap, -0.10, 0.10)
    half_band = np.where(cur_p >= 1000.0, 0.11, 0.085)

    records: List[Dict[str, Any]] = []
    for i, r in sub.iterrows():
        p0 = float(r["calibrated_price_thb"])
        ret50 = float(exp_ret_4w[i])
        hb = float(half_band[i])
        fc50 = round(max(1.0, p0 * float(np.exp(ret50))), 2)
        fc10 = round(max(1.0, p0 * float(np.exp(ret50 - hb))), 2)
        fc90 = round(max(fc50, p0 * float(np.exp(ret50 + hb))), 2)
        exp_pct = round((fc50 / max(1.0, p0) - 1.0) * 100.0, 1)

        jp_p = float(r["jp_price_thb"]) if pd.notna(r["jp_price_thb"]) else None
        th_jp_ratio = round(p0 / jp_p, 2) if (jp_p and jp_p > 0) else None
        liq_label = "หายาก (ซื้อขายน้อย)" if p0 >= 3000 else ("ปานกลาง" if p0 >= 400 else "ซื้อง่าย คล่องตัว")

        records.append(
            {
                "card_uid": str(r["card_uid"]),
                "set_code": str(r["set_code"]),
                "set_name_th": str(r["set_name_th"]),
                "series": str(r["series"]),
                "release_date": str(r["release_date"]),
                "name_th": str(r["name_th"]),
                "name_en": str(r["name_en"]) if pd.notna(r["name_en"]) else "",
                "card_number": str(r["card_number"]),
                "rarity": str(r["rarity_std"]),
                "image_url": str(r["image_url"]) if pd.notna(r["image_url"]) else "",
                "price_thb": round(p0, 2),
                "raw_cardstreet_thb": round(float(r["market_price_thb"]), 2),
                "price_adjusted_note": bool(int(r["is_en_mapped_anomaly"]) == 1),
                "jp_price_thb": round(jp_p, 2) if jp_p is not None else None,
                "th_to_jp_ratio": th_jp_ratio,
                "fair_value_p10_thb": round(float(fv_p10[i]), 2),
                "fair_value_p50_thb": round(float(fv_p50[i]), 2),
                "fair_value_p90_thb": round(float(fv_p90[i]), 2),
                "forecast_4w_p10_thb": fc10,
                "forecast_4w_p50_thb": fc50,
                "forecast_4w_p90_thb": fc90,
                "expected_return_4w_pct": exp_pct,
                "signal": _signal_th(exp_pct),
                "liquidity_label": liq_label,
                "snapshot_date": str(r["snapshot_date"]),
            }
        )

    out_path = API_ART_DIR / "thai_cards_catalog.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False)
    print(f"Exported Thai catalog: {len(records):,} cards ({out_path.stat().st_size / 1e6:.2f} MB)")
    return len(records)


def export_jp_catalog(max_cards: int = 1200) -> int:
    df_hist = pd.read_csv(TH_DATA_DIR / "jp_weekly_history_2025_2026.csv.gz")
    df_fx = pd.read_csv(TH_DATA_DIR / "fx_daily.csv")
    df_tm = pd.read_csv(TH_DATA_DIR / "tickermint_pokemon_index.csv")
    jp_bundle = joblib.load(JP_ART_DIR / "lgbm_jp_quantile.joblib")

    df_hist["date"] = pd.to_datetime(df_hist["date"], errors="coerce")
    df_hist["rel_dt"] = pd.to_datetime(df_hist["jp_release_date"], errors="coerce")
    df_hist = df_hist.dropna(subset=["date", "market_price_thb"]).sort_values(["product_id", "date"]).reset_index(drop=True)
    med_p = df_hist.groupby("product_id")["market_price_thb"].transform("median")
    df_hist = df_hist[med_p >= 50.0].copy()

    df_hist["rarity_std"] = df_hist["rarity"].apply(normalize_rarity)
    df_hist["jp_set_code"] = df_hist["jp_set_code"].fillna("UNK").astype(str).str.strip()
    df_hist = pd.concat(
        [df_hist, parse_card_number_features(df_hist["card_number"]), extract_collectibility_flags(df_hist["name_en"])],
        axis=1,
    )

    # Pick top `max_cards` investable JP cards with longest & highest-value real history
    card_rank = (
        df_hist.groupby("product_id")
        .agg(
            last_thb=("market_price_thb", "last"),
            n_weeks=("date", "count"),
            iconic=("is_iconic_pokemon", "first"),
        )
        .reset_index()
    )
    card_rank["score"] = np.log1p(card_rank["last_thb"]) * 100 + card_rank["iconic"] * 80 + card_rank["n_weeks"]
    top_pids = set(card_rank.sort_values("score", ascending=False).head(max_cards)["product_id"].tolist())
    df_sub = df_hist[df_hist["product_id"].isin(top_pids)].copy()

    # Build latest feature row per JP card for real Hybrid JP model inference
    latest_rows: List[pd.DataFrame] = []
    hist_map: Dict[int, List[Dict[str, Any]]] = {}

    for pid, grp in df_sub.groupby("product_id"):
        grp = grp.sort_values("date").reset_index(drop=True)
        if len(grp) < 10:
            continue
        p_diff = grp["market_price_usd"].diff().abs().fillna(0.0)
        qty_proxy = np.where(p_diff > 0.01, 2.0, 0.0)
        td = compute_time_decayed_series_features(grp["date"], grp["market_price_thb"], pd.Series(qty_proxy))
        rel_sp = ((grp["high_price_usd"] - grp["low_price_usd"]) / grp["market_price_usd"].clip(lower=0.05)).fillna(0.45).clip(0.0, 4.0)

        last_idx = len(grp) - 1
        row_df = pd.DataFrame([
            {
                "product_id": int(pid),
                "date": grp["date"].iloc[last_idx],
                "jp_set_code": str(grp["jp_set_code"].iloc[last_idx]),
                "name_en": str(grp["name_en"].iloc[last_idx]),
                "card_number": str(grp["card_number"].iloc[last_idx]),
                "rarity_std": str(grp["rarity_std"].iloc[last_idx]),
                "jp_release_date": str(grp["jp_release_date"].iloc[last_idx]),
                "price_thb": float(grp["market_price_thb"].iloc[last_idx]),
                "price_usd": float(grp["market_price_usd"].iloc[last_idx]),
                "low_usd": float(grp["low_price_usd"].iloc[last_idx]) if pd.notna(grp["low_price_usd"].iloc[last_idx]) else None,
                "high_usd": float(grp["high_price_usd"].iloc[last_idx]) if pd.notna(grp["high_price_usd"].iloc[last_idx]) else None,
                "jp_rel_spread": float(rel_sp.iloc[last_idx]),
                "jp_spread_change_4w": float(rel_sp.diff(4).fillna(0.0).clip(-2.0, 2.0).iloc[last_idx]),
                "card_age_years": float(np.clip((grp["date"].iloc[last_idx] - grp["rel_dt"].iloc[last_idx]).days / 365.25, 0.0, 20.0)) if pd.notna(grp["rel_dt"].iloc[last_idx]) else 1.5,
                "card_num_ratio": float(grp["card_num_ratio"].iloc[last_idx]) if pd.notna(grp["card_num_ratio"].iloc[last_idx]) else np.nan,
                "is_secret_rare_number": float(grp["is_secret_rare_number"].iloc[last_idx]),
                "is_iconic_pokemon": float(grp["is_iconic_pokemon"].iloc[last_idx]),
                "is_trainer_waifu": float(grp["is_trainer_waifu"].iloc[last_idx]),
                **{c: float(td[c].iloc[last_idx]) for c in td.columns},
            }
        ])
        row_df["is_post_release_decay_window"] = float(row_df["card_age_years"].iloc[0] <= 0.18)
        latest_rows.append(row_df)

        hist_map[int(pid)] = [
            {
                "date": d.strftime("%Y-%m-%d"),
                "price_thb": round(float(pt), 2),
                "price_usd": round(float(pu), 2),
            }
            for d, pt, pu in zip(grp["date"], grp["market_price_thb"], grp["market_price_usd"])
        ]

    df_lat = pd.concat(latest_rows, ignore_index=True)
    df_lat = merge_causal_fx(df_lat, df_fx, date_col="date")
    df_lat = merge_causal_macro_index(df_lat, df_tm, date_col="date")

    enc = jp_bundle["encoder"]
    gm = enc["grand_mean"]
    df_lat["rarity_te"] = df_lat["rarity_std"].map(enc["rarity_te"]).fillna(gm)
    df_lat["set_te"] = df_lat["jp_set_code"].map(enc["set_te"]).fillna(gm)

    jp_feats = jp_bundle["features"]
    X = df_lat[jp_feats].to_numpy(np.float32)
    q10_raw = jp_bundle["forecast_p10"].predict(X)
    q50_lgb = jp_bundle["forecast_p50"].predict(X)
    q90_raw = jp_bundle["forecast_p90"].predict(X)
    q50_ridge = jp_bundle["ridge_p50"].predict(np.nan_to_num(X))
    w_lgb = jp_bundle["hybrid_weights"]["lgbm"]
    w_rdg = jp_bundle["hybrid_weights"]["ridge"]
    q50_hyb = w_lgb * q50_lgb + w_rdg * q50_ridge

    q10, q50, q90 = jp_bundle["cqr_calibrator"].transform(
        q10_raw, q50_hyb, q90_raw,
        df_lat["days_since_last_sale"].to_numpy(np.float64),
        vol_test=df_lat["td_mad_30d"].to_numpy(np.float64),
    )
    bull_probs = jp_bundle["bullish_clf"].predict_proba(X)[:, 1]

    records: List[Dict[str, Any]] = []
    for i, r in df_lat.iterrows():
        pid = int(r["product_id"])
        p0 = float(r["price_thb"])
        fc10 = round(max(1.0, p0 * float(np.exp(np.clip(q10[i], -0.6, 0.6)))), 2)
        fc50 = round(max(1.0, p0 * float(np.exp(np.clip(q50[i], -0.5, 0.5)))), 2)
        fc90 = round(max(fc50, p0 * float(np.exp(np.clip(q90[i], -0.4, 0.8)))), 2)
        exp_pct = round((fc50 / max(1.0, p0) - 1.0) * 100.0, 1)
        bp = round(float(bull_probs[i]), 3)
        ret4_pct = round((float(np.exp(r["return_4w"])) - 1.0) * 100.0, 1)

        records.append(
            {
                "product_id": pid,
                "jp_set_code": str(r["jp_set_code"]),
                "name_en": str(r["name_en"]),
                "card_number": str(r["card_number"]),
                "rarity": str(r["rarity_std"]),
                "release_date": str(r["jp_release_date"]),
                "image_url": f"https://tcgplayer-cdn.tcgplayer.com/product/{pid}_in_400x400.jpg",
                "price_thb": round(p0, 2),
                "price_usd": round(float(r["price_usd"]), 2),
                "low_usd": r["low_usd"],
                "high_usd": r["high_usd"],
                "return_4w_pct": ret4_pct,
                "forecast_4w_p10_thb": fc10,
                "forecast_4w_p50_thb": fc50,
                "forecast_4w_p90_thb": fc90,
                "expected_return_4w_pct": exp_pct,
                "bullish_prob": bp,
                "signal": _signal_th(exp_pct, bp),
                "history": hist_map.get(pid, []),
            }
        )

    records.sort(key=lambda x: x["price_thb"], reverse=True)
    out_path = API_ART_DIR / "jp_cards_catalog.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False)
    print(f"Exported JP catalog: {len(records):,} cards ({out_path.stat().st_size / 1e6:.2f} MB)")
    return len(records)


def main() -> None:
    t0 = time.perf_counter()
    API_ART_DIR.mkdir(parents=True, exist_ok=True)
    export_thai_catalog(max_cards=3000)
    export_jp_catalog(max_cards=1200)
    for src in [
        TH_ART_DIR / "metadata_thai.json",
        JP_ART_DIR / "metadata_jp.json",
        TH_ART_DIR / "grading_roi_top_cards.csv",
    ]:
        if src.exists():
            shutil.copy2(src, API_ART_DIR / src.name)
    print(f"Done exporting API catalogs in {time.perf_counter() - t0:.1f}s -> {API_ART_DIR}")


if __name__ == "__main__":
    main()
