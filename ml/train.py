"""
End-to-end Quant Time-Series ML pipeline for Pokémon TCG 4-Week Price Forecasting
using real TCGplayer weekly sales & price history (3,658 cards, 52 weeks/card).

Methodology:
  - Purged Chronological Split (no overlapping 4-week forecast horizons between train & val)
  - Target: 4-week forward log-return log(P_{t+4} / P_t) -> converted back to USD & THB
  - Models exported to joblib bundle:
      1. forecast_return      (4-week forward log-return LightGBM regressor)
      2. forecast_p10         (10th percentile downside return bound)
      3. forecast_p90         (90th percentile upside return bound)
      4. bullish_clf          (Binary classifier: >= +5% return in 4 weeks)
      5. coldstart_fair_value (Card fundamentals-only Fair Market Value estimator)
"""

import json
import re
import shutil
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import (
    average_precision_score,
    mean_absolute_error,
    mean_squared_error,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
ARTIFACTS_DIR = BASE_DIR / "artifacts"
API_ARTIFACTS_DIR = BASE_DIR.parent / "api" / "artifacts"
WEB_SAMPLES_DIR = BASE_DIR.parent / "web" / "public" / "samples"

USD_TO_THB = 34.5
HORIZON_WEEKS = 4
BULLISH_THRESHOLD = 0.05  # +5% return in 4 weeks

FUNDAMENTAL_FEATURES = [
    "card_age_years",
    "is_vintage",
    "is_holofoil",
    "popularity_rank_num",
    "is_top50_pokemon",
    "rarity_te",
    "series_te",
    "artist_te",
]

QUANT_FEATURES = [
    "log_price_t",
    "return_1w",
    "return_2w",
    "return_4w",
    "return_8w",
    "ma_4w_ratio",
    "ma_12w_ratio",
    "volatility_4w",
    "volatility_8w",
    "dist_from_12w_high",
    "rsi_4w",
    "vol_1w_log",
    "vol_ma_4w_log",
    "vol_surge_ratio",
]

FORECAST_FEATURES = QUANT_FEATURES + FUNDAMENTAL_FEATURES


def rmse(y_true, y_pred) -> float:
    return float(np.sqrt(mean_squared_error(y_true, y_pred)))


def parse_popularity(val) -> float:
    if pd.isna(val):
        return 500.0
    m = re.search(r"(\d+)", str(val))
    return float(m.group(1)) if m else 500.0


def load_panel_dataset() -> tuple[pd.DataFrame, pd.DataFrame]:
    cards = pd.read_csv(DATA_DIR / "pokemon_cards.csv")
    cards["id"] = cards["id"].astype(str).str.strip()
    cards["release_dt"] = pd.to_datetime(cards["release_date"], errors="coerce")
    cards["popularity_rank_num"] = cards["popularity_rank"].apply(parse_popularity)
    cards["is_top50_pokemon"] = (cards["popularity_rank_num"] <= 50).astype(int)
    cards["rarity"] = cards["rarity"].fillna("Unknown").astype(str).str.strip()
    cards["series"] = cards["series"].fillna("Unknown").astype(str).str.strip()
    cards["artist"] = cards["artist"].fillna("Unknown").astype(str).str.strip()
    cards["collection"] = cards["collection"].fillna("Unknown").astype(str).str.strip()

    hist_dir = DATA_DIR / "price_history"
    csv_files = list(hist_dir.rglob("*.csv"))
    print(f"Loading {len(csv_files):,} weekly price history files...")

    frames = []
    for fpath in csv_files:
        stem = fpath.stem  # e.g. base1-10_Holofoil
        if "_" in stem:
            card_id, variant = stem.split("_", 1)
        else:
            card_id, variant = stem, "Holofoil"

        try:
            df = pd.read_csv(fpath)
        except Exception:
            continue
        if len(df) < 16 or "price" not in df.columns or "end_date" not in df.columns:
            continue

        df["price"] = pd.to_numeric(df["price"], errors="coerce")
        df["quantity_sold"] = pd.to_numeric(df.get("quantity_sold", 0), errors="coerce").fillna(0.0)
        df["end_date"] = pd.to_datetime(df["end_date"], errors="coerce")
        df = df.dropna(subset=["end_date", "price"]).sort_values("end_date").reset_index(drop=True)
        df = df[df["price"] >= 0.25].copy()
        if len(df) < 16:
            continue

        # Compute strictly past-only Quant technical features per card-variant
        p = df["price"].to_numpy(dtype=np.float64)
        q = df["quantity_sold"].to_numpy(dtype=np.float64)
        s_p = pd.Series(p)
        s_q = pd.Series(q)
        s_logp = np.log(s_p)
        s_ret1 = s_logp.diff(1)

        df["card_id"] = card_id
        df["variant"] = variant.replace("_", " ")
        df["card_variant_id"] = stem
        df["sales_tier"] = fpath.parent.name
        df["log_price_t"] = s_logp.values
        df["return_1w"] = s_ret1.fillna(0.0).clip(-1.0, 1.0).values
        df["return_2w"] = s_logp.diff(2).fillna(0.0).clip(-1.2, 1.2).values
        df["return_4w"] = s_logp.diff(4).fillna(0.0).clip(-1.5, 1.5).values
        df["return_8w"] = s_logp.diff(8).fillna(0.0).clip(-2.0, 2.0).values

        ma4 = s_p.rolling(4, min_periods=1).mean()
        ma12 = s_p.rolling(12, min_periods=1).mean()
        max12 = s_p.rolling(12, min_periods=1).max()
        df["ma_4w_ratio"] = np.clip((s_p / ma4).values, 0.4, 2.5)
        df["ma_12w_ratio"] = np.clip((s_p / ma12).values, 0.3, 3.0)
        df["dist_from_12w_high"] = np.clip((s_p / max12 - 1.0).values, -0.9, 0.0)

        df["volatility_4w"] = s_ret1.rolling(4, min_periods=2).std().fillna(0.0).clip(0.0, 1.0).values
        df["volatility_8w"] = s_ret1.rolling(8, min_periods=2).std().fillna(0.0).clip(0.0, 1.0).values

        # 4-week RSI (0..100)
        gain = s_ret1.clip(lower=0.0).rolling(4, min_periods=1).mean()
        loss = (-s_ret1.clip(upper=0.0)).rolling(4, min_periods=1).mean()
        rs = gain / (loss + 1e-6)
        df["rsi_4w"] = (100.0 - (100.0 / (1.0 + rs))).fillna(50.0).values

        vol_ma4 = s_q.rolling(4, min_periods=1).mean()
        df["vol_1w_log"] = np.log1p(np.maximum(0.0, q))
        df["vol_ma_4w_log"] = np.log1p(np.maximum(0.0, vol_ma4.values))
        df["vol_surge_ratio"] = np.clip((q / (vol_ma4.values + 1.0)), 0.0, 10.0)

        # Forward target (t + 4 weeks)
        df["target_price_4w"] = s_p.shift(-HORIZON_WEEKS).values
        df["target_end_date"] = df["end_date"].shift(-HORIZON_WEEKS)
        df["target_log_return_4w"] = np.log(df["target_price_4w"] / df["price"])
        frames.append(df)

    panel = pd.concat(frames, ignore_index=True)
    panel = panel.merge(
        cards[
            [
                "id",
                "name",
                "rarity",
                "collection",
                "series",
                "release_dt",
                "release_date",
                "artist",
                "images_url",
                "popularity_rank",
                "popularity_rank_num",
                "is_top50_pokemon",
            ]
        ],
        left_on="card_id",
        right_on="id",
        how="inner",
    )

    panel["card_age_years"] = (
        (panel["end_date"] - panel["release_dt"]).dt.days / 365.25
    ).fillna(5.0).clip(0.0, 30.0)
    panel["is_vintage"] = (panel["card_age_years"] >= 15.0).astype(int)
    panel["is_holofoil"] = (panel["variant"].str.lower() == "holofoil").astype(int)
    return panel, cards


def fit_encoders(df_train: pd.DataFrame, smoothing_m: float = 20.0) -> dict:
    # Deduplicate to card-variant mean log price so high-row cards don't bias fundamental TE
    card_lvl = (
        df_train.groupby("card_variant_id")
        .agg(
            log_p=("log_price_t", "mean"),
            rarity=("rarity", "first"),
            series=("series", "first"),
            artist=("artist", "first"),
        )
        .reset_index()
    )
    gm_log = float(card_lvl["log_p"].mean())

    def _te(col: str) -> dict:
        g = card_lvl.groupby(col)["log_p"].agg(["count", "mean"])
        sm = (g["count"] * g["mean"] + smoothing_m * gm_log) / (g["count"] + smoothing_m)
        return {str(k): round(float(v), 4) for k, v in sm.items()}

    return {
        "global_mean_log_price": round(gm_log, 4),
        "rarity_te": _te("rarity"),
        "series_te": _te("series"),
        "artist_te": _te("artist"),
        "rarities": sorted(card_lvl["rarity"].value_counts().head(25).index.astype(str).tolist()),
        "series_list": sorted(card_lvl["series"].value_counts().head(20).index.astype(str).tolist()),
        "artists": sorted(card_lvl["artist"].value_counts().head(40).index.astype(str).tolist()),
    }


def apply_encoders(df: pd.DataFrame, enc: dict) -> pd.DataFrame:
    out = df.copy()
    gm = enc["global_mean_log_price"]
    out["rarity_te"] = out["rarity"].map(enc["rarity_te"]).fillna(gm)
    out["series_te"] = out["series"].map(enc["series_te"]).fillna(gm)
    out["artist_te"] = out["artist"].map(enc["artist_te"]).fillna(gm)
    return out


def main() -> None:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    print("=== 1. Building Weekly Panel Dataset ===")
    panel_all, _ = load_panel_dataset()
    print(
        f"Total weekly panel rows: {len(panel_all):,} | "
        f"Unique card-variants: {panel_all['card_variant_id'].nunique():,} | "
        f"Date range: {panel_all['end_date'].min().date()} -> {panel_all['end_date'].max().date()}"
    )

    # Filter rows that have valid 4-week forward targets & drop initial 8 warmup weeks per card
    sup = panel_all.dropna(subset=["target_price_4w", "target_log_return_4w", "target_end_date"]).copy()
    sup = sup[sup["target_log_return_4w"].between(-1.2, 1.2)].copy()
    sup["target_bullish"] = (sup["target_log_return_4w"] >= np.log(1.0 + BULLISH_THRESHOLD)).astype(int)

    # ── 2. Purged Chronological Split (Zero Overlapping 4-Week Horizons!) ─
    max_date = sup["end_date"].max()
    val_start = max_date - pd.Timedelta(weeks=7)  # Last 8 prediction weeks = holdout
    # Purge gap: training target_end_date must be STRICTLY < val_start!
    train_mask = sup["target_end_date"] < val_start
    val_mask = sup["end_date"] >= val_start

    df_tr_raw = sup[train_mask].copy()
    df_vl_raw = sup[val_mask].copy()
    print(
        f"Purged Chronological Split (val_start={val_start.date()}) -> "
        f"Train: {len(df_tr_raw):,} | Holdout Val: {len(df_vl_raw):,} | "
        f"Val Bullish (+5%) rate: {df_vl_raw['target_bullish'].mean():.1%}"
    )

    enc_cv = fit_encoders(df_tr_raw)
    df_tr = apply_encoders(df_tr_raw, enc_cv)
    df_vl = apply_encoders(df_vl_raw, enc_cv)

    X_tr = df_tr[FORECAST_FEATURES].to_numpy(dtype=np.float32)
    y_tr_ret = df_tr["target_log_return_4w"].to_numpy(dtype=np.float32)
    y_tr_bull = df_tr["target_bullish"].to_numpy(dtype=np.int32)

    X_vl = df_vl[FORECAST_FEATURES].to_numpy(dtype=np.float32)
    y_vl_ret = df_vl["target_log_return_4w"].to_numpy(dtype=np.float32)
    y_vl_price = df_vl["target_price_4w"].to_numpy(dtype=np.float64)
    p_now_vl = df_vl["price"].to_numpy(dtype=np.float64)
    y_vl_bull = df_vl["target_bullish"].to_numpy(dtype=np.int32)

    def eval_forecast(name: str, mode: str, pred_ret: np.ndarray, notes: str) -> dict:
        pred_price = p_now_vl * np.exp(np.clip(pred_ret, -0.8, 0.8))
        r_log = rmse(y_vl_ret, pred_ret)
        r_usd = rmse(y_vl_price, pred_price)
        m_usd = float(mean_absolute_error(y_vl_price, pred_price))
        mape = float(np.mean(np.abs(y_vl_price - pred_price) / np.maximum(y_vl_price, 0.25)) * 100.0)
        return {
            "model": name,
            "mode": mode,
            "rmse_log_return": round(r_log, 4),
            "rmse_usd": round(r_usd, 2),
            "mae_usd": round(m_usd, 2),
            "mape_pct": round(mape, 2),
            "notes": notes,
        }

    benchmarks = []

    # Baseline 1: Naive Persistence (Random Walk: P_{t+4} = P_t => return = 0)
    naive_ret = np.zeros_like(y_vl_ret)
    benchmarks.append(
        eval_forecast(
            "Baseline: Naive Random Walk (ราคาเท่าเดิม)",
            "Baseline",
            naive_ret,
            "สมมติราคาอีก 4 สัปดาห์เท่ากับราคาปัจจุบัน (Benchmark มาตรฐานงาน Quant)",
        )
    )

    # Model 1: Ridge Regression on Log-Return
    ridge = Pipeline([("scaler", StandardScaler()), ("ridge", Ridge(alpha=200.0))]).fit(X_tr, y_tr_ret)
    ridge_ret = ridge.predict(X_vl)
    benchmarks.append(
        eval_forecast(
            "Ridge Regression (Linear Momentum)",
            "Forecast",
            ridge_ret,
            "โมเดลเชิงเส้นบน Momentum, Volatility และ Volume Surge",
        )
    )

    # Model 2: LightGBM 4-Week Return Forecast
    lgb_params = dict(
        n_estimators=220,
        learning_rate=0.03,
        num_leaves=31,
        min_child_samples=80,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=2.0,
        reg_lambda=10.0,
        random_state=42,
        n_jobs=-1,
        verbose=-1,
    )
    lgb_ret_cv = lgb.LGBMRegressor(**lgb_params).fit(X_tr, y_tr_ret)
    lgb_ret_pred = lgb_ret_cv.predict(X_vl)
    benchmarks.append(
        eval_forecast(
            "LightGBM — 4-Week Return Forecast (Quant)",
            "Forecast",
            lgb_ret_pred,
            "ทำนาย 4-week log-return จาก Momentum + Liquidity + Card Fundamentals",
        )
    )

    # Quantile P10 / P90 coverage check on holdout!
    p10_cv = lgb.LGBMRegressor(
        objective="quantile", alpha=0.10, n_estimators=160, learning_rate=0.04,
        num_leaves=31, min_child_samples=80, random_state=42, n_jobs=-1, verbose=-1
    ).fit(X_tr, y_tr_ret)
    p90_cv = lgb.LGBMRegressor(
        objective="quantile", alpha=0.90, n_estimators=160, learning_rate=0.04,
        num_leaves=31, min_child_samples=80, random_state=42, n_jobs=-1, verbose=-1
    ).fit(X_tr, y_tr_ret)
    q10_vl = p10_cv.predict(X_vl)
    q90_vl = p90_cv.predict(X_vl)
    band_coverage = float(np.mean((y_vl_ret >= q10_vl) & (y_vl_ret <= q90_vl)) * 100.0)

    # Bullish Classifier (>= +5% in 4 weeks)
    bull_cv = lgb.LGBMClassifier(
        n_estimators=180, learning_rate=0.04, num_leaves=31, min_child_samples=80,
        subsample=0.8, colsample_bytree=0.8, class_weight="balanced",
        random_state=42, n_jobs=-1, verbose=-1
    ).fit(X_tr, y_tr_bull)
    bull_probs = bull_cv.predict_proba(X_vl)[:, 1]
    bull_auc = float(roc_auc_score(y_vl_bull, bull_probs))
    bull_pr = float(average_precision_score(y_vl_bull, bull_probs))

    # Cold-Start Fair Value Model (card-level fundamentals only — evaluated on unique cards)
    cs_tr = df_tr.groupby("card_variant_id").last().reset_index()
    cs_vl = df_vl.groupby("card_variant_id").last().reset_index()
    cs_cv = lgb.LGBMRegressor(
        n_estimators=180, learning_rate=0.05, num_leaves=31, min_child_samples=20,
        random_state=42, n_jobs=-1, verbose=-1
    ).fit(cs_tr[FUNDAMENTAL_FEATURES].to_numpy(dtype=np.float32), cs_tr["log_price_t"].to_numpy(dtype=np.float32))
    cs_vl_log_pred = cs_cv.predict(cs_vl[FUNDAMENTAL_FEATURES].to_numpy(dtype=np.float32))
    cs_log_rmse = rmse(cs_vl["log_price_t"].to_numpy(), cs_vl_log_pred)

    for b in benchmarks:
        print(f"  {b['model']} -> Log-Return RMSE: {b['rmse_log_return']} | USD RMSE: ${b['rmse_usd']} | MAPE: {b['mape_pct']}%")
    print(f"  P10–P90 Interval Coverage on Holdout: {band_coverage:.1f}% (target ~80%)")
    print(f"  Bullish (+5%) Classifier ROC-AUC: {bull_auc:.4f} | PR-AUC: {bull_pr:.4f}")
    print(f"  Cold-Start Fair Value Log-Price RMSE: {cs_log_rmse:.4f}")

    # ── 3. Refit Final Production Models on Full Supervised History ──────
    print("\n=== 2. Refitting Final 5 LightGBM Models on Full Panel ===")
    enc_full = fit_encoders(panel_all)
    sup_full = apply_encoders(sup, enc_full)
    panel_full = apply_encoders(panel_all, enc_full)

    X_full = sup_full[FORECAST_FEATURES].to_numpy(dtype=np.float32)
    y_full_ret = sup_full["target_log_return_4w"].to_numpy(dtype=np.float32)
    y_full_bull = sup_full["target_bullish"].to_numpy(dtype=np.int32)

    final_ret = lgb.LGBMRegressor(**lgb_params).fit(X_full, y_full_ret)
    final_p10 = lgb.LGBMRegressor(
        objective="quantile", alpha=0.10, n_estimators=160, learning_rate=0.04,
        num_leaves=31, min_child_samples=80, random_state=42, n_jobs=-1, verbose=-1
    ).fit(X_full, y_full_ret)
    final_p90 = lgb.LGBMRegressor(
        objective="quantile", alpha=0.90, n_estimators=160, learning_rate=0.04,
        num_leaves=31, min_child_samples=80, random_state=42, n_jobs=-1, verbose=-1
    ).fit(X_full, y_full_ret)
    final_bull = lgb.LGBMClassifier(
        n_estimators=180, learning_rate=0.04, num_leaves=31, min_child_samples=80,
        subsample=0.8, colsample_bytree=0.8, class_weight="balanced",
        random_state=42, n_jobs=-1, verbose=-1
    ).fit(X_full, y_full_bull)

    latest_per_card = panel_full.sort_values("end_date").groupby("card_variant_id").last().reset_index()
    final_cs = lgb.LGBMRegressor(
        n_estimators=180, learning_rate=0.05, num_leaves=31, min_child_samples=20,
        random_state=42, n_jobs=-1, verbose=-1
    ).fit(
        latest_per_card[FUNDAMENTAL_FEATURES].to_numpy(dtype=np.float32),
        latest_per_card["log_price_t"].to_numpy(dtype=np.float32),
    )

    bundle_path = ARTIFACTS_DIR / "model_bundle.joblib"
    joblib.dump(
        {
            "forecast_return": final_ret,
            "forecast_p10": final_p10,
            "forecast_p90": final_p90,
            "bullish_clf": final_bull,
            "coldstart_fair_value": final_cs,
        },
        bundle_path,
        compress=3,
    )
    bundle_mb = round(bundle_path.stat().st_size / (1024 * 1024), 2)

    # ── 4. Build Searchable Card Catalog (with 52-week history & real images!) ─
    print("\n=== 3. Exporting Searchable Pokémon Card Catalog & Sample Portfolio CSVs ===")
    # Sort by popularity & sales volume so iconic cards (Charizard, Pikachu, Umbreon...) appear first
    latest_per_card["sort_score"] = (
        (latest_per_card["is_top50_pokemon"] * 1000)
        + np.log1p(latest_per_card["price"]) * 50
        + latest_per_card["vol_ma_4w_log"] * 100
    )
    top_cards_df = latest_per_card.sort_values("sort_score", ascending=False).head(1200).copy()
    top_ids = set(top_cards_df["card_variant_id"].tolist())

    # Group 52-week history arrays for fast API lookup
    hist_subset = panel_full[panel_full["card_variant_id"].isin(top_ids)].sort_values(["card_variant_id", "end_date"])
    hist_lookup = {}
    for cid, grp in hist_subset.groupby("card_variant_id"):
        hist_lookup[cid] = [
            {
                "date": d.strftime("%Y-%m-%d"),
                "price_usd": round(float(pr), 2),
                "volume": int(vo),
            }
            for d, pr, vo in zip(grp["end_date"], grp["price"], grp["quantity_sold"])
        ]

    catalog = []
    for _, r in top_cards_df.iterrows():
        cid = r["card_variant_id"]
        catalog.append({
            "card_variant_id": cid,
            "card_id": str(r["card_id"]),
            "name": str(r["name"]),
            "variant": str(r["variant"]),
            "rarity": str(r["rarity"]),
            "collection": str(r["collection"]),
            "series": str(r["series"]),
            "artist": str(r["artist"]),
            "release_date": str(r["release_date"]),
            "popularity_rank": str(r["popularity_rank"]),
            "popularity_rank_num": int(r["popularity_rank_num"]),
            "images_url": str(r["images_url"]),
            "latest_price_usd": round(float(r["price"]), 2),
            "latest_volume": int(r["quantity_sold"]),
            "return_4w_pct": round(float((np.exp(r["return_4w"]) - 1.0) * 100.0), 1),
            "features": {f: round(float(r[f]), 5) for f in FORECAST_FEATURES},
            "history": hist_lookup.get(cid, []),
        })

    catalog_path = ARTIFACTS_DIR / "cards_catalog.json"
    with open(catalog_path, "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False)
    print(f"Saved catalog ({len(catalog)} cards, {catalog_path.stat().st_size / 1e6:.2f} MB)")

    def top_importances(model, feat_names, top_k=12):
        gains = model.booster_.feature_importance(importance_type="gain")
        total = float(gains.sum()) or 1.0
        pairs = sorted(zip(feat_names, gains), key=lambda x: x[1], reverse=True)[:top_k]
        return [{"feature": f, "importance_pct": round(float(g) / total * 100.0, 2)} for f, g in pairs]

    # Market index weekly median/mean price for EDA chart
    weekly_mkt = (
        panel_full.groupby("end_date")
        .agg(mean_usd=("price", "mean"), total_vol=("quantity_sold", "sum"), n_cards=("card_variant_id", "nunique"))
        .reset_index()
        .sort_values("end_date")
    )
    weekly_mkt = weekly_mkt[weekly_mkt["n_cards"] >= 500].tail(48)
    market_trend = [
        {
            "date": row["end_date"].strftime("%Y-%m-%d"),
            "avg_price_usd": round(float(row["mean_usd"]), 2),
            "avg_price_thb": round(float(row["mean_usd"] * USD_TO_THB), 0),
            "total_volume": int(row["total_vol"]),
        }
        for _, row in weekly_mkt.iterrows()
    ]

    metadata = {
        "version": "1.0.0-pokemon-tcg",
        "serving_stack": "FastAPI + LightGBM (joblib)",
        "usd_to_thb": USD_TO_THB,
        "horizon_weeks": HORIZON_WEEKS,
        "bullish_threshold_pct": int(BULLISH_THRESHOLD * 100),
        "bundle_size_mb": bundle_mb,
        "forecast_features": FORECAST_FEATURES,
        "fundamental_features": FUNDAMENTAL_FEATURES,
        "encoders": enc_full,
        "benchmarks": sorted(benchmarks, key=lambda x: x["rmse_log_return"]),
        "quantile_coverage_pct": round(band_coverage, 1),
        "bullish_classifier_metrics": {
            "roc_auc": round(bull_auc, 4),
            "pr_auc": round(bull_pr, 4),
            "val_bullish_rate_pct": round(float(y_vl_bull.mean() * 100.0), 1),
        },
        "coldstart_log_rmse": round(cs_log_rmse, 4),
        "feature_importance_forecast": top_importances(final_ret, FORECAST_FEATURES),
        "feature_importance_bullish": top_importances(final_bull, FORECAST_FEATURES),
        "feature_importance_fair_value": top_importances(final_cs, FUNDAMENTAL_FEATURES, top_k=8),
        "eda": {
            "total_weekly_rows": int(len(panel_full)),
            "unique_cards": int(panel_full["card_variant_id"].nunique()),
            "median_price_usd": round(float(latest_per_card["price"].median()), 2),
            "mean_price_usd": round(float(latest_per_card["price"].mean()), 2),
            "max_price_usd": round(float(latest_per_card["price"].max()), 2),
            "market_trend": market_trend,
        },
    }

    with open(ARTIFACTS_DIR / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    # Sample Portfolio CSVs (25 iconic cards — mix of Forecast + Cold-Start)
    iconic_names = ["Charizard", "Pikachu", "Umbreon", "Mewtwo", "Lugia", "Rayquaza", "Gengar", "Espeon", "Blastoise", "Venusaur", "Mew", "Eevee", "Dragonite", "Gyarados"]
    iconic_df = top_cards_df[top_cards_df["name"].str.contains("|".join(iconic_names), case=False, na=False)].drop_duplicates(subset=["name"]).head(25)
    if len(iconic_df) < 25:
        extra = top_cards_df[~top_cards_df["card_variant_id"].isin(iconic_df["card_variant_id"])].head(25 - len(iconic_df))
        iconic_df = pd.concat([iconic_df, extra], ignore_index=True)

    sample_base = pd.DataFrame({
        "card_id": iconic_df["card_id"].values,
        "card_name": iconic_df["name"].values,
        "variant": iconic_df["variant"].values,
        "rarity": iconic_df["rarity"].values,
        "series": iconic_df["series"].values,
        "collection": iconic_df["collection"].values,
        "artist": iconic_df["artist"].values,
        "release_date": iconic_df["release_date"].values,
        "popularity_rank": iconic_df["popularity_rank"].values,
        "quantity_owned": [1 if i % 4 != 0 else 2 for i in range(len(iconic_df))],
        "images_url": iconic_df["images_url"].values,
    })
    sample_base.to_csv(ARTIFACTS_DIR / "sample_portfolio_coldstart.csv", index=False)

    sample_mixed = sample_base.copy()
    sample_mixed["current_price_usd"] = iconic_df["price"].round(2).values
    sample_mixed["return_1w_pct"] = ((np.exp(iconic_df["return_1w"].values) - 1.0) * 100.0).round(2)
    sample_mixed["return_4w_pct"] = ((np.exp(iconic_df["return_4w"].values) - 1.0) * 100.0).round(2)
    sample_mixed["volatility_4w"] = iconic_df["volatility_4w"].round(4).values
    sample_mixed["weekly_volume"] = iconic_df["quantity_sold"].astype(int).values
    # Blank out last 6 cards' current price/history to demonstrate Dual-Model Fair-Value Cold-Start!
    sample_mixed.loc[sample_mixed.index[-6:], [
        "current_price_usd", "return_1w_pct", "return_4w_pct", "volatility_4w", "weekly_volume"
    ]] = np.nan
    sample_mixed.to_csv(ARTIFACTS_DIR / "sample_portfolio_mixed.csv", index=False)

    # Copy artifacts to api/artifacts and samples to web/public/samples
    API_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    WEB_SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    for fn in ["model_bundle.joblib", "metadata.json", "cards_catalog.json"]:
        shutil.copy2(ARTIFACTS_DIR / fn, API_ARTIFACTS_DIR / fn)
    for fn in ["sample_portfolio_coldstart.csv", "sample_portfolio_mixed.csv"]:
        shutil.copy2(ARTIFACTS_DIR / fn, WEB_SAMPLES_DIR / fn)

    print(f"\nSaved joblib ({bundle_mb} MB), catalog & sample CSVs successfully!")


if __name__ == "__main__":
    main()
