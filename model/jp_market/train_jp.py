"""
Dedicated Japanese (JP) Pokémon TCG Quantile ML Training Pipeline (v1.0).

Trained 100% on REAL 68-week Japanese weekly history (`jp_weekly_history_2025_2026.csv.gz`
from TCGCSV Category 85: 454,197 rows, 7,580 JP cards, 54 JP sets, 2025-01 -> 2026-04),
enriched with:
  - Real daily JPY/THB & USD/THB FX rates (`fx_daily.csv`)
  - Real TickerMint Pokémon 100 Macro Index (`tickermint_pokemon_index.csv`)
  - Real JP Bid-Ask Spread (`(high_price_usd - low_price_usd) / market_price_usd` — 98.5% non-zero)
  - Time-Decayed Weighted Median & MAD + Stale-Price Censoring Indicators
  - Collectibility & Secret-Rare Number Features (`is_iconic_pokemon`, `is_trainer_waifu`, `card_num_ratio`)
  - 3-Fold Expanding Walk-Forward Purged Backtest + Liquidity-Stratified CQR
  - Unseen-Set Cold-Start JP Fair-Value Quantile Model (`GroupShuffleSplit` by `jp_set_code`)
  - Final Production Model Refit on all 68 real weeks!

Usage:
    python model/jp_market/train_jp.py
"""

from __future__ import annotations

import json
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
    parse_card_number_features,
)
from model.thai_market.set_mapping import normalize_rarity
from model.thai_market.validation import (
    LiquidityStratifiedCQR,
    enforce_non_crossing,
    evaluate_quantile_predictions,
    expanding_walk_forward_purged_splits,
)

TH_DATA_DIR = MODEL_DIR / "data" / "thai_market"
ARTIFACTS_DIR = MODEL_DIR / "artifacts" / "jp_market"

HORIZON_WEEKS = 4
WARMUP_WEEKS = 6
BULLISH_THRESHOLD = 0.05

JP_FEATURES: List[str] = [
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
    "jp_rel_spread",
    "jp_spread_change_4w",
    "log1p_days_since_last_sale",
    "is_right_censored",
    "comp_confidence_weight",
    "fx_thb_jpy_ret_14d",
    "fx_thb_usd_ret_14d",
    "fx_thb_jpy_ret_30d",
    "fx_thb_jpy_zscore_90d",
    "fx_thb_usd_zscore_90d",
    "macro_idx_ret_14d",
    "macro_idx_ret_30d",
    "macro_idx_dd_from_peak",
    "card_age_years",
    "is_post_release_decay_window",
    "card_num_ratio",
    "is_secret_rare_number",
    "is_iconic_pokemon",
    "is_trainer_waifu",
    "rarity_te",
    "set_te",
]


def load_real_jp_panel(df_fx: pd.DataFrame, df_tm: pd.DataFrame, min_median_thb: float = 50.0) -> pd.DataFrame:
    df = pd.read_csv(TH_DATA_DIR / "jp_weekly_history_2025_2026.csv.gz")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["rel_dt"] = pd.to_datetime(df["jp_release_date"], errors="coerce")
    df = df.dropna(subset=["date", "market_price_thb"]).sort_values(["product_id", "date"]).reset_index(drop=True)

    # Filter to investable JP cards (median >= ฿50) so ฿5 bulk doesn't dilute chase SAR/SR/UR signals
    med_p = df.groupby("product_id")["market_price_thb"].transform("median")
    df = df[med_p >= min_median_thb].copy()

    df["rarity_std"] = df["rarity"].apply(normalize_rarity)
    df["jp_set_code"] = df["jp_set_code"].fillna("UNK").astype(str).str.strip()
    num_feats = parse_card_number_features(df["card_number"])
    col_flags = extract_collectibility_flags(df["name_en"])
    df = pd.concat([df, num_feats, col_flags], axis=1)

    frames: List[pd.DataFrame] = []
    for pid, grp in df.groupby("product_id"):
        if len(grp) < 14:
            continue
        grp = grp.sort_values("date").reset_index(drop=True)
        # Activity proxy: non-zero week-over-week marketPrice movement
        p_diff = grp["market_price_usd"].diff().abs().fillna(0.0)
        qty_proxy = np.where(p_diff > 0.01, 2.0, 0.0)

        td = compute_time_decayed_series_features(grp["date"], grp["market_price_thb"], pd.Series(qty_proxy))
        out = pd.concat(
            [
                grp[
                    [
                        "date",
                        "product_id",
                        "jp_set_code",
                        "rarity_std",
                        "card_num_ratio",
                        "is_secret_rare_number",
                        "is_iconic_pokemon",
                        "is_trainer_waifu",
                    ]
                ].reset_index(drop=True),
                grp[["market_price_thb"]].rename(columns={"market_price_thb": "price_thb"}).reset_index(drop=True),
                td,
            ],
            axis=1,
        )

        rel_sp = (
            (grp["high_price_usd"] - grp["low_price_usd"])
            / grp["market_price_usd"].clip(lower=0.05)
        ).fillna(0.50).clip(0.0, 4.0)
        out["jp_rel_spread"] = rel_sp.to_numpy()
        out["jp_spread_change_4w"] = rel_sp.diff(4).fillna(0.0).clip(-2.0, 2.0).to_numpy()
        out["card_age_years"] = ((grp["date"] - grp["rel_dt"]).dt.days / 365.25).fillna(1.5).clip(0.0, 20.0).to_numpy()
        out["is_post_release_decay_window"] = (out["card_age_years"] <= 0.18).astype(float)

        out["target_price_thb"] = out["price_thb"].shift(-HORIZON_WEEKS)
        out["target_end_date"] = out["date"].shift(-HORIZON_WEEKS)
        out["target_log_return_4w"] = np.log(out["target_price_thb"] / out["price_thb"])

        out = out.iloc[WARMUP_WEEKS:].copy()
        frames.append(out)

    panel = pd.concat(frames, ignore_index=True)
    panel = merge_causal_fx(panel, df_fx, date_col="date")
    panel = merge_causal_macro_index(panel, df_tm, date_col="date")
    panel = panel.dropna(subset=["target_log_return_4w", "target_end_date"]).copy()
    panel = panel[panel["target_log_return_4w"].between(-1.2, 1.2)].reset_index(drop=True)
    panel["target_bullish"] = (panel["target_log_return_4w"] >= np.log(1.0 + BULLISH_THRESHOLD)).astype(int)
    return panel


def fit_jp_te(df_tr: pd.DataFrame, m: float = 15.0) -> dict:
    cl = (
        df_tr.groupby("product_id")
        .agg(lp=("log_price_thb_t", "mean"), rarity_std=("rarity_std", "first"), jp_set_code=("jp_set_code", "first"))
        .reset_index()
    )
    gm = float(cl["lp"].mean())

    def _eb(col: str) -> Dict[str, float]:
        g = cl.groupby(col)["lp"].agg(["count", "mean"])
        sm = (g["count"] * g["mean"] + m * gm) / (g["count"] + m)
        return {str(k): round(float(v), 5) for k, v in sm.items()}

    return {"grand_mean": round(gm, 5), "rarity_te": _eb("rarity_std"), "set_te": _eb("jp_set_code")}


def apply_jp_te(df: pd.DataFrame, enc: dict) -> pd.DataFrame:
    out = df.copy()
    gm = enc["grand_mean"]
    out["rarity_te"] = out["rarity_std"].astype(str).map(enc["rarity_te"]).fillna(gm)
    out["set_te"] = out["jp_set_code"].astype(str).map(enc["set_te"]).fillna(gm)
    return out


def main() -> None:
    t0 = time.perf_counter()
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    df_fx = pd.read_csv(TH_DATA_DIR / "fx_daily.csv")
    df_tm = pd.read_csv(TH_DATA_DIR / "tickermint_pokemon_index.csv")

    print("=== 1. Building Real 68-Week JP Weekly Panel (TCGCSV Cat 85, >= ฿50) ===")
    panel = load_real_jp_panel(df_fx, df_tm, min_median_thb=50.0)
    print(
        f"  JP Real Supervised Rows: {len(panel):,} | Unique JP Cards: {panel['product_id'].nunique():,} | "
        f"JP Sets: {panel['jp_set_code'].nunique()} | Range: {panel['date'].min().date()} -> {panel['date'].max().date()}"
    )

    print("\n=== 2. 3-Fold Expanding Walk-Forward Purged Backtest (Real JP Data) ===")
    folds = expanding_walk_forward_purged_splits(panel, n_folds=3, val_weeks=8, cal_weeks=8, embargo_days=7)
    fold_results = []
    last_fold_benchmarks = []
    last_bull_metrics = {}
    last_cqr = None

    for fname, df_tr_raw, df_cal_raw, df_vl_raw, finfo in folds:
        enc = fit_jp_te(df_tr_raw)
        df_tr = apply_jp_te(df_tr_raw, enc)
        df_cal = apply_jp_te(df_cal_raw, enc)
        df_vl = apply_jp_te(df_vl_raw, enc)

        X_tr, y_tr = df_tr[JP_FEATURES].to_numpy(np.float32), df_tr["target_log_return_4w"].to_numpy(np.float32)
        X_cal, y_cal = df_cal[JP_FEATURES].to_numpy(np.float32), df_cal["target_log_return_4w"].to_numpy(np.float32)
        X_vl, y_vl = df_vl[JP_FEATURES].to_numpy(np.float32), df_vl["target_log_return_4w"].to_numpy(np.float32)
        p_vl = df_vl["price_thb"].to_numpy(np.float64)
        d_cal = df_cal["days_since_last_sale"].to_numpy(np.float64)
        d_vl = df_vl["days_since_last_sale"].to_numpy(np.float64)

        cal_p, vl_p = {}, {}
        for alpha, qk in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
            m = lgb.LGBMRegressor(
                objective="quantile",
                alpha=alpha,
                n_estimators=400,
                learning_rate=0.035,
                num_leaves=31,
                min_child_samples=50,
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
            cal_p[qk] = m.predict(X_cal)
            vl_p[qk] = m.predict(X_vl)

        # Hybrid Blend (0.65 LightGBM + 0.35 Ridge) for JP P50 leveraging +0.256 linear momentum!
        ridge_f = Pipeline([("sc", StandardScaler()), ("r", Ridge(alpha=200.0))]).fit(np.nan_to_num(X_tr), y_tr)
        r_cal = ridge_f.predict(np.nan_to_num(X_cal))
        r_vl = ridge_f.predict(np.nan_to_num(X_vl))
        cal_p50_hyb = 0.65 * cal_p["p50"] + 0.35 * r_cal
        vl_p50_hyb = 0.65 * vl_p["p50"] + 0.35 * r_vl

        v_cal = df_cal["td_mad_30d"].to_numpy(np.float64)
        v_vl = df_vl["td_mad_30d"].to_numpy(np.float64)
        cqr = LiquidityStratifiedCQR(target_coverage=0.80, sparse_days_threshold=14.0).fit(
            y_cal, cal_p["p10"], cal_p["p90"], d_cal, cal_dates=df_cal["date"], vol_cal=v_cal
        )
        q10_c, q50_c, q90_c = cqr.transform(vl_p["p10"], vl_p50_hyb, vl_p["p90"], d_vl, vol_test=v_vl)

        res_lgb = evaluate_quantile_predictions(f"Hybrid JP (0.65 LGBM + 0.35 Ridge) + CQR ({fname})", y_vl, p_vl, q10_c, q50_c, q90_c, d_vl)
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
            "rw_p50_mdape_pct": res_rw["p50_mdape_pct"],
        })

        if fname == folds[-1][0]:
            res_ridge = evaluate_quantile_predictions("Ridge Linear Momentum (JP)", y_vl, p_vl, r_vl + h10, r_vl, r_vl + h90, d_vl)
            q10_pure, q50_pure, q90_pure = cqr.transform(vl_p["p10"], vl_p["p50"], vl_p["p90"], d_vl)
            res_lgb_pure = evaluate_quantile_predictions("LightGBM Pure JP Quantile + CQR", y_vl, p_vl, q10_pure, q50_pure, q90_pure, d_vl)
            last_fold_benchmarks = [res_lgb, res_lgb_pure, res_ridge, res_rw]
            last_cqr = cqr

            bull = lgb.LGBMClassifier(
                n_estimators=220, learning_rate=0.04, num_leaves=31, min_child_samples=50,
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

    # ── 3. Unseen JP Sets Cold-Start Fair Value ──────────────────────────
    print("\n=== 3. Unseen JP Sets Cold-Start Fair Value (GroupShuffleSplit by jp_set_code) ===")
    jp_latest = panel.sort_values("date").groupby("product_id").last().reset_index()
    fv_feats = ["card_age_years", "card_num_ratio", "is_secret_rare_number", "is_iconic_pokemon", "is_trainer_waifu", "jp_rel_spread", "rarity_te"]
    gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
    tr_i, vl_i = next(gss.split(jp_latest, groups=jp_latest["jp_set_code"]))
    fv_tr_raw, fv_vl_raw = jp_latest.iloc[tr_i], jp_latest.iloc[vl_i]
    enc_fv = fit_jp_te(fv_tr_raw)
    fv_tr, fv_vl = apply_jp_te(fv_tr_raw, enc_fv), apply_jp_te(fv_vl_raw, enc_fv)

    fv_models = {}
    for alpha, qk in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
        fv_models[qk] = lgb.LGBMRegressor(
            objective="quantile", alpha=alpha, n_estimators=200, learning_rate=0.04,
            num_leaves=31, min_child_samples=20, random_state=42, n_jobs=-1, verbose=-1
        ).fit(fv_tr[fv_feats].to_numpy(np.float32), fv_tr["log_price_thb_t"].to_numpy(np.float32))
    fq10, fq50, fq90 = enforce_non_crossing(
        fv_models["p10"].predict(fv_vl[fv_feats].to_numpy(np.float32)),
        fv_models["p50"].predict(fv_vl[fv_feats].to_numpy(np.float32)),
        fv_models["p90"].predict(fv_vl[fv_feats].to_numpy(np.float32)),
    )
    y_fv = fv_vl["log_price_thb_t"].to_numpy()
    fv_metrics = {
        "unseen_jp_sets": int(fv_vl["jp_set_code"].nunique()),
        "n_unseen_cards": int(len(fv_vl)),
        "p50_mdape_pct": round(float(np.median(np.abs(np.exp(y_fv) - np.exp(fq50)) / np.exp(y_fv)) * 100.0), 2),
        "p10_p90_coverage_pct": round(float(np.mean((y_fv >= fq10) & (y_fv <= fq90)) * 100.0), 1),
    }
    print(f"  Unseen JP Sets Fair Value: {fv_metrics}")

    # ── 4. Refit Final Production JP Models on Full 68 Real Weeks ────────
    print("\n=== 4. Refitting Final Production JP Models on Full 68 Real Weeks ===")
    enc_full = fit_jp_te(panel)
    panel_full = apply_jp_te(panel, enc_full)
    X_all = panel_full[JP_FEATURES].to_numpy(np.float32)
    y_all = panel_full["target_log_return_4w"].to_numpy(np.float32)

    final_q = {}
    for alpha, qk in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
        final_q[qk] = lgb.LGBMRegressor(
            objective="quantile", alpha=alpha, n_estimators=260, learning_rate=0.035,
            num_leaves=31, min_child_samples=50, subsample=0.8, colsample_bytree=0.8,
            reg_alpha=1.5, reg_lambda=8.0, random_state=42, n_jobs=-1, verbose=-1
        ).fit(X_all, y_all)

    final_ridge = Pipeline([("sc", StandardScaler()), ("r", Ridge(alpha=200.0))]).fit(np.nan_to_num(X_all), y_all)
    final_bull = lgb.LGBMClassifier(
        n_estimators=220, learning_rate=0.04, num_leaves=31, min_child_samples=50,
        subsample=0.8, colsample_bytree=0.8, class_weight="balanced", random_state=42, n_jobs=-1, verbose=-1
    ).fit(X_all, panel_full["target_bullish"].to_numpy(np.int32))

    bundle_path = ARTIFACTS_DIR / "lgbm_jp_quantile.joblib"
    joblib.dump(
        {
            "forecast_p10": final_q["p10"],
            "forecast_p50": final_q["p50"],
            "forecast_p90": final_q["p90"],
            "ridge_p50": final_ridge,
            "hybrid_weights": {"lgbm": 0.65, "ridge": 0.35},
            "bullish_clf": final_bull,
            "coldstart_quantile": fv_models,
            "cqr_calibrator": last_cqr,
            "encoder": enc_full,
            "features": JP_FEATURES,
        },
        bundle_path,
        compress=3,
    )

    gains = final_q["p50"].booster_.feature_importance(importance_type="gain")
    tot_g = float(gains.sum()) or 1.0
    top_imp = [
        {"feature": f, "importance_pct": round(float(g) / tot_g * 100.0, 2)}
        for f, g in sorted(zip(JP_FEATURES, gains), key=lambda x: x[1], reverse=True)[:12]
    ]

    meta = {
        "version": "1.0.0-jp-pokemon-tcg",
        "data_source": "100% Real TCGCSV Cat 85 Weekly History (2025-2026) + Frankfurter FX + TickerMint Macro",
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "total_rows": int(len(panel_full)),
        "unique_cards": int(panel_full["product_id"].nunique()),
        "unique_sets": int(panel_full["jp_set_code"].nunique()),
        "date_range": f"{panel_full['date'].min().date()} -> {panel_full['date'].max().date()}",
        "walk_forward_folds": fold_results,
        "latest_fold_benchmarks": last_fold_benchmarks,
        "bullish_classifier": last_bull_metrics,
        "coldstart_unseen_jp_sets": fv_metrics,
        "cqr_calibrator": last_cqr.to_dict() if last_cqr else {},
        "feature_importance_p50": top_imp,
    }
    with open(ARTIFACTS_DIR / "metadata_jp.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"Saved dedicated JP artifacts in {meta['elapsed_sec']}s -> {ARTIFACTS_DIR}")


if __name__ == "__main__":
    main()
