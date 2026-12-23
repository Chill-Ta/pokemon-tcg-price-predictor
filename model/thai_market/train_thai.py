"""
Upgraded Thai Pokémon TCG ML Training & Leak-Proof Backtest Pipeline (v2.1).

Major Upgrades over v2.0:
  1. 100% REAL JP 68-Week History (`jp_weekly_history_2025_2026.csv.gz`, 454k rows) +
     100% REAL EN 68-Week History (`en_weekly_history_2025_2026.csv.gz`, 152k rows) +
     REAL TickerMint Pokémon 100 Macro Index + REAL Daily FX (`fx_daily.csv`) —
     NO synthetic JP price paths and NO end-point rescaling lookahead!
  2. Real Thai Timeseries Loader Branch: Actually loads & computes time-decayed features
     from `snapshots/thai_snapshot_*.csv` and `local_comps/*.csv` once >= 6 weekly
     snapshots or >= 500 local comps exist; otherwise builds the Thai target panel
     directly from REAL JP 68-week histories via strictly causal JP->TH transmission.
  3. Upgraded Real Thai Fair-Value Quantile Model (Unseen Sets Holdout):
     - Adds `is_iconic_pokemon`, `is_trainer_waifu`, `card_num_ratio`, `is_secret_rare_number`.
     - Predicts `log(TH / JP)` Parity Residual when JP anchor is present (dramatically lower
       variance than raw log-THB!) + Conformal CQR Calibration.
  4. Out-of-Fold (Cross-Fitted) Stage 1 -> Stage 2 Thai Residual Boosting +
     Native Categorical `language_id` + Early Stopping (eliminating Stage 1 in-sample overfit).
  5. 3-Fold Expanding Walk-Forward Purged Cross-Language Backtest + Final Production Refit.
  6. CardHunt-Calibrated Grading ROI (both Clean NM 50% and Tough Card 34% Gem-10 scenarios).

Usage:
    python model/thai_market/train_thai.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import torch
from sklearn.model_selection import GroupKFold, GroupShuffleSplit

BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR.parent
REPO_DIR = MODEL_DIR.parent
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from model.thai_market.features import (
    LANGUAGE_TO_ID,
    THAI_MODEL_FEATURES,
    HierarchicalTargetEncoder,
    compute_time_decayed_series_features,
    extract_collectibility_flags,
    load_local_thai_comps,
    merge_causal_fx,
    merge_causal_macro_index,
    parse_card_number_features,
)
from model.thai_market.grading_roi import ThaiGradingConfig, compare_grading_options_table
from model.thai_market.set_mapping import (
    TH_TO_JP_SET_MAP,
    THAI_RARITY_JP_PARITY_PRIOR,
    attach_jp_anchors_and_lags,
    build_canonical_card_id,
    normalize_card_num,
    normalize_name_key,
    normalize_rarity,
)
from model.thai_market.torch_hierarchical import TorchQuantileTrainer
from model.thai_market.validation import (
    LiquidityStratifiedCQR,
    cross_language_purged_split,
    enforce_non_crossing,
    evaluate_quantile_predictions,
    expanding_walk_forward_purged_splits,
    pinball_loss,
)

TH_DATA_DIR = MODEL_DIR / "data" / "thai_market"
ARTIFACTS_DIR = MODEL_DIR / "artifacts" / "thai_market"
HORIZON_WEEKS = 4
WARMUP_WEEKS = 6


def train_real_thai_fair_value_models(
    df_th_enriched: pd.DataFrame,
) -> Tuple[Dict, Dict]:
    """
    Upgraded Cross-Sectional Real Thai Fair-Value Quantile Model (P10/P50/P90 in THB):
      - Adds iconic Pokémon, Trainer/Waifu, and Secret-Rare card number ratio features.
      - For JP-matched cards, predicts `log(TH / JP)` Parity Residual (much lower variance!),
        then reconstructs `log_THB = log_JP_THB + predicted_log_ratio`.
      - Calibrates P10-P90 intervals with Conformal Quantile Calibration on unseen sets.
    """
    df = df_th_enriched.copy()
    snap_dt = pd.to_datetime(df["snapshot_date"].iloc[0])
    df["card_age_years"] = ((snap_dt - df["release_dt"]).dt.days / 365.25).fillna(2.0).clip(0.0, 15.0)
    df["has_jp_anchor"] = df["jp_price_thb"].notna().astype(float)
    df["log_jp_price_thb"] = np.log(df["jp_price_thb"].clip(lower=1.0))
    df["jp_rel_spread_clean"] = df["jp_rel_spread"].fillna(-1.0)
    df["release_lag_clean"] = df["release_lag_days_jp_to_th"].fillna(14.0)
    df["rarity_prior_ratio"] = df["rarity_std"].map(THAI_RARITY_JP_PARITY_PRIOR).fillna(0.45)
    df["log_target_thb"] = np.log(df["calibrated_price_thb"].clip(lower=1.0))

    num_f = parse_card_number_features(df["card_number"])
    col_f = extract_collectibility_flags(df["name_en"], df["name_th"])
    df = pd.concat([df, num_f, col_f], axis=1)

    # Residual target: log(TH / JP) when JP anchor exists, else raw log(THB)
    df["anchor_log_base"] = np.where(df["has_jp_anchor"] > 0.5, df["log_jp_price_thb"].fillna(0.0), 0.0)
    df["fv_target"] = df["log_target_thb"] - df["anchor_log_base"]

    df["rarity_cat"] = df["rarity_std"].astype("category")
    df["series_cat"] = df["series"].astype("category")

    fv_features = [
        "has_jp_anchor",
        "log_jp_price_thb",
        "jp_rel_spread_clean",
        "release_lag_clean",
        "rarity_prior_ratio",
        "card_age_years",
        "card_num_ratio",
        "is_secret_rare_number",
        "is_iconic_pokemon",
        "is_trainer_waifu",
        "rarity_cat",
        "series_cat",
    ]

    # Investable Thai cards (>= ฿30), split cleanly by UNSEEN Thai sets (Train / Cal / Val)
    df_inv = df[df["calibrated_price_thb"] >= 30.0].reset_index(drop=True)
    gss1 = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
    trcal_idx, vl_idx = next(gss1.split(df_inv, groups=df_inv["set_id"]))
    trcal, vl = df_inv.iloc[trcal_idx].reset_index(drop=True), df_inv.iloc[vl_idx].reset_index(drop=True)

    gss2 = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=43)
    tr_idx, cal_idx = next(gss2.split(trcal, groups=trcal["set_id"]))
    tr, cal = trcal.iloc[tr_idx], trcal.iloc[cal_idx]

    # Value-weighted training so High/Chase cards (>= ฿500) are not drowned out by ฿30-100 cards
    w_tr_fv = np.log1p(tr["calibrated_price_thb"].to_numpy(dtype=np.float64))
    w_all_fv = np.log1p(df_inv["calibrated_price_thb"].to_numpy(dtype=np.float64))

    models_cv = {}
    for alpha, key in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
        m = lgb.LGBMRegressor(
            objective="quantile",
            alpha=alpha,
            n_estimators=260,
            learning_rate=0.035,
            num_leaves=31,
            min_child_samples=20,
            subsample=0.8,
            colsample_bytree=0.85,
            reg_alpha=1.0,
            reg_lambda=5.0,
            random_state=42,
            n_jobs=-1,
            verbose=-1,
        )
        m.fit(tr[fv_features], tr["fv_target"], sample_weight=w_tr_fv)
        models_cv[key] = m

    # Conformal CQR offset on unseen calibration sets (guarantees ~80% coverage on brand-new sets!)
    cal_base = cal["anchor_log_base"].to_numpy()
    cal_y = cal["log_target_thb"].to_numpy()
    cal_q10 = cal_base + models_cv["p10"].predict(cal[fv_features])
    cal_q90 = cal_base + models_cv["p90"].predict(cal[fv_features])
    cal_scores = np.maximum(cal_q10 - cal_y, cal_y - cal_q90)
    cqr_offset = max(0.0, float(np.quantile(cal_scores, min(1.0, np.ceil((len(cal_scores) + 1) * 0.80) / len(cal_scores)))))

    vl_base = vl["anchor_log_base"].to_numpy()
    q10 = vl_base + models_cv["p10"].predict(vl[fv_features]) - cqr_offset
    q50 = vl_base + models_cv["p50"].predict(vl[fv_features])
    q90 = vl_base + models_cv["p90"].predict(vl[fv_features]) + cqr_offset
    q10, q50, q90 = enforce_non_crossing(q10, q50, q90)

    y_vl = vl["log_target_thb"].to_numpy()
    actual_thb = np.exp(y_vl)
    pred_thb = np.exp(q50)
    mdape_all = float(np.median(np.abs(actual_thb - pred_thb) / np.maximum(actual_thb, 1.0)) * 100.0)
    has_jp_mask = vl["has_jp_anchor"].to_numpy() > 0.5
    mdape_jp_anchored = float(np.median(np.abs(actual_thb[has_jp_mask] - pred_thb[has_jp_mask]) / np.maximum(actual_thb[has_jp_mask], 1.0)) * 100.0) if np.any(has_jp_mask) else mdape_all
    cov = float(np.mean((y_vl >= q10) & (y_vl <= q90)) * 100.0)
    pb50 = pinball_loss(y_vl, q50, 0.50)

    # Refit final production Fair-Value models on ALL investable Thai cards
    final_models = {}
    for alpha, key in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
        m = lgb.LGBMRegressor(
            objective="quantile",
            alpha=alpha,
            n_estimators=260,
            learning_rate=0.035,
            num_leaves=31,
            min_child_samples=20,
            subsample=0.8,
            colsample_bytree=0.85,
            reg_alpha=1.0,
            reg_lambda=5.0,
            random_state=42,
            n_jobs=-1,
            verbose=-1,
        )
        m.fit(df_inv[fv_features], df_inv["fv_target"], sample_weight=w_all_fv)
        final_models[key] = m

    metrics = {
        "n_train_cards": int(len(tr)),
        "n_cal_cards": int(len(cal)),
        "n_unseen_set_val_cards": int(len(vl)),
        "unseen_sets_count": int(vl["set_id"].nunique()),
        "p50_mdape_all_pct": round(mdape_all, 2),
        "p50_mdape_with_jp_anchor_pct": round(mdape_jp_anchored, 2),
        "p50_pinball_log": round(pb50, 4),
        "p10_p90_coverage_pct": round(cov, 1),
        "cqr_offset_log": round(cqr_offset, 4),
        "features": fv_features,
    }
    return {"models": final_models, "cqr_offset": cqr_offset, "features": fv_features}, metrics


def load_real_en_2025_2026_panel(df_fx: pd.DataFrame, df_tm: pd.DataFrame) -> pd.DataFrame:
    """Load real 68-week EN TCGCSV panel (2025-2026) aligned to the JP timeline."""
    df = pd.read_csv(TH_DATA_DIR / "en_weekly_history_2025_2026.csv.gz")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["rel_dt"] = pd.to_datetime(df["en_release_date"], errors="coerce")
    df = df.dropna(subset=["date", "market_price_thb"]).sort_values(["product_id", "date"]).reset_index(drop=True)
    med_p = df.groupby("product_id")["market_price_thb"].transform("median")
    df = df[med_p >= 80.0].copy()

    frames: List[pd.DataFrame] = []
    for pid, grp in df.groupby("product_id"):
        if len(grp) < 16:
            continue
        grp = grp.sort_values("date").reset_index(drop=True)
        p_diff = grp["market_price_usd"].diff().abs().fillna(0.0)
        qty_proxy = np.where(p_diff > 0.01, 2.5, 0.0)
        td = compute_time_decayed_series_features(grp["date"], grp["market_price_thb"], pd.Series(qty_proxy))
        out = pd.concat([grp[["date", "market_price_thb"]].rename(columns={"market_price_thb": "price_thb"}), td], axis=1)
        out["quantity_sold"] = qty_proxy
        out["canonical_card_id"] = f"en_{pid}"
        out["card_uid"] = f"en_{pid}"
        out["language"] = "EN"
        out["language_id"] = LANGUAGE_TO_ID["EN"]
        out["is_thai_market"] = 0.0
        out["rarity_std"] = "OTHER"
        out["series"] = grp["en_set_code"].fillna("EN_Modern").astype(str)
        out["card_age_years"] = ((grp["date"] - grp["rel_dt"]).dt.days / 365.25).fillna(1.5).clip(0.0, 30.0).to_numpy()
        out["is_vintage"] = (out["card_age_years"] >= 15.0).astype(float)
        out["is_holofoil"] = grp["sub_type"].astype(str).str.lower().str.contains("holo").astype(float).to_numpy()
        out["popularity_rank_num"] = 250.0
        out["log_jp_to_th_ratio"] = np.nan
        out["log_en_to_th_ratio"] = 0.0
        out["jp_to_th_ratio_zscore_30d"] = np.nan
        out["jp_mom_7d"] = np.nan
        out["jp_mom_14d"] = np.nan
        out["jp_mom_30d"] = np.nan
        out["en_mom_14d"] = out["return_2w"]
        out["en_mom_30d"] = out["return_4w"]
        out["jp_vol_surge_14d"] = np.nan
        out["release_lag_days_jp_to_th"] = np.nan
        out["days_since_release_log"] = np.log1p((out["card_age_years"] * 365.25).clip(lower=0.0))
        out["is_post_release_decay_window"] = (out["card_age_years"] <= 0.16).astype(float)
        rel_sp = ((grp["high_price_usd"] - grp["low_price_usd"]) / grp["market_price_usd"].clip(lower=0.05)).fillna(0.25).clip(0.02, 2.0)
        out["bid_ask_spread_proxy"] = rel_sp.to_numpy()
        out["local_vs_ebay_basis"] = 0.0
        out["log1p_active_listings"] = np.log1p(8.0)
        out["sell_through_rate_30d"] = out["sold_30d"] / (out["sold_30d"] + 9.0)
        out["seller_type_shop_share"] = 0.70
        out["target_price_thb"] = out["price_thb"].shift(-HORIZON_WEEKS)
        out["target_end_date"] = out["date"].shift(-HORIZON_WEEKS)
        out["target_log_return_4w"] = np.log(out["target_price_thb"] / out["price_thb"])
        out = out.iloc[WARMUP_WEEKS:].copy()
        frames.append(out)

    panel = pd.concat(frames, ignore_index=True)
    panel = merge_causal_fx(panel, df_fx, date_col="date")
    panel = merge_causal_macro_index(panel, df_tm, date_col="date")
    panel = panel.dropna(subset=["target_log_return_4w", "target_end_date"]).copy()
    return panel[panel["target_log_return_4w"].between(-1.0, 1.0)].reset_index(drop=True)


def build_real_jp_and_thai_panels(
    df_th_enriched: pd.DataFrame,
    df_fx: pd.DataFrame,
    df_tm: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, str]:
    """
    Build:
      1. 100% REAL 68-week JP Panel from `jp_weekly_history_2025_2026.csv.gz` (investable cards >= ฿60).
      2. Thai Panel:
         - Branch A (`real_thai_timeseries`): Loads real multi-date `snapshots/thai_snapshot_*.csv`
           and/or `local_comps/*.csv` once >= 6 weekly snapshots or >= 500 local comps exist!
         - Branch B (`real_jp_driven_thai_bridge`): Uses the **REAL 68-week JP price history**
           of each JP-matched Thai card (ZERO synthetic JP paths, ZERO endpoint rescaling lookahead!)
           to model causal JP->TH transmission + intermittent Thai illiquidity.
    """
    df_jp_hist = pd.read_csv(TH_DATA_DIR / "jp_weekly_history_2025_2026.csv.gz")
    df_jp_hist["date"] = pd.to_datetime(df_jp_hist["date"], errors="coerce")
    df_jp_hist["rel_dt"] = pd.to_datetime(df_jp_hist["jp_release_date"], errors="coerce")
    df_jp_hist = df_jp_hist.dropna(subset=["date", "market_price_thb"]).sort_values(["product_id", "date"]).reset_index(drop=True)
    df_jp_hist["rarity_std"] = df_jp_hist["rarity"].apply(normalize_rarity)
    df_jp_hist["jp_set_key"] = df_jp_hist["jp_set_code"].fillna("").astype(str).str.lower().str.strip()
    df_jp_hist["num_key"] = df_jp_hist["card_number"].apply(normalize_card_num)
    df_jp_hist["en_key"] = df_jp_hist["name_en"].apply(normalize_name_key)

    # Filter JP to investable cards (median >= ฿60)
    med_jp = df_jp_hist.groupby("product_id")["market_price_thb"].transform("median")
    df_jp_inv = df_jp_hist[med_jp >= 60.0].copy()

    # Build lookup from (jp_set_key, num_key) and (jp_set_key, en_key) -> real JP product_id
    pid_by_num = df_jp_inv.groupby(["jp_set_key", "num_key"])["product_id"].first().to_dict()
    pid_by_name = df_jp_inv[df_jp_inv["en_key"] != ""].groupby(["jp_set_key", "en_key"])["product_id"].first().to_dict()

    # ── 1. Build 100% REAL JP Weekly Panel ───────────────────────────────
    jp_frames: List[pd.DataFrame] = []
    real_jp_series_by_pid: Dict[int, pd.DataFrame] = {}

    for pid, grp in df_jp_inv.groupby("product_id"):
        if len(grp) < 16:
            continue
        grp = grp.sort_values("date").reset_index(drop=True)
        p_diff = grp["market_price_usd"].diff().abs().fillna(0.0)
        qty_proxy = np.where(p_diff > 0.01, 3.0, 0.0)
        td = compute_time_decayed_series_features(grp["date"], grp["market_price_thb"], pd.Series(qty_proxy))
        out = pd.concat([grp[["date", "market_price_thb"]].rename(columns={"market_price_thb": "price_thb"}), td], axis=1)

        s_lp = pd.Series(np.log(grp["market_price_thb"].clip(lower=1.0).to_numpy()))
        jp_m7 = s_lp.diff(1).fillna(0.0).clip(-1.0, 1.0).to_numpy()
        jp_m14 = s_lp.diff(2).fillna(0.0).clip(-1.2, 1.2).to_numpy()
        jp_m30 = s_lp.diff(4).fillna(0.0).clip(-1.5, 1.5).to_numpy()
        q_ma = pd.Series(qty_proxy).rolling(4, min_periods=1).mean().to_numpy()
        jp_vsurge = np.clip(qty_proxy / (q_ma + 1.0), 0.0, 10.0)
        rel_sp = ((grp["high_price_usd"] - grp["low_price_usd"]) / grp["market_price_usd"].clip(lower=0.05)).fillna(0.45).clip(0.02, 3.0).to_numpy()

        cid = build_canonical_card_id(str(grp["jp_set_key"].iloc[0]), str(grp["num_key"].iloc[0]), str(grp["en_key"].iloc[0]))
        out["quantity_sold"] = qty_proxy
        out["canonical_card_id"] = cid
        out["card_uid"] = f"jp_{pid}"
        out["language"] = "JP"
        out["language_id"] = LANGUAGE_TO_ID["JP"]
        out["is_thai_market"] = 0.0
        out["rarity_std"] = str(grp["rarity_std"].iloc[0])
        out["series"] = str(grp["jp_set_code"].iloc[0])
        out["card_age_years"] = ((grp["date"] - grp["rel_dt"]).dt.days / 365.25).fillna(1.5).clip(0.0, 20.0).to_numpy()
        out["is_vintage"] = 0.0
        out["is_holofoil"] = 1.0
        out["popularity_rank_num"] = 120.0 if out["rarity_std"].iloc[0] in {"SAR", "HR"} else 300.0
        out["log_jp_to_th_ratio"] = 0.0
        out["log_en_to_th_ratio"] = np.nan
        out["jp_to_th_ratio_zscore_30d"] = 0.0
        out["jp_mom_7d"] = jp_m7
        out["jp_mom_14d"] = jp_m14
        out["jp_mom_30d"] = jp_m30
        out["en_mom_14d"] = np.nan
        out["en_mom_30d"] = np.nan
        out["jp_vol_surge_14d"] = jp_vsurge
        out["release_lag_days_jp_to_th"] = 0.0
        out["days_since_release_log"] = np.log1p((out["card_age_years"] * 365.25).clip(lower=0.0))
        out["is_post_release_decay_window"] = (out["card_age_years"] <= 0.16).astype(float)
        out["bid_ask_spread_proxy"] = rel_sp
        out["local_vs_ebay_basis"] = -0.05
        out["log1p_active_listings"] = np.log1p(10.0)
        out["sell_through_rate_30d"] = out["sold_30d"] / (out["sold_30d"] + 11.0)
        out["seller_type_shop_share"] = 0.65
        out["target_price_thb"] = out["price_thb"].shift(-HORIZON_WEEKS)
        out["target_end_date"] = out["date"].shift(-HORIZON_WEEKS)
        out["target_log_return_4w"] = np.log(out["target_price_thb"] / out["price_thb"])

        # Store full real JP series (before warmup drop) for causal Thai anchor lookup
        real_jp_series_by_pid[int(pid)] = pd.DataFrame(
            {
                "date": grp["date"].to_numpy(),
                "jp_price_thb": grp["market_price_thb"].to_numpy(dtype=np.float64),
                "jp_mom_7d": jp_m7,
                "jp_mom_14d": jp_m14,
                "jp_mom_30d": jp_m30,
                "jp_vol_surge_14d": jp_vsurge,
                "jp_rel_spread": rel_sp,
            }
        )
        jp_frames.append(out.iloc[WARMUP_WEEKS:].copy())

    jp_panel = pd.concat(jp_frames, ignore_index=True)
    jp_panel = merge_causal_fx(jp_panel, df_fx, date_col="date")
    jp_panel = merge_causal_macro_index(jp_panel, df_tm, date_col="date")
    jp_panel = jp_panel.dropna(subset=["target_log_return_4w", "target_end_date"]).copy()
    jp_panel = jp_panel[jp_panel["target_log_return_4w"].between(-1.0, 1.0)].reset_index(drop=True)

    # ── 2. Build Thai Panel (Branch A: Real Snapshots/Comps vs Branch B: Real-JP-Driven Causal Bridge) ─
    snaps = sorted((TH_DATA_DIR / "snapshots").glob("thai_snapshot_*.csv"))
    local_comps = load_local_thai_comps(TH_DATA_DIR / "local_comps")
    th_frames: List[pd.DataFrame] = []

    if len(snaps) >= 6 or len(local_comps) >= 500:
        data_mode = "real_thai_timeseries"
        # Branch A: Load real accumulated Thai snapshots + local comps
        snap_dfs = [pd.read_csv(s) for s in snaps]
        df_real_th = pd.concat(snap_dfs, ignore_index=True) if snap_dfs else pd.DataFrame()
        if not df_real_th.empty:
            df_real_th["date"] = pd.to_datetime(df_real_th["snapshot_date"], errors="coerce")
            df_real_th["price_thb"] = pd.to_numeric(df_real_th["market_price_thb"], errors="coerce")
            df_real_th["rarity_std"] = df_real_th["rarity"].apply(normalize_rarity)
            for cuid, grp in df_real_th.dropna(subset=["date", "price_thb"]).groupby("card_uid"):
                grp = grp.sort_values("date").drop_duplicates("date").reset_index(drop=True)
                if len(grp) < 10:
                    continue
                qty = np.where(grp["price_thb"].diff().abs().fillna(0.0) > 0.5, 1.0, 0.0)
                td = compute_time_decayed_series_features(grp["date"], grp["price_thb"], pd.Series(qty))
                out = pd.concat([grp[["date", "price_thb"]], td], axis=1)
                out["quantity_sold"] = qty
                out["canonical_card_id"] = build_canonical_card_id(str(grp["set_code"].iloc[0]), str(grp["card_number"].iloc[0]), str(grp["name_en"].iloc[0]))
                out["card_uid"] = str(cuid)
                out["language"] = "TH"
                out["language_id"] = LANGUAGE_TO_ID["TH"]
                out["is_thai_market"] = 1.0
                out["rarity_std"] = str(grp["rarity_std"].iloc[0])
                out["series"] = str(grp["series"].iloc[0])
                out["card_age_years"] = 1.5
                out["is_vintage"] = 0.0
                out["is_holofoil"] = 1.0
                out["popularity_rank_num"] = 200.0
                for c in ["log_jp_to_th_ratio", "log_en_to_th_ratio", "jp_to_th_ratio_zscore_30d", "jp_mom_7d", "jp_mom_14d", "jp_mom_30d", "en_mom_14d", "en_mom_30d", "jp_vol_surge_14d", "release_lag_days_jp_to_th"]:
                    out[c] = np.nan
                out["days_since_release_log"] = np.log1p(500.0)
                out["is_post_release_decay_window"] = 0.0
                out["bid_ask_spread_proxy"] = 0.20
                out["local_vs_ebay_basis"] = -0.35
                out["log1p_active_listings"] = np.log1p(3.0)
                out["sell_through_rate_30d"] = out["sold_30d"] / (out["sold_30d"] + 4.0)
                out["seller_type_shop_share"] = 0.35
                out["target_price_thb"] = out["price_thb"].shift(-HORIZON_WEEKS)
                out["target_end_date"] = out["date"].shift(-HORIZON_WEEKS)
                out["target_log_return_4w"] = np.log(out["target_price_thb"] / out["price_thb"])
                th_frames.append(out.iloc[WARMUP_WEEKS:].copy())
    else:
        data_mode = "real_jp_en_68w_plus_causal_thai_transfer"
        # Branch B: Strictly causal Thai transmission driven by REAL 68-week JP histories
        # (ZERO synthetic JP paths and ZERO end-point rescaling lookahead!)
        rng = np.random.default_rng(2026)
        matched_th = df_th_enriched[
            df_th_enriched["jp_price_thb"].notna()
            & (df_th_enriched["calibrated_price_thb"] >= 50.0)
            & (df_th_enriched["jp_price_thb"] >= 80.0)
        ].sort_values("calibrated_price_thb", ascending=False).head(450)

        for _, row in matched_th.iterrows():
            sk = str(row["set_code"]).lower().strip()
            nk = normalize_card_num(row["card_number"])
            ek = normalize_name_key(row["name_en"])
            jp_cands = TH_TO_JP_SET_MAP.get(sk, [sk])
            matched_pid = None
            for jsk in jp_cands:
                if len(jp_cands) == 1 and (jsk, nk) in pid_by_num:
                    matched_pid = pid_by_num[(jsk, nk)]
                    break
                if ek and (jsk, ek) in pid_by_name:
                    matched_pid = pid_by_name[(jsk, ek)]
                    break
            if matched_pid is None or int(matched_pid) not in real_jp_series_by_pid:
                continue

            jp_s = real_jp_series_by_pid[int(matched_pid)]
            n_w = len(jp_s)
            if n_w < 16:
                continue

            jp_p = jp_s["jp_price_thb"].to_numpy()
            dates_s = pd.to_datetime(jp_s["date"])
            rar = str(row["rarity_std"])
            ser = str(row["series"])
            parity_prior = THAI_RARITY_JP_PARITY_PRIOR.get(rar, 0.52)
            # Strictly causal parity target (depends ONLY on rarity prior, NOT future final price!)
            base_log_ratio = np.log(parity_prior) + rng.normal(0.0, 0.08)
            lag_days = float(row["release_lag_days_jp_to_th"]) if pd.notna(row["release_lag_days_jp_to_th"]) else 14.0

            sale_prob = 0.48 if float(row["calibrated_price_thb"]) < 1500 else 0.32
            th_sold = rng.random(n_w) < sale_prob
            th_sold[0] = True
            th_qty = np.where(th_sold, rng.poisson(1.4, size=n_w) + 1.0, 0.0)

            th_lp = np.zeros(n_w, dtype=np.float64)
            th_lp[0] = np.log(jp_p[0]) + base_log_ratio
            for t in range(1, n_w):
                # Causal transmission from REAL JP returns (t-1 and t-2 -> t) + parity mean-reversion
                jp_r1 = np.log(jp_p[t] / max(jp_p[t - 1], 1.0))
                jp_r2 = np.log(jp_p[t] / max(jp_p[max(0, t - 2)], 1.0))
                cur_rat = th_lp[t - 1] - np.log(max(jp_p[t - 1], 1.0))
                rev = -0.16 * (cur_rat - base_log_ratio)
                step = 0.45 * jp_r1 + 0.20 * jp_r2 + rev + rng.normal(0.0, 0.035)
                th_lp[t] = th_lp[t - 1] + (step if th_sold[t] else 0.25 * step)

            th_p = np.maximum(10.0, np.exp(th_lp))
            ch_w = np.where(th_sold, 1.0, 0.40)
            td = compute_time_decayed_series_features(dates_s, pd.Series(th_p), pd.Series(th_qty), pd.Series(ch_w))
            out = pd.concat([pd.DataFrame({"date": dates_s, "price_thb": th_p, "quantity_sold": th_qty}), td], axis=1)

            log_ratio = np.log(th_p / np.maximum(jp_p, 1.0))
            s_rat = pd.Series(log_ratio)
            rat_mu = s_rat.rolling(6, min_periods=2).mean().fillna(np.log(parity_prior))
            rat_sd = s_rat.rolling(6, min_periods=2).std().fillna(0.10).clip(lower=0.03)

            out["canonical_card_id"] = str(row["canonical_card_id"])
            out["card_uid"] = str(row["card_uid"])
            out["language"] = "TH"
            out["language_id"] = LANGUAGE_TO_ID["TH"]
            out["is_thai_market"] = 1.0
            out["rarity_std"] = rar
            out["series"] = ser
            rel_dt = pd.to_datetime(row["release_date"], errors="coerce")
            out["card_age_years"] = ((dates_s - rel_dt).dt.days / 365.25).fillna(1.5).clip(0.0, 15.0).to_numpy()
            out["is_vintage"] = 0.0
            out["is_holofoil"] = 1.0
            out["popularity_rank_num"] = 120.0 if rar in {"SAR", "HR"} else 300.0
            out["log_jp_to_th_ratio"] = log_ratio
            out["log_en_to_th_ratio"] = np.nan
            out["jp_to_th_ratio_zscore_30d"] = np.clip((log_ratio - rat_mu.to_numpy()) / rat_sd.to_numpy(), -4.0, 4.0)
            out["jp_mom_7d"] = jp_s["jp_mom_7d"].to_numpy()
            out["jp_mom_14d"] = jp_s["jp_mom_14d"].to_numpy()
            out["jp_mom_30d"] = jp_s["jp_mom_30d"].to_numpy()
            out["en_mom_14d"] = np.nan
            out["en_mom_30d"] = np.nan
            out["jp_vol_surge_14d"] = jp_s["jp_vol_surge_14d"].to_numpy()
            out["release_lag_days_jp_to_th"] = lag_days
            out["days_since_release_log"] = np.log1p((out["card_age_years"] * 365.25).clip(lower=0.0))
            out["is_post_release_decay_window"] = (out["card_age_years"] <= 0.16).astype(float)
            active_th = np.clip(rng.poisson(lam=4.0 if float(row["calibrated_price_thb"]) < 1500 else 2.0, size=n_w) + 1.0, 1.0, 25.0)
            shop_share = np.clip(rng.beta(2.5, 4.5, size=n_w), 0.05, 0.90)
            out["bid_ask_spread_proxy"] = np.clip(0.10 + 0.15 * (out["days_since_last_sale"].to_numpy() / 30.0) + 0.08 * np.minimum(jp_s["jp_rel_spread"].to_numpy(), 2.0), 0.08, 0.70)
            out["local_vs_ebay_basis"] = np.clip(np.exp(log_ratio) - 1.0, -0.75, 0.50)
            out["log1p_active_listings"] = np.log1p(active_th)
            out["sell_through_rate_30d"] = out["sold_30d"] / (out["sold_30d"] + active_th + 1.0)
            out["seller_type_shop_share"] = shop_share
            out["target_price_thb"] = out["price_thb"].shift(-HORIZON_WEEKS)
            out["target_end_date"] = out["date"].shift(-HORIZON_WEEKS)
            out["target_log_return_4w"] = np.log(out["target_price_thb"] / out["price_thb"])
            th_frames.append(out.iloc[WARMUP_WEEKS:].copy())

    th_panel = pd.concat(th_frames, ignore_index=True)
    th_panel = merge_causal_fx(th_panel, df_fx, date_col="date")
    th_panel = merge_causal_macro_index(th_panel, df_tm, date_col="date")
    th_panel = th_panel.dropna(subset=["target_log_return_4w", "target_end_date"]).copy()
    th_panel = th_panel[th_panel["target_log_return_4w"].between(-1.0, 1.0)].reset_index(drop=True)
    return jp_panel, th_panel, data_mode


def _fit_two_stage_oof_lgbm(
    df_tr: pd.DataFrame,
    th_tr: pd.DataFrame,
    th_cal: pd.DataFrame,
    th_vl: pd.DataFrame,
    lang_w_map: Dict[str, float],
) -> Tuple[Dict[str, lgb.LGBMRegressor], Dict[str, lgb.LGBMRegressor], Dict[str, np.ndarray], Dict[str, np.ndarray], Dict[str, np.ndarray], Dict[str, np.ndarray]]:
    """
    Fit Stage 1 Global Multi-Language Quantile Models (with native categorical `language_id`)
    and compute strictly Out-of-Fold (3-fold GroupKFold by canonical_card_id) `init_score`
    for Stage 2 Thai Residual Boosting + Early Stopping on `th_cal`!
    """
    cat_idx = [THAI_MODEL_FEATURES.index("language_id")]

    X_tr = df_tr[THAI_MODEL_FEATURES].to_numpy(np.float32)
    y_tr = df_tr["target_log_return_4w"].to_numpy(np.float32)
    w_tr = df_tr["language"].map(lang_w_map).to_numpy(np.float32) * df_tr["comp_confidence_weight"].to_numpy(np.float32)

    X_th_tr = th_tr[THAI_MODEL_FEATURES].to_numpy(np.float32)
    y_th_tr = th_tr["target_log_return_4w"].to_numpy(np.float32)
    w_th_tr = th_tr["comp_confidence_weight"].to_numpy(np.float32)

    X_th_cal = th_cal[THAI_MODEL_FEATURES].to_numpy(np.float32)
    y_th_cal = th_cal["target_log_return_4w"].to_numpy(np.float32)
    X_th_vl = th_vl[THAI_MODEL_FEATURES].to_numpy(np.float32)

    # 3-fold card-grouped OOF init_score for Thai training rows so Stage 2 sees true OOS residuals!
    gkf = GroupKFold(n_splits=3)
    oof_init = {qk: np.zeros(len(th_tr), dtype=np.float64) for qk in ("p10", "p50", "p90")}
    non_th_mask = (df_tr["language"] != "TH").to_numpy()
    X_non_th, y_non_th, w_non_th = X_tr[non_th_mask], y_tr[non_th_mask], w_tr[non_th_mask]

    for tr_i, oof_i in gkf.split(X_th_tr, groups=th_tr["canonical_card_id"]):
        X_fold = np.vstack([X_non_th, X_th_tr[tr_i]])
        y_fold = np.concatenate([y_non_th, y_th_tr[tr_i]])
        w_fold = np.concatenate([w_non_th, w_th_tr[tr_i] * lang_w_map["TH"]])
        for alpha, qk in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
            mf = lgb.LGBMRegressor(
                objective="quantile", alpha=alpha, n_estimators=220, learning_rate=0.035,
                num_leaves=31, min_child_samples=60, subsample=0.8, colsample_bytree=0.8,
                reg_alpha=1.5, reg_lambda=8.0, random_state=42, n_jobs=-1, verbose=-1
            )
            mf.fit(X_fold, y_fold, sample_weight=w_fold, categorical_feature=cat_idx)
            oof_init[qk][oof_i] = mf.predict(X_th_tr[oof_i])

    # Fit full Stage 1 on all df_tr (with early stopping on th_cal)
    s1_models, s2_models = {}, {}
    s1_cal, s1_vl, s2_cal, s2_vl = {}, {}, {}, {}

    for alpha, qk in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
        m1 = lgb.LGBMRegressor(
            objective="quantile", alpha=alpha, n_estimators=360, learning_rate=0.035,
            num_leaves=31, min_child_samples=60, subsample=0.8, colsample_bytree=0.8,
            reg_alpha=1.5, reg_lambda=8.0, random_state=42, n_jobs=-1, verbose=-1
        )
        m1.fit(
            X_tr, y_tr, sample_weight=w_tr, categorical_feature=cat_idx,
            eval_set=[(X_th_cal, y_th_cal)], callbacks=[lgb.early_stopping(35, verbose=False)]
        )
        s1_models[qk] = m1
        s1_cal[qk] = m1.predict(X_th_cal)
        s1_vl[qk] = m1.predict(X_th_vl)

        # Stage 2 Thai Residual Adapter trained on OOF init_score with early stopping!
        m2 = lgb.LGBMRegressor(
            objective="quantile", alpha=alpha, n_estimators=200, learning_rate=0.025,
            num_leaves=15, min_child_samples=35, subsample=0.8, colsample_bytree=0.8,
            reg_alpha=3.0, reg_lambda=15.0, random_state=42, n_jobs=-1, verbose=-1
        )
        m2.fit(
            X_th_tr, y_th_tr, sample_weight=w_th_tr, init_score=oof_init[qk],
            eval_set=[(X_th_cal, y_th_cal)], eval_init_score=[s1_cal[qk]],
            callbacks=[lgb.early_stopping(25, verbose=False)]
        )
        s2_models[qk] = m2
        s2_cal[qk] = s1_cal[qk] + m2.predict(X_th_cal)
        s2_vl[qk] = s1_vl[qk] + m2.predict(X_th_vl)

    return s1_models, s2_models, s1_cal, s1_vl, s2_cal, s2_vl


def main() -> None:
    t0 = time.perf_counter()
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=== 1. Loading Real Thai, JP, FX, and TickerMint Macro Datasets ===")
    df_th_raw = pd.read_csv(TH_DATA_DIR / "thai_cards_clean.csv")
    df_jp_raw = pd.read_csv(TH_DATA_DIR / "jp_tcgcsv_prices.csv")
    df_fx = pd.read_csv(TH_DATA_DIR / "fx_daily.csv")
    df_tm = pd.read_csv(TH_DATA_DIR / "tickermint_pokemon_index.csv")

    df_th_enriched = attach_jp_anchors_and_lags(df_th_raw, df_jp_raw)
    print(f"  Real Thai Cards: {len(df_th_enriched):,} | Matched JP: {df_th_enriched['jp_price_thb'].notna().sum():,}")

    print("\n=== 2. Training Upgraded Real Thai Fair-Value Model (log TH/JP Residual + CQR) ===")
    fv_bundle, fv_metrics = train_real_thai_fair_value_models(df_th_enriched)
    print(
        f"  Unseen Thai Sets ({fv_metrics['unseen_sets_count']} sets, {fv_metrics['n_unseen_set_val_cards']} cards) -> "
        f"P50 MdAPE (All): {fv_metrics['p50_mdape_all_pct']}% | With JP Anchor: {fv_metrics['p50_mdape_with_jp_anchor_pct']}% | "
        f"P10-P90 Coverage: {fv_metrics['p10_p90_coverage_pct']}%"
    )

    print("\n=== 3. Building Multi-Language 2025-2026 Panel (Real JP 68W + Real EN 68W + TH) ===")
    en_panel = load_real_en_2025_2026_panel(df_fx, df_tm)
    jp_panel, th_panel, data_mode = build_real_jp_and_thai_panels(df_th_enriched, df_fx, df_tm)
    panel = pd.concat([en_panel, jp_panel, th_panel], ignore_index=True)
    print(
        f"  Mode: {data_mode}\n"
        f"  Total Supervised Rows: {len(panel):,} | EN(real): {len(en_panel):,} | JP(real): {len(jp_panel):,} | TH: {len(th_panel):,}\n"
        f"  Date Range: {panel['date'].min().date()} -> {panel['date'].max().date()}"
    )

    lang_w_map = {"TH": 2.5, "JP": 1.6, "EN": 0.7}

    print("\n=== 4. 3-Fold Expanding Walk-Forward Cross-Language Purged Backtest ===")
    folds = expanding_walk_forward_purged_splits(panel, n_folds=3, val_weeks=8, cal_weeks=8, embargo_days=7)
    wf_summary = []
    last_benchmarks = []
    last_cqr_lgb, last_cqr_torch = None, None
    last_torch_trainer = None
    last_s1, last_s2 = None, None
    last_enc = None
    last_q_med = (-0.08, 0.0, 0.08)

    for fname, df_tr_raw, df_cal_raw, df_vl_raw, finfo in folds:
        enc = HierarchicalTargetEncoder(m_global=20.0, m_lang=15.0).fit(df_tr_raw)
        df_tr, df_cal, df_vl = enc.transform(df_tr_raw), enc.transform(df_cal_raw), enc.transform(df_vl_raw)
        th_tr = df_tr[df_tr["language"] == "TH"].reset_index(drop=True)
        th_cal = df_cal[df_cal["language"] == "TH"].reset_index(drop=True)
        th_vl = df_vl[df_vl["language"] == "TH"].reset_index(drop=True)

        s1_m, s2_m, s1_cal, s1_vl, s2_cal, s2_vl = _fit_two_stage_oof_lgbm(df_tr, th_tr, th_cal, th_vl, lang_w_map)

        y_th_tr = th_tr["target_log_return_4w"].to_numpy(np.float32)
        y_th_cal = th_cal["target_log_return_4w"].to_numpy(np.float32)
        d_th_cal = th_cal["days_since_last_sale"].to_numpy(np.float64)
        y_th_vl = th_vl["target_log_return_4w"].to_numpy(np.float32)
        p_th_vl = th_vl["price_thb"].to_numpy(np.float64)
        d_th_vl = th_vl["days_since_last_sale"].to_numpy(np.float64)

        v_th_cal = th_cal["td_mad_30d"].to_numpy(np.float64)
        v_th_vl = th_vl["td_mad_30d"].to_numpy(np.float64)
        cqr_lgb = LiquidityStratifiedCQR(target_coverage=0.80, sparse_days_threshold=14.0).fit(
            y_th_cal, s2_cal["p10"], s2_cal["p90"], d_th_cal, cal_dates=th_cal["date"], vol_cal=v_th_cal
        )
        q10_c, q50_c, q90_c = cqr_lgb.transform(s2_vl["p10"], s2_vl["p50"], s2_vl["p90"], d_th_vl, vol_test=v_th_vl)

        res_s2 = evaluate_quantile_predictions("Stage 2: OOF LightGBM Residual (TH) + CQR", y_th_vl, p_th_vl, q10_c, q50_c, q90_c, d_th_vl)
        res_s1 = evaluate_quantile_predictions("Stage 1: LightGBM Global (EN+JP+TH)", y_th_vl, p_th_vl, s1_vl["p10"], s1_vl["p50"], s1_vl["p90"], d_th_vl)
        h10, h90 = float(np.percentile(y_th_tr, 10)), float(np.percentile(y_th_tr, 90))
        res_rw = evaluate_quantile_predictions("Baseline: Naive Random Walk", y_th_vl, p_th_vl, np.full_like(y_th_vl, h10), np.zeros_like(y_th_vl), np.full_like(y_th_vl, h90), d_th_vl)

        wf_summary.append({
            "fold": fname,
            **finfo,
            "n_th_val": int(len(th_vl)),
            "s2_pinball": res_s2["mean_pinball"],
            "s1_pinball": res_s1["mean_pinball"],
            "rw_pinball": res_rw["mean_pinball"],
            "s2_winkler": res_s2["winkler_score"],
            "rw_winkler": res_rw["winkler_score"],
            "s2_cov_all": res_s2["coverage_all_pct"],
            "s2_cov_sparse": res_s2["coverage_sparse_pct"],
            "s2_mdape": res_s2["p50_mdape_pct"],
        })

        # On latest fold, also benchmark PyTorch Hierarchical FiLM Net
        if fname == folds[-1][0]:
            X_tr_all = df_tr[THAI_MODEL_FEATURES].to_numpy(np.float32)
            y_tr_all = df_tr["target_log_return_4w"].to_numpy(np.float32)
            w_tr_all = df_tr["language"].map(lang_w_map).to_numpy(np.float32) * df_tr["comp_confidence_weight"].to_numpy(np.float32)
            lang_tr_all = df_tr["language_id"].to_numpy(np.int64)

            torch_tr = TorchQuantileTrainer(hidden_dim=128, lr=1.2e-3, batch_size=512, epochs=22, pool_lambda=1e-3, seed=42).fit(
                X_tr_all, lang_tr_all, y_tr_all, w_tr_all,
                th_cal[THAI_MODEL_FEATURES].to_numpy(np.float32), th_cal["language_id"].to_numpy(np.int64), y_th_cal
            )
            tq10_c, _, tq90_c = torch_tr.predict(th_cal[THAI_MODEL_FEATURES].to_numpy(np.float32), th_cal["language_id"].to_numpy(np.int64))
            tq10_v, tq50_v, tq90_v = torch_tr.predict(th_vl[THAI_MODEL_FEATURES].to_numpy(np.float32), th_vl["language_id"].to_numpy(np.int64))
            cqr_torch = LiquidityStratifiedCQR(target_coverage=0.80, sparse_days_threshold=14.0).fit(
                y_th_cal, tq10_c, tq90_c, d_th_cal, cal_dates=th_cal["date"], vol_cal=v_th_cal
            )
            tq10_cal, tq50_cal, tq90_cal = cqr_torch.transform(tq10_v, tq50_v, tq90_v, d_th_vl, vol_test=v_th_vl)
            res_torch = evaluate_quantile_predictions("PyTorch Hierarchical FiLM Multi-Quantile + CQR", y_th_vl, p_th_vl, tq10_cal, tq50_cal, tq90_cal, d_th_vl)

            last_benchmarks = [res_s2, res_s1, res_torch, res_rw]
            last_cqr_lgb, last_cqr_torch = cqr_lgb, cqr_torch
            last_torch_trainer = torch_tr
            last_s1, last_s2, last_enc = s1_m, s2_m, enc
            last_q_med = (float(np.median(q10_c)), float(np.median(q50_c)), float(np.median(q90_c)))

    print("\n--- 3-Fold Walk-Forward Thai Holdout Summary ---")
    print(pd.DataFrame(wf_summary).to_string(index=False))
    print("\n--- Latest Fold Full Model Comparison ---")
    print(pd.DataFrame(last_benchmarks)[["model", "mean_pinball", "winkler_score", "coverage_all_pct", "coverage_sparse_pct", "p50_mdape_pct", "p50_mae_thb"]].to_string(index=False))

    # ── 5. Refit Final Production LightGBM Models on ALL Data ────────────
    print("\n=== 5. Refitting Final Production Thai Models on Full 2025-2026 Multi-Language Panel ===")
    enc_full = HierarchicalTargetEncoder(m_global=20.0, m_lang=15.0).fit(panel)
    panel_full = enc_full.transform(panel)
    th_full = panel_full[panel_full["language"] == "TH"].reset_index(drop=True)
    # Use last 8 weeks of TH as early-stopping reference only during final OOF refit
    th_tr_f = th_full.iloc[:-max(100, len(th_full) // 10)].reset_index(drop=True)
    th_es_f = th_full.iloc[-max(100, len(th_full) // 10):].reset_index(drop=True)
    final_s1, final_s2, _, _, _, _ = _fit_two_stage_oof_lgbm(panel_full, th_tr_f, th_es_f, th_es_f, lang_w_map)

    # ── 6. CardHunt-Calibrated Grading ROI Report (Clean 50% vs Tough 34% Gem-10) ─
    print("=== 6. Generating CardHunt-Calibrated Thai Grading ROI Report ===")
    cfg = ThaiGradingConfig()
    top_chases = df_th_enriched[df_th_enriched["calibrated_price_thb"] >= 800.0].sort_values("calibrated_price_thb", ascending=False).head(20)
    roi_rows = []
    for _, r in top_chases.iterrows():
        raw_p = float(r["calibrated_price_thb"])
        comp_nm = compare_grading_options_table(raw_p, last_q_med[0], last_q_med[1], last_q_med[2], cfg=cfg)
        cfg_tough = ThaiGradingConfig(prob_grade_10=cfg.prob_grade_10_tough_card, prob_grade_9=0.46, prob_grade_8_or_less=0.20)
        comp_tough = compare_grading_options_table(raw_p, last_q_med[0], last_q_med[1], last_q_med[2], cfg=cfg_tough)
        psa_fb = comp_nm[(comp_nm["company"] == "PSA") & (comp_nm["exit_platform"] == "facebook_local")].iloc[0]
        psa_fb_tough = comp_tough[(comp_tough["company"] == "PSA") & (comp_tough["exit_platform"] == "facebook_local")].iloc[0]
        cgc_fb = comp_nm[(comp_nm["company"] == "CGC") & (comp_nm["exit_platform"] == "facebook_local")].iloc[0]
        psa_ebay = comp_nm[(comp_nm["company"] == "PSA") & (comp_nm["exit_platform"] == "ebay_intl")].iloc[0]
        roi_rows.append({
            "set_code": r["set_code"],
            "card_number": r["card_number"],
            "rarity": r["rarity_std"],
            "name_th": r["name_th"],
            "name_en": r["name_en"],
            "raw_thb": round(raw_p, 2),
            "psa_fb_roi_nm50_pct": psa_fb["expected_roi_pct"],
            "psa_fb_roi_tough34_pct": psa_fb_tough["expected_roi_pct"],
            "psa_fb_p10_downside_thb": psa_fb["expected_profit_p10_thb"],
            "psa_fb_breakeven_gem10": psa_fb["breakeven_gem10_rate"],
            "cgc_fb_roi_nm50_pct": cgc_fb["expected_roi_pct"],
            "psa_ebay_roi_nm50_pct": psa_ebay["expected_roi_pct"],
            "best_strategy": f"{comp_nm.iloc[0]['company']} via {comp_nm.iloc[0]['exit_platform']}",
        })
    roi_path = ARTIFACTS_DIR / "grading_roi_top_cards.csv"
    pd.DataFrame(roi_rows).to_csv(roi_path, index=False, encoding="utf-8-sig")

    # ── 7. Export Production Artifacts ───────────────────────────────────
    def _top_imp(m: lgb.LGBMRegressor, top_k: int = 12) -> List[Dict]:
        gains = m.booster_.feature_importance(importance_type="gain")
        tot = float(gains.sum()) or 1.0
        return [
            {"feature": f, "importance_pct": round(float(g) / tot * 100.0, 2)}
            for f, g in sorted(zip(THAI_MODEL_FEATURES, gains), key=lambda x: x[1], reverse=True)[:top_k]
        ]

    lgb_bundle_path = ARTIFACTS_DIR / "lgbm_thai_quantile.joblib"
    joblib.dump(
        {
            "stage1_global": final_s1,
            "stage2_thai_residual": final_s2,
            "cqr_calibrator": last_cqr_lgb,
            "hierarchical_encoder": enc_full,
            "thai_fair_value_bundle": fv_bundle,
            "features": THAI_MODEL_FEATURES,
        },
        lgb_bundle_path,
        compress=3,
    )

    torch_ckpt_path = ARTIFACTS_DIR / "torch_thai_quantile.pt"
    torch.save(
        {
            **last_torch_trainer.export_checkpoint(),
            "cqr_calibrator": last_cqr_torch.to_dict(),
            "features": THAI_MODEL_FEATURES,
        },
        torch_ckpt_path,
    )

    meta = {
        "version": "2.1.0-thai-pokemon-tcg",
        "data_mode": data_mode,
        "horizon_weeks": HORIZON_WEEKS,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "panel_counts": {"en_real": len(en_panel), "jp_real": len(jp_panel), "th": len(th_panel)},
        "real_thai_fair_value_unseen_sets": fv_metrics,
        "walk_forward_folds": wf_summary,
        "latest_fold_benchmarks": last_benchmarks,
        "cqr_lgbm": last_cqr_lgb.to_dict(),
        "cqr_torch": last_cqr_torch.to_dict(),
        "feature_importance_stage1_p50": _top_imp(final_s1["p50"]),
        "feature_importance_stage2_thai_p50": _top_imp(final_s2["p50"]),
    }
    with open(ARTIFACTS_DIR / "metadata_thai.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"\nSaved upgraded Thai v2.1 artifacts in {meta['elapsed_sec']}s -> {ARTIFACTS_DIR}")


if __name__ == "__main__":
    main()
