"""
Upgraded English (EN) Pokémon TCG Quantile ML Training Pipeline (v2.0).

Fixes & Upgrades over legacy_en/train.py:
  1. Zero-Leakage Cold-Start Evaluation: Uses GroupShuffleSplit by `card_variant_id`
     (fixing the previous bug where train & val shared the same cards).
  2. True 8-Week Warmup Drop: Actually drops initial 8 warmup weeks per card so
     zero-padded rolling features do not pollute training.
  3. Illiquidity & Censoring Awareness: Replaces naive rolling MAs with Time-Decayed
     Liquidity-Weighted Median & MAD, `days_since_last_sale`, and `is_right_censored`
     (handling the 84-94% zero-sale weeks in medium/low_sales cards).
  4. Modern Multi-Year Data + Real FX + Macro Regime: Combines 2023-2024 TCGplayer
     52W panel with real 2025-2026 TCGCSV EN weekly history (152k rows), causal daily
     USD/THB FX (replacing hardcoded 34.5), and TickerMint Pokémon 100 Macro Index.
  5. Quantile Regression (P10 / P50 / P90) + Early Stopping + Non-Crossing +
     Liquidity-Stratified CQR + 3-Fold Expanding Walk-Forward Purged Backtest +
     Final Production Refit.

Usage:
    python model/en_market/train_en.py
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import Dict, List

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR.parent
REPO_DIR = MODEL_DIR.parent
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from model.thai_market.features import (
    compute_time_decayed_series_features,
    extract_collectibility_flags,
    merge_causal_fx,
    merge_causal_macro_index,
)
from model.thai_market.set_mapping import normalize_rarity
from model.thai_market.validation import (
    LiquidityStratifiedCQR,
    enforce_non_crossing,
    evaluate_quantile_predictions,
    expanding_walk_forward_purged_splits,
    pinball_loss,
)

DATA_DIR = MODEL_DIR / "data"
TH_DATA_DIR = DATA_DIR / "thai_market"
ARTIFACTS_DIR = MODEL_DIR / "artifacts" / "en_market"

HORIZON_WEEKS = 4
WARMUP_WEEKS = 8
BULLISH_THRESHOLD = 0.05

EN_FEATURES: List[str] = [
    "log_price_thb_t",
    "return_1w",
    "return_2w",
    "return_4w",
    "return_8w",
    "price_to_td_med_14d",
    "price_to_td_med_45d",
    "td_mad_30d",
    "dist_from_90d_high",
    "rsi_4w",
    "log1p_days_since_last_sale",
    "is_right_censored",
    "log1p_sold_30d",
    "comp_confidence_weight",
    "bid_ask_spread_proxy",
    "fx_thb_usd_ret_14d",
    "fx_thb_usd_zscore_90d",
    "macro_idx_ret_14d",
    "macro_idx_ret_30d",
    "macro_idx_dd_from_peak",
    "card_age_years",
    "is_vintage",
    "is_holofoil",
    "is_iconic_pokemon",
    "popularity_rank_num",
    "rarity_te",
    "series_te",
]

FUNDAMENTAL_FEATURES: List[str] = [
    "card_age_years",
    "is_vintage",
    "is_holofoil",
    "is_iconic_pokemon",
    "popularity_rank_num",
    "rarity_te",
    "series_te",
]


def _parse_pop(val) -> float:
    if pd.isna(val):
        return 500.0
    m = re.search(r"(\d+)", str(val))
    return float(m.group(1)) if m else 500.0


def load_en_2023_2024_panel(df_fx: pd.DataFrame) -> pd.DataFrame:
    cards = pd.read_csv(DATA_DIR / "pokemon_cards.csv")
    cards["id"] = cards["id"].astype(str).str.strip()
    cards["release_dt"] = pd.to_datetime(cards["release_date"], errors="coerce")
    cards["popularity_rank_num"] = cards["popularity_rank"].apply(_parse_pop)
    cards["rarity_std"] = cards["rarity"].apply(normalize_rarity)
    cards["series"] = cards["series"].fillna("Unknown").astype(str).str.strip()
    flags = extract_collectibility_flags(cards["name"])
    cards["is_iconic_pokemon"] = flags["is_iconic_pokemon"]
    meta_map = cards.set_index("id").to_dict(orient="index")

    fx = df_fx.copy()
    fx["date"] = pd.to_datetime(fx["date"])
    fx_map = dict(zip(fx["date"], fx["usd_to_thb"]))
    def_fx = float(fx["usd_to_thb"].median())

    csv_files = sorted((DATA_DIR / "price_history").rglob("*.csv"))
    frames: List[pd.DataFrame] = []
    for fpath in csv_files:
        stem = fpath.stem
        cid, var = stem.split("_", 1) if "_" in stem else (stem, "Holofoil")
        meta = meta_map.get(cid)
        if not meta:
            continue
        try:
            df = pd.read_csv(fpath)
        except Exception:
            continue
        if len(df) < 16 or "price" not in df.columns or "end_date" not in df.columns:
            continue
        df["price"] = pd.to_numeric(df["price"], errors="coerce")
        df["quantity_sold"] = pd.to_numeric(df.get("quantity_sold", 0), errors="coerce").fillna(0.0)
        df["date"] = pd.to_datetime(df["end_date"], errors="coerce")
        df = df.dropna(subset=["date", "price"]).sort_values("date").reset_index(drop=True)
        df = df[df["price"] >= 0.25].copy()
        if len(df) < 16:
            continue

        usd_thb = df["date"].map(fx_map).ffill().bfill().fillna(def_fx)
        df["price_thb"] = df["price"] * usd_thb
        td = compute_time_decayed_series_features(df["date"], df["price_thb"], df["quantity_sold"])
        out = pd.concat([df[["date", "price_thb", "quantity_sold"]].reset_index(drop=True), td], axis=1)

        out["card_variant_id"] = stem
        out["rarity_std"] = meta["rarity_std"]
        out["series"] = meta["series"]
        out["card_age_years"] = ((out["date"] - meta["release_dt"]).dt.days / 365.25).fillna(5.0).clip(0.0, 30.0)
        out["is_vintage"] = (out["card_age_years"] >= 15.0).astype(float)
        out["is_holofoil"] = float("holo" in var.lower())
        out["is_iconic_pokemon"] = float(meta["is_iconic_pokemon"])
        out["popularity_rank_num"] = float(meta["popularity_rank_num"])
        out["bid_ask_spread_proxy"] = np.clip(0.06 + 1.8 * out["td_mad_30d"], 0.03, 0.80)
        out["target_price_thb"] = out["price_thb"].shift(-HORIZON_WEEKS)
        out["target_end_date"] = out["date"].shift(-HORIZON_WEEKS)
        out["target_log_return_4w"] = np.log(out["target_price_thb"] / out["price_thb"])

        # FIX: Actually drop initial 8 warmup weeks per card!
        out = out.iloc[WARMUP_WEEKS:].copy()
        frames.append(out)

    return pd.concat(frames, ignore_index=True)


def load_en_2025_2026_panel() -> pd.DataFrame:
    p_path = TH_DATA_DIR / "en_weekly_history_2025_2026.csv.gz"
    if not p_path.exists():
        return pd.DataFrame()
    df = pd.read_csv(p_path)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["rel_dt"] = pd.to_datetime(df["en_release_date"], errors="coerce")
    df = df.dropna(subset=["date", "market_price_thb"]).sort_values(["product_id", "date"]).reset_index(drop=True)

    # Focus on investable cards (median >= ฿80) to match 2023-2024 EN price distribution
    med_p = df.groupby("product_id")["market_price_thb"].transform("median")
    df = df[med_p >= 80.0].copy()

    # Join real 2025-2026 EN product metadata (name, rarity, iconic pokemon)
    prod_meta_path = TH_DATA_DIR / "en_2025_2026_products.csv"
    if prod_meta_path.exists():
        pm = pd.read_csv(prod_meta_path)
        pm["rarity_std"] = pm["rarity"].apply(normalize_rarity)
        pm["is_iconic_pokemon"] = extract_collectibility_flags(pm["name_en"])["is_iconic_pokemon"]
        df = df.merge(pm[["product_id", "rarity_std", "is_iconic_pokemon"]], on="product_id", how="left")
    else:
        df["rarity_std"] = "OTHER"
        df["is_iconic_pokemon"] = 0.0
    df["rarity_std"] = df["rarity_std"].fillna("OTHER")
    df["is_iconic_pokemon"] = df["is_iconic_pokemon"].fillna(0.0)

    frames: List[pd.DataFrame] = []
    for pid, grp in df.groupby("product_id"):
        if len(grp) < 16:
            continue
        grp = grp.sort_values("date").reset_index(drop=True)
        # Proxy sales activity from price change between weeks (TCGCSV has spread but not weekly vol)
        p_diff = grp["market_price_usd"].diff().abs().fillna(0.0)
        qty_proxy = np.where(p_diff > 0.01, 2.0, 0.0)
        td = compute_time_decayed_series_features(grp["date"], grp["market_price_thb"], pd.Series(qty_proxy))
        out = pd.concat([grp[["date", "market_price_thb"]].rename(columns={"market_price_thb": "price_thb"}), td], axis=1)
        out["quantity_sold"] = qty_proxy
        out["card_variant_id"] = f"tcgcsv_en_{pid}"
        out["rarity_std"] = str(grp["rarity_std"].iloc[0])
        out["series"] = grp["en_set_code"].fillna("SV_Modern").astype(str)
        out["card_age_years"] = ((out["date"] - grp["rel_dt"]).dt.days / 365.25).fillna(1.0).clip(0.0, 30.0)
        out["is_vintage"] = (out["card_age_years"] >= 15.0).astype(float)
        out["is_holofoil"] = grp["sub_type"].astype(str).str.lower().str.contains("holo").astype(float)
        out["is_iconic_pokemon"] = float(grp["is_iconic_pokemon"].iloc[0])
        out["popularity_rank_num"] = 250.0
        rel_sp = ((grp["high_price_usd"] - grp["low_price_usd"]) / grp["market_price_usd"].clip(lower=0.1)).fillna(0.25).clip(0.02, 2.0)
        out["bid_ask_spread_proxy"] = rel_sp.to_numpy()
        out["target_price_thb"] = out["price_thb"].shift(-HORIZON_WEEKS)
        out["target_end_date"] = out["date"].shift(-HORIZON_WEEKS)
        out["target_log_return_4w"] = np.log(out["target_price_thb"] / out["price_thb"])
        out = out.iloc[WARMUP_WEEKS:].copy()
        frames.append(out)

    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def fit_en_te(df_tr: pd.DataFrame, m: float = 20.0) -> dict:
    card_lvl = (
        df_tr.groupby("card_variant_id")
        .agg(lp=("log_price_thb_t", "mean"), rarity_std=("rarity_std", "first"), series=("series", "first"))
        .reset_index()
    )
    gm = float(card_lvl["lp"].mean())

    def _eb(col: str) -> Dict[str, float]:
        g = card_lvl.groupby(col)["lp"].agg(["count", "mean"])
        sm = (g["count"] * g["mean"] + m * gm) / (g["count"] + m)
        return {str(k): round(float(v), 5) for k, v in sm.items()}

    return {"grand_mean": round(gm, 5), "rarity_te": _eb("rarity_std"), "series_te": _eb("series")}


def apply_en_te(df: pd.DataFrame, enc: dict) -> pd.DataFrame:
    out = df.copy()
    gm = enc["grand_mean"]
    out["rarity_te"] = out["rarity_std"].astype(str).map(enc["rarity_te"]).fillna(gm)
    out["series_te"] = out["series"].astype(str).map(enc["series_te"]).fillna(gm)
    return out


def main() -> None:
    t0 = time.perf_counter()
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    df_fx = pd.read_csv(TH_DATA_DIR / "fx_daily.csv")
    df_tm = pd.read_csv(TH_DATA_DIR / "tickermint_pokemon_index.csv")

    print("=== 1. Building Upgraded Multi-Year EN Panel (2023-2026) ===")
    p_old = load_en_2023_2024_panel(df_fx)
    p_new = load_en_2025_2026_panel()
    panel = pd.concat([p_old, p_new], ignore_index=True)
    panel = merge_causal_fx(panel, df_fx, date_col="date")
    panel = merge_causal_macro_index(panel, df_tm, date_col="date")
    panel = panel.dropna(subset=["target_log_return_4w", "target_end_date"]).copy()
    panel = panel[panel["target_log_return_4w"].between(-1.2, 1.2)].reset_index(drop=True)
    panel["target_bullish"] = (panel["target_log_return_4w"] >= np.log(1.0 + BULLISH_THRESHOLD)).astype(int)
    print(
        f"  EN Total Supervised Rows: {len(panel):,} (2023-2024: {len(p_old):,} | 2025-2026: {len(p_new):,}) | "
        f"Unique Cards: {panel['card_variant_id'].nunique():,} | Range: {panel['date'].min().date()} -> {panel['date'].max().date()}"
    )

    print("\n=== 2. 3-Fold Expanding Walk-Forward Purged Backtest ===")
    folds = expanding_walk_forward_purged_splits(panel, n_folds=3, val_weeks=8, cal_weeks=8, embargo_days=7)
    fold_results = []
    last_fold_benchmarks = []
    last_bull_metrics = {}
    last_cqr = None

    for fname, df_tr_raw, df_cal_raw, df_vl_raw, finfo in folds:
        enc = fit_en_te(df_tr_raw)
        df_tr = apply_en_te(df_tr_raw, enc)
        df_cal = apply_en_te(df_cal_raw, enc)
        df_vl = apply_en_te(df_vl_raw, enc)

        X_tr, y_tr = df_tr[EN_FEATURES].to_numpy(np.float32), df_tr["target_log_return_4w"].to_numpy(np.float32)
        X_cal, y_cal = df_cal[EN_FEATURES].to_numpy(np.float32), df_cal["target_log_return_4w"].to_numpy(np.float32)
        X_vl, y_vl = df_vl[EN_FEATURES].to_numpy(np.float32), df_vl["target_log_return_4w"].to_numpy(np.float32)
        p_vl = df_vl["price_thb"].to_numpy(np.float64)
        d_cal = df_cal["days_since_last_sale"].to_numpy(np.float64)
        d_vl = df_vl["days_since_last_sale"].to_numpy(np.float64)

        q_models = {}
        cal_p, vl_p = {}, {}
        for alpha, qk in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
            m = lgb.LGBMRegressor(
                objective="quantile",
                alpha=alpha,
                n_estimators=400,
                learning_rate=0.035,
                num_leaves=31,
                min_child_samples=60,
                subsample=0.8,
                colsample_bytree=0.8,
                reg_alpha=1.5,
                reg_lambda=8.0,
                random_state=42,
                n_jobs=-1,
                verbose=-1,
            )
            m.fit(
                X_tr,
                y_tr,
                eval_set=[(X_cal, y_cal)],
                callbacks=[lgb.early_stopping(35, verbose=False)],
            )
            q_models[qk] = m
            cal_p[qk] = m.predict(X_cal)
            vl_p[qk] = m.predict(X_vl)

        v_cal = df_cal["td_mad_30d"].to_numpy(np.float64)
        v_vl = df_vl["td_mad_30d"].to_numpy(np.float64)
        cqr = LiquidityStratifiedCQR(target_coverage=0.80, sparse_days_threshold=14.0).fit(
            y_cal, cal_p["p10"], cal_p["p90"], d_cal, cal_dates=df_cal["date"], vol_cal=v_cal
        )
        q10_c, q50_c, q90_c = cqr.transform(vl_p["p10"], vl_p["p50"], vl_p["p90"], d_vl, vol_test=v_vl)

        res_lgb = evaluate_quantile_predictions(f"LightGBM EN Quantile + CQR ({fname})", y_vl, p_vl, q10_c, q50_c, q90_c, d_vl)
        h10, h90 = float(np.percentile(y_tr, 10)), float(np.percentile(y_tr, 90))
        res_rw = evaluate_quantile_predictions(f"Naive Random Walk ({fname})", y_vl, p_vl, np.full_like(y_vl, h10), np.zeros_like(y_vl), np.full_like(y_vl, h90), d_vl)

        fold_results.append({
            "fold": fname,
            **finfo,
            "n_val": int(len(df_vl)),
            "lgb_pinball": res_lgb["mean_pinball"],
            "rw_pinball": res_rw["mean_pinball"],
            "lgb_winkler": res_lgb["winkler_score"],
            "rw_winkler": res_rw["winkler_score"],
            "lgb_coverage_pct": res_lgb["coverage_all_pct"],
            "lgb_p50_mdape_pct": res_lgb["p50_mdape_pct"],
        })

        if fname == folds[-1][0]:
            ridge = Pipeline([("sc", StandardScaler()), ("r", Ridge(alpha=200.0))]).fit(np.nan_to_num(X_tr), y_tr)
            r_pred = ridge.predict(np.nan_to_num(X_vl))
            res_ridge = evaluate_quantile_predictions("Ridge Linear Momentum", y_vl, p_vl, r_pred + h10, r_pred, r_pred + h90, d_vl)
            last_fold_benchmarks = [res_lgb, res_rw, res_ridge]
            last_cqr = cqr

            bull = lgb.LGBMClassifier(
                n_estimators=220, learning_rate=0.04, num_leaves=31, min_child_samples=60,
                subsample=0.8, colsample_bytree=0.8, class_weight="balanced", random_state=42, n_jobs=-1, verbose=-1
            ).fit(X_tr, df_tr["target_bullish"].to_numpy(np.int32))
            bp = bull.predict_proba(X_vl)[:, 1]
            yb = df_vl["target_bullish"].to_numpy(np.int32)
            last_bull_metrics = {
                "roc_auc": round(float(roc_auc_score(yb, bp)), 4),
                "pr_auc": round(float(average_precision_score(yb, bp)), 4),
                "val_bullish_rate_pct": round(float(yb.mean() * 100.0), 1),
            }

    print(pd.DataFrame(fold_results).to_string(index=False))

    # ── 3. Zero-Leakage Cold-Start Evaluation (GroupShuffleSplit by card_variant_id!) ─
    print("\n=== 3. Zero-Leakage Cold-Start Evaluation (Unseen Cards GroupShuffleSplit) ===")
    card_latest = panel.sort_values("date").groupby("card_variant_id").last().reset_index()
    gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
    cs_tr_idx, cs_vl_idx = next(gss.split(card_latest, groups=card_latest["card_variant_id"]))
    cs_tr_raw, cs_vl_raw = card_latest.iloc[cs_tr_idx], card_latest.iloc[cs_vl_idx]
    enc_cs = fit_en_te(cs_tr_raw)
    cs_tr = apply_en_te(cs_tr_raw, enc_cs)
    cs_vl = apply_en_te(cs_vl_raw, enc_cs)
    assert len(set(cs_tr["card_variant_id"]) & set(cs_vl["card_variant_id"])) == 0

    cs_models = {}
    for alpha, qk in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
        m = lgb.LGBMRegressor(
            objective="quantile", alpha=alpha, n_estimators=200, learning_rate=0.04,
            num_leaves=31, min_child_samples=20, random_state=42, n_jobs=-1, verbose=-1
        ).fit(cs_tr[FUNDAMENTAL_FEATURES].to_numpy(np.float32), cs_tr["log_price_thb_t"].to_numpy(np.float32))
        cs_models[qk] = m
    cq10, cq50, cq90 = enforce_non_crossing(
        cs_models["p10"].predict(cs_vl[FUNDAMENTAL_FEATURES].to_numpy(np.float32)),
        cs_models["p50"].predict(cs_vl[FUNDAMENTAL_FEATURES].to_numpy(np.float32)),
        cs_models["p90"].predict(cs_vl[FUNDAMENTAL_FEATURES].to_numpy(np.float32)),
    )
    y_cs = cs_vl["log_price_thb_t"].to_numpy()
    cs_metrics = {
        "n_unseen_cards": int(len(cs_vl)),
        "p50_rmse_log": round(float(np.sqrt(np.mean((y_cs - cq50) ** 2))), 4),
        "p50_mdape_pct": round(float(np.median(np.abs(np.exp(y_cs) - np.exp(cq50)) / np.exp(y_cs)) * 100.0), 2),
        "p10_p90_coverage_pct": round(float(np.mean((y_cs >= cq10) & (y_cs <= cq90)) * 100.0), 1),
    }
    print(f"  Unseen Cards Cold-Start: {cs_metrics}")

    # ── 4. Refit Final Production EN Models on Full Supervised Panel ─────
    print("\n=== 4. Refitting Final Production EN Models on Full 2023-2026 Panel ===")
    enc_full = fit_en_te(panel)
    panel_full = apply_en_te(panel, enc_full)
    X_all = panel_full[EN_FEATURES].to_numpy(np.float32)
    y_all = panel_full["target_log_return_4w"].to_numpy(np.float32)

    final_q = {}
    for alpha, qk in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
        final_q[qk] = lgb.LGBMRegressor(
            objective="quantile", alpha=alpha, n_estimators=260, learning_rate=0.035,
            num_leaves=31, min_child_samples=60, subsample=0.8, colsample_bytree=0.8,
            reg_alpha=1.5, reg_lambda=8.0, random_state=42, n_jobs=-1, verbose=-1
        ).fit(X_all, y_all)

    final_bull = lgb.LGBMClassifier(
        n_estimators=220, learning_rate=0.04, num_leaves=31, min_child_samples=60,
        subsample=0.8, colsample_bytree=0.8, class_weight="balanced", random_state=42, n_jobs=-1, verbose=-1
    ).fit(X_all, panel_full["target_bullish"].to_numpy(np.int32))

    bundle_path = ARTIFACTS_DIR / "lgbm_en_quantile.joblib"
    joblib.dump(
        {
            "forecast_p10": final_q["p10"],
            "forecast_p50": final_q["p50"],
            "forecast_p90": final_q["p90"],
            "bullish_clf": final_bull,
            "coldstart_quantile": cs_models,
            "cqr_calibrator": last_cqr,
            "encoder": enc_full,
            "features": EN_FEATURES,
        },
        bundle_path,
        compress=3,
    )

    gains = final_q["p50"].booster_.feature_importance(importance_type="gain")
    tot_g = float(gains.sum()) or 1.0
    top_imp = [
        {"feature": f, "importance_pct": round(float(g) / tot_g * 100.0, 2)}
        for f, g in sorted(zip(EN_FEATURES, gains), key=lambda x: x[1], reverse=True)[:12]
    ]

    meta = {
        "version": "2.0.0-en-pokemon-tcg",
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "total_rows": int(len(panel_full)),
        "unique_cards": int(panel_full["card_variant_id"].nunique()),
        "date_range": f"{panel_full['date'].min().date()} -> {panel_full['date'].max().date()}",
        "warmup_weeks_dropped": WARMUP_WEEKS,
        "walk_forward_folds": fold_results,
        "latest_fold_benchmarks": last_fold_benchmarks,
        "bullish_classifier": last_bull_metrics,
        "coldstart_unseen_cards": cs_metrics,
        "cqr_calibrator": last_cqr.to_dict() if last_cqr else {},
        "feature_importance_p50": top_imp,
    }
    with open(ARTIFACTS_DIR / "metadata_en.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"Saved upgraded EN artifacts in {meta['elapsed_sec']}s -> {ARTIFACTS_DIR}")


if __name__ == "__main__":
    main()
