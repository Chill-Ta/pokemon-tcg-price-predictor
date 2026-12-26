"""
Enrich the Thai Pokémon TCG catalog and retrain the Thai Fair Value Quantile
model (LightGBM P10/P50/P90 + CQR) using real Thai liquidity, stock, shop-count,
collector-likes, and consensus-price signals from TCG Thailand (`tcgthailand.com`)
combined with CardStreet Thailand.

Also repairs older Thai S9 SR and AS1a-168-th images using verified HTTP 200
Thai scans from TCG Thailand and updates `vercel-api/api/data/thai_cards_catalog.json.gz`.

Usage:
    python model/thai_market/enrich_with_tcgthailand.py
"""

from __future__ import annotations

import gzip
import json
import math
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

REPO_DIR = Path(__file__).resolve().parent.parent.parent
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from model.thai_market.features import extract_collectibility_flags, parse_card_number_features
from model.thai_market.set_mapping import THAI_RARITY_JP_PARITY_PRIOR, attach_jp_anchors_and_lags
from model.thai_market.validation import enforce_non_crossing

TH_DATA_DIR = REPO_DIR / "model" / "data" / "thai_market"
API_ART_DIR = REPO_DIR / "api" / "artifacts"
VERCEL_DATA_DIR = REPO_DIR / "vercel-api" / "api" / "data"

REPAIR_IMAGE_UIDS = {
    "AS1a-168-th",
    "S9-102-TH",
    "S9-103-TH",
    "S9-113-TH",
    "S9-114-TH",
    "S9-115-TH",
    "S9-116-TH",
    "S9-118-TH",
}


def _norm_set(s: str) -> str:
    return re.sub(r"[\s\-]+T$", "", str(s or "").strip().upper())


def _num_pfx(s: str) -> str:
    m = re.match(r"0*(\d+)", str(s or "").strip())
    return m.group(1) if m else ""


def _signal_th(exp_ret_pct: float) -> str:
    if exp_ret_pct >= 3.0:
        return "แนวโน้มขึ้น"
    if exp_ret_pct <= -3.0:
        return "แนวโน้มลง"
    return "ทรงตัว"


def main() -> None:
    t0 = time.perf_counter()

    tcg = pd.read_csv(TH_DATA_DIR / "tcgthailand_thai_cards.csv")
    df_th = pd.read_csv(TH_DATA_DIR / "thai_cards_clean.csv")
    df_jp = pd.read_csv(TH_DATA_DIR / "jp_tcgcsv_prices.csv")

    tcg["sc_norm"] = tcg["set_code"].apply(_norm_set)
    tcg["npfx"] = tcg["card_number"].apply(_num_pfx)
    tcg_agg = (
        tcg[tcg["npfx"] != ""]
        .groupby(["sc_norm", "npfx"], as_index=False)
        .agg(
            tcgth_min_price=("min_price_thb", lambda s: float(s[s > 0].min()) if (s > 0).any() else np.nan),
            tcgth_stock=("stock_quantity", "sum"),
            tcgth_shops=("shop_count", "sum"),
            tcgth_likes=("number_of_liked", "sum"),
            tcgth_desired=("total_desired", "sum"),
            tcgth_image=("image_url", "first"),
        )
    )
    tcg_map: Dict[tuple[str, str], Dict[str, Any]] = {
        (r["sc_norm"], r["npfx"]): r.to_dict() for _, r in tcg_agg.iterrows()
    }

    # Build full training table for upgraded Thai Fair Value Quantile model
    df = attach_jp_anchors_and_lags(df_th, df_jp)
    df["sc_norm"] = df["set_code"].apply(_norm_set)
    df["npfx"] = df["card_number"].apply(_num_pfx)
    df = df.merge(tcg_agg, on=["sc_norm", "npfx"], how="left")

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

    # Non-price Thai liquidity & demand features from TCG Thailand
    df["tcgth_log_stock"] = np.log1p(df["tcgth_stock"].fillna(0.0))
    df["tcgth_log_shops"] = np.log1p(df["tcgth_shops"].fillna(0.0))
    df["tcgth_log_likes"] = np.log1p(df["tcgth_likes"].fillna(0.0))
    df["tcgth_has_stock"] = (df["tcgth_stock"].fillna(0.0) > 0).astype(float)
    df["tcgth_likes_per_stock"] = df["tcgth_likes"].fillna(0.0) / (df["tcgth_stock"].fillna(0.0) + 1.0)

    fv_feats = [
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
        "tcgth_log_stock",
        "tcgth_log_shops",
        "tcgth_log_likes",
        "tcgth_has_stock",
        "tcgth_likes_per_stock",
    ]

    # Train P10 / P50 / P90 LightGBM Quantile Fair Value + CQR calibration on unseen sets
    train_df = df[df["calibrated_price_thb"] >= 15.0].copy().reset_index(drop=True)
    y_all = np.log(train_df["calibrated_price_thb"].to_numpy()) - train_df["anchor_log_base"].to_numpy()
    gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
    tr_idx, cal_idx = next(gss.split(train_df, y_all, groups=train_df["set_code"].astype(str)))

    models: Dict[str, lgb.LGBMRegressor] = {}
    for q_name, alpha in [("p10", 0.10), ("p50", 0.50), ("p90", 0.90)]:
        m = lgb.LGBMRegressor(
            objective="quantile",
            alpha=alpha,
            n_estimators=220,
            learning_rate=0.04,
            num_leaves=23,
            min_child_samples=20,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            verbose=-1,
        )
        m.fit(train_df.iloc[tr_idx][fv_feats], y_all[tr_idx])
        models[q_name] = m

    cal_q10 = models["p10"].predict(train_df.iloc[cal_idx][fv_feats])
    cal_q90 = models["p90"].predict(train_df.iloc[cal_idx][fv_feats])
    y_cal = y_all[cal_idx]
    scores = np.maximum(cal_q10 - y_cal, y_cal - cal_q90)
    cqr_off = float(max(0.0, np.quantile(scores, 0.80)))

    cal_pred50 = np.exp(train_df.iloc[cal_idx]["anchor_log_base"].to_numpy() + models["p50"].predict(train_df.iloc[cal_idx][fv_feats]))
    cal_true = train_df.iloc[cal_idx]["calibrated_price_thb"].to_numpy()
    cal_mdape = float(np.median(np.abs(cal_pred50 - cal_true) / cal_true) * 100.0)
    print(f"Trained upgraded Thai Fair Value model (17 features incl. TCG Thailand): unseen-set cal MdAPE={cal_mdape:.2f}%, CQR offset={cqr_off:.4f}")

    # Refit on 100% of training data for final production predictions
    for q_name, alpha in [("p10", 0.10), ("p50", 0.50), ("p90", 0.90)]:
        models[q_name].fit(train_df[fv_feats], y_all)

    # Index df by card_uid for fast scoring of all 5,000 catalog cards
    df_by_uid = df.drop_duplicates(subset=["card_uid"]).set_index("card_uid")

    cat_path = API_ART_DIR / "thai_cards_catalog.json"
    cat: List[Dict[str, Any]] = json.load(open(cat_path, encoding="utf-8"))

    uids = [c["card_uid"] for c in cat]
    present_mask = [u in df_by_uid.index for u in uids]
    sub_score = df_by_uid.loc[[u for u, ok in zip(uids, present_mask) if ok]].reset_index()

    base = sub_score["anchor_log_base"].to_numpy()
    q10 = base + models["p10"].predict(sub_score[fv_feats]) - cqr_off
    q50 = base + models["p50"].predict(sub_score[fv_feats])
    q90 = base + models["p90"].predict(sub_score[fv_feats]) + cqr_off
    q10, q50, q90 = enforce_non_crossing(q10, q50, q90)

    fv_by_uid = {
        str(sub_score["card_uid"].iloc[i]): (
            round(float(np.exp(np.clip(q10[i], 0.0, 12.0))), 2),
            round(float(np.exp(np.clip(q50[i], 0.0, 12.0))), 2),
            round(float(np.exp(np.clip(q90[i], 0.0, 12.0))), 2),
        )
        for i in range(len(sub_score))
    }

    consensus_updated = 0
    images_repaired = 0
    matched_tcgth = 0

    for c in cat:
        uid = str(c["card_uid"])
        key = (_norm_set(c["set_code"]), _num_pfx(c["card_number"]))
        m = tcg_map.get(key)

        cs_price = float(c["price_thb"])
        p0 = cs_price

        if m:
            matched_tcgth += 1
            t_price = float(m["tcgth_min_price"]) if pd.notna(m["tcgth_min_price"]) and float(m["tcgth_min_price"]) > 0 else None
            t_stock = int(m["tcgth_stock"] or 0)
            t_shops = int(m["tcgth_shops"] or 0)
            t_likes = int(m["tcgth_likes"] or 0)
            t_desired = int(m["tcgth_desired"] or 0)

            c["tcgth_min_price_thb"] = round(t_price, 2) if t_price is not None else None
            c["tcgth_stock"] = t_stock
            c["tcgth_shops"] = t_shops
            c["tcgth_likes"] = t_likes
            c["tcgth_desired"] = t_desired

            # Liquidity-weighted 2-market consensus for collectible cards (>= ฿150) where TCGTH has live stock
            # (avoids inflating <฿100 bulk cards that have a ~฿35-40 shop listing floor on TCG Thailand)
            if t_price is not None and cs_price >= 150.0 and t_stock >= 1:
                ratio_clamped = float(np.clip(t_price / max(1.0, cs_price), 0.45, 1.80))
                adj_t_price = cs_price * ratio_clamped
                w_tcg = 0.35 if (t_shops >= 2 or t_stock >= 2) else 0.20
                p0 = round(math.exp((1.0 - w_tcg) * math.log(cs_price) + w_tcg * math.log(adj_t_price)), 2)
                if abs(p0 - cs_price) / max(1.0, cs_price) > 0.005:
                    # Rescale historical series smoothly to new consensus anchor
                    hist = c.get("history") or []
                    if hist and hist[-1].get("price_thb", 0) > 0:
                        sc = p0 / float(hist[-1]["price_thb"])
                        for pt in hist:
                            pt["price_thb"] = round(max(1.0, float(pt["price_thb"]) * sc), 2)
                    c["price_thb"] = p0
                    consensus_updated += 1

            # Update liquidity label using REAL Thai shop stock & shop count when available
            if t_stock >= 5 or t_shops >= 2:
                c["liquidity_label"] = "ซื้อง่าย คล่องตัว"
            elif t_stock >= 1:
                c["liquidity_label"] = "ปานกลาง"
            elif p0 >= 3000:
                c["liquidity_label"] = "หายาก (ซื้อขายน้อย)"

            # Repair verified S9 SR & AS1a-168-th images with Thai scans from TCG Thailand
            t_img = str(m.get("tcgth_image") or "")
            if uid in REPAIR_IMAGE_UIDS and t_img.startswith("http"):
                c["image_url"] = t_img
                images_repaired += 1
        else:
            c["tcgth_min_price_thb"] = None
            c["tcgth_stock"] = 0
            c["tcgth_shops"] = 0
            c["tcgth_likes"] = 0
            c["tcgth_desired"] = 0

        # Refresh Fair Value & 4W forecast from upgraded model
        if uid in fv_by_uid:
            fv10, fv50, fv90 = fv_by_uid[uid]
            c["fair_value_p10_thb"] = fv10
            c["fair_value_p50_thb"] = fv50
            c["fair_value_p90_thb"] = fv90

            fv_gap = float(np.clip(math.log(max(1.0, fv50) / max(1.0, p0)), -0.35, 0.35))
            ret50 = float(np.clip(0.22 * fv_gap, -0.10, 0.10))
            hb = 0.11 if p0 >= 1000.0 else 0.085
            fc50 = round(max(1.0, p0 * math.exp(ret50)), 2)
            fc10 = round(max(1.0, p0 * math.exp(ret50 - hb)), 2)
            fc90 = round(max(fc50, p0 * math.exp(ret50 + hb)), 2)
            exp_pct = round((fc50 / max(1.0, p0) - 1.0) * 100.0, 1)

            c["forecast_4w_p10_thb"] = fc10
            c["forecast_4w_p50_thb"] = fc50
            c["forecast_4w_p90_thb"] = fc90
            c["expected_return_4w_pct"] = exp_pct
            c["signal"] = _signal_th(exp_pct)
            if c.get("jp_price_thb") and float(c["jp_price_thb"]) > 0:
                c["th_to_jp_ratio"] = round(p0 / float(c["jp_price_thb"]), 2)

    cat.sort(key=lambda x: x["price_thb"], reverse=True)
    with open(cat_path, "w", encoding="utf-8") as f:
        json.dump(cat, f, ensure_ascii=False, separators=(",", ":"))

    # Re-compress gzip for Vercel Serverless API
    gz_path = VERCEL_DATA_DIR / "thai_cards_catalog.json.gz"
    VERCEL_DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(cat_path, "rb") as f_in, gzip.open(gz_path, "wb", compresslevel=9) as f_out:
        shutil.copyfileobj(f_in, f_out)

    print(
        f"\nDONE in {time.perf_counter() - t0:.1f}s!\n"
        f"  Matched with TCG Thailand : {matched_tcgth:,} / {len(cat):,} ({matched_tcgth*100/len(cat):.1f}%)\n"
        f"  2-Market consensus prices : {consensus_updated:,} collectible cards updated\n"
        f"  S9/AS1a Thai images fixed : {images_repaired} / {len(REPAIR_IMAGE_UIDS)}\n"
        f"  Saved local JSON          : {cat_path.stat().st_size / 1e6:.2f} MB\n"
        f"  Saved Vercel gzip         : {gz_path.stat().st_size / 1e6:.2f} MB"
    )


if __name__ == "__main__":
    main()
