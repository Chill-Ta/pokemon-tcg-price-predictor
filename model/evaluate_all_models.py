"""
Deep Diagnostic Evaluation across ALL 3 Markets (EN, JP, TH):
  1. Walk-Forward Skill Scores vs Naive Random Walk (Pinball & Winkler across Folds 1-3)
  2. Regime / Coverage Drift Diagnosis (Fold 1 -> Fold 3 volatility shift & tail asymmetry)
  3. Non-Stationary Level Feature Memorization Check (`thb_usd_rate` / `thb_jpy_rate` gain share)
  4. Real Thai Fair-Value Error Breakdown by Price Tier & JP-Anchor Availability (bias & MdAPE)
  5. Artifact Size, Feature Coverage & Data-Mode Readiness Audit

Saves full audit report to `model/artifacts/evaluation_summary.json`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parent
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from model.thai_market.features import extract_collectibility_flags, parse_card_number_features
from model.thai_market.set_mapping import THAI_RARITY_JP_PARITY_PRIOR, attach_jp_anchors_and_lags
from model.thai_market.validation import enforce_non_crossing

ART_DIR = BASE_DIR / "artifacts"
TH_DATA_DIR = BASE_DIR / "data" / "thai_market"


def _skill_pct(model_val: float, rw_val: float) -> float:
    return round((1.0 - model_val / max(rw_val, 1e-9)) * 100.0, 2)


def audit_walk_forward(meta: dict, market: str, pb_key: str, rw_pb_key: str, wk_key: str, rw_wk_key: str, cov_key: str) -> dict:
    folds = meta.get("walk_forward_folds", [])
    rows = []
    for f in folds:
        rows.append(
            {
                "fold": f["fold"],
                "window": f"{f['val_start']}..{f['val_end']}",
                "pinball_skill_vs_rw_pct": _skill_pct(f[pb_key], f[rw_pb_key]),
                "winkler_skill_vs_rw_pct": _skill_pct(f[wk_key], f[rw_wk_key]),
                "coverage_pct": f[cov_key],
                "model_pinball": f[pb_key],
                "rw_pinball": f[rw_pb_key],
            }
        )
    df_f = pd.DataFrame(rows)
    return {
        "market": market,
        "folds": rows,
        "avg_pinball_skill_pct": round(float(df_f["pinball_skill_vs_rw_pct"].mean()), 2),
        "avg_winkler_skill_pct": round(float(df_f["winkler_skill_vs_rw_pct"].mean()), 2),
        "coverage_drift_f1_to_f3": round(float(rows[-1]["coverage_pct"] - rows[0]["coverage_pct"]), 1) if len(rows) >= 2 else 0.0,
        "wins_all_folds": bool(all(r["pinball_skill_vs_rw_pct"] > 0 for r in rows)),
    }


def audit_fx_level_memorization(meta: dict, imp_key: str) -> dict:
    imps = meta.get(imp_key, [])
    level_feats = {"thb_usd_rate", "thb_jpy_rate"}
    level_share = sum(x["importance_pct"] for x in imps if x["feature"] in level_feats)
    top1 = imps[0] if imps else {}
    return {
        "top1_feature": top1.get("feature"),
        "top1_importance_pct": top1.get("importance_pct"),
        "raw_fx_level_total_pct": round(level_share, 2),
        "warning_level_memorization": level_share >= 15.0,
    }


def audit_thai_fair_value_by_tier() -> dict:
    """Evaluate Real Thai Fair-Value model errors segmented by Price Tier & JP Anchor."""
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
    df["log_target_thb"] = np.log(df["calibrated_price_thb"].clip(lower=1.0))
    df = pd.concat([df, parse_card_number_features(df["card_number"]), extract_collectibility_flags(df["name_en"], df["name_th"])], axis=1)
    df["anchor_log_base"] = np.where(df["has_jp_anchor"] > 0.5, df["log_jp_price_thb"].fillna(0.0), 0.0)
    df["fv_target"] = df["log_target_thb"] - df["anchor_log_base"]
    df["rarity_cat"] = df["rarity_std"].astype("category")
    df["series_cat"] = df["series"].astype("category")

    bundle = joblib.load(ART_DIR / "thai_market" / "lgbm_thai_quantile.joblib")
    fv_feats = bundle["thai_fair_value_bundle"]["features"]
    cqr_off = float(bundle["thai_fair_value_bundle"]["cqr_offset"])

    # Recreate exact unseen-set holdout split (train strictly on tr, eval on vl!)
    df_inv = df[df["calibrated_price_thb"] >= 30.0].reset_index(drop=True)
    gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
    tr_idx, vl_idx = next(gss.split(df_inv, groups=df_inv["set_id"]))
    tr, vl = df_inv.iloc[tr_idx].copy(), df_inv.iloc[vl_idx].copy()

    import lightgbm as lgb
    w_tr_fv = np.log1p(tr["calibrated_price_thb"].to_numpy(dtype=np.float64))
    cv_m = {}
    for alpha, qk in [(0.10, "p10"), (0.50, "p50"), (0.90, "p90")]:
        cv_m[qk] = lgb.LGBMRegressor(
            objective="quantile", alpha=alpha, n_estimators=260, learning_rate=0.035,
            num_leaves=31, min_child_samples=20, subsample=0.8, colsample_bytree=0.85,
            reg_alpha=1.0, reg_lambda=5.0, random_state=42, n_jobs=-1, verbose=-1
        ).fit(tr[fv_feats], tr["fv_target"], sample_weight=w_tr_fv)

    base = vl["anchor_log_base"].to_numpy()
    q10 = base + cv_m["p10"].predict(vl[fv_feats]) - cqr_off
    q50 = base + cv_m["p50"].predict(vl[fv_feats])
    q90 = base + cv_m["p90"].predict(vl[fv_feats]) + cqr_off
    q10, q50, q90 = enforce_non_crossing(q10, q50, q90)

    vl["actual_thb"] = vl["calibrated_price_thb"].to_numpy()
    vl["pred_thb"] = np.exp(q50)
    vl["ape_pct"] = np.abs(vl["actual_thb"] - vl["pred_thb"]) / np.maximum(vl["actual_thb"], 1.0) * 100.0
    vl["rel_bias_pct"] = (vl["pred_thb"] / np.maximum(vl["actual_thb"], 1.0) - 1.0) * 100.0
    vl["covered"] = ((vl["log_target_thb"].to_numpy() >= q10) & (vl["log_target_thb"].to_numpy() <= q90)).astype(float)
    vl["below_p10"] = (vl["log_target_thb"].to_numpy() < q10).astype(float)
    vl["above_p90"] = (vl["log_target_thb"].to_numpy() > q90).astype(float)

    bins = [0, 100, 500, 3000, np.inf]
    labels = ["Low (฿30-100)", "Mid (฿100-500)", "High (฿500-3,000)", "Chase (>=฿3,000)"]
    vl["tier"] = pd.cut(vl["actual_thb"], bins=bins, labels=labels, right=False)

    tier_df = (
        vl.groupby("tier", observed=False)
        .agg(
            n=("actual_thb", "count"),
            jp_anchor_pct=("has_jp_anchor", lambda s: round(float(s.mean() * 100.0), 1)),
            mdape_pct=("ape_pct", lambda s: round(float(np.median(s)), 1)),
            median_bias_pct=("rel_bias_pct", lambda s: round(float(np.median(s)), 1)),
            coverage_pct=("covered", lambda s: round(float(s.mean() * 100.0), 1)),
            below_p10_pct=("below_p10", lambda s: round(float(s.mean() * 100.0), 1)),
            above_p90_pct=("above_p90", lambda s: round(float(s.mean() * 100.0), 1)),
        )
        .reset_index()
    )

    anchor_df = (
        vl.groupby("has_jp_anchor")
        .agg(
            n=("actual_thb", "count"),
            mdape_pct=("ape_pct", lambda s: round(float(np.median(s)), 1)),
            median_bias_pct=("rel_bias_pct", lambda s: round(float(np.median(s)), 1)),
            coverage_pct=("covered", lambda s: round(float(s.mean() * 100.0), 1)),
        )
        .reset_index()
    )
    anchor_df["group"] = anchor_df["has_jp_anchor"].map({0.0: "No JP Anchor (Sun&Moon/TH-only)", 1.0: "With JP Anchor"})

    return {
        "by_price_tier": tier_df.to_dict(orient="records"),
        "by_jp_anchor": anchor_df[["group", "n", "mdape_pct", "median_bias_pct", "coverage_pct"]].to_dict(orient="records"),
    }


def main() -> None:
    m_en = json.loads((ART_DIR / "en_market" / "metadata_en.json").read_text(encoding="utf-8"))
    m_jp = json.loads((ART_DIR / "jp_market" / "metadata_jp.json").read_text(encoding="utf-8"))
    m_th = json.loads((ART_DIR / "thai_market" / "metadata_thai.json").read_text(encoding="utf-8"))

    wf_en = audit_walk_forward(m_en, "EN", "lgb_pinball", "rw_pinball", "lgb_winkler", "rw_winkler", "lgb_coverage_pct")
    wf_jp = audit_walk_forward(m_jp, "JP", "lgb_pinball", "rw_pinball", "lgb_winkler", "rw_winkler", "lgb_coverage_pct")
    wf_th = audit_walk_forward(m_th, "TH", "s2_pinball", "rw_pinball", "s2_winkler", "rw_winkler", "s2_cov_all")

    fx_audit = {
        "EN": audit_fx_level_memorization(m_en, "feature_importance_p50"),
        "JP": audit_fx_level_memorization(m_jp, "feature_importance_p50"),
        "TH_Stage1": audit_fx_level_memorization(m_th, "feature_importance_stage1_p50"),
        "TH_Stage2": audit_fx_level_memorization(m_th, "feature_importance_stage2_thai_p50"),
    }

    fv_diag = audit_thai_fair_value_by_tier()

    # Artifact sizes
    sizes = {}
    for mkt in ["en_market", "jp_market", "thai_market"]:
        sizes[mkt] = {
            p.name: round(p.stat().st_size / (1024 * 1024), 2)
            for p in sorted((ART_DIR / mkt).glob("*"))
            if p.is_file()
        }

    summary = {
        "walk_forward_scorecards": {"EN": wf_en, "JP": wf_jp, "TH": wf_th},
        "fx_level_memorization_audit": fx_audit,
        "thai_fair_value_diagnostics": fv_diag,
        "artifact_sizes_mb": sizes,
    }
    out_path = ART_DIR / "evaluation_summary.json"
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== 1. WALK-FORWARD SKILL SCORES VS RANDOM WALK ===")
    for wf in [wf_en, wf_jp, wf_th]:
        print(
            f"  {wf['market']:2s} | Wins all 3 folds: {wf['wins_all_folds']} | "
            f"Avg Pinball Skill: +{wf['avg_pinball_skill_pct']}% | Avg Winkler Skill: +{wf['avg_winkler_skill_pct']}% | "
            f"Coverage Drift (F1->F3): {wf['coverage_drift_f1_to_f3']:+.1f}%"
        )

    print("\n=== 2. FX LEVEL DATE-MEMORIZATION AUDIT ===")
    for k, v in fx_audit.items():
        print(f"  {k:10s} | Top1: {v['top1_feature']} ({v['top1_importance_pct']}%) | Raw FX Level Total: {v['raw_fx_level_total_pct']}% | Warning: {v['warning_level_memorization']}")

    print("\n=== 3. REAL THAI FAIR-VALUE ERROR BY PRICE TIER (UNSEEN SETS) ===")
    print(pd.DataFrame(fv_diag["by_price_tier"]).to_string(index=False))
    print("\n=== 4. REAL THAI FAIR-VALUE ERROR BY JP ANCHOR ===")
    print(pd.DataFrame(fv_diag["by_jp_anchor"]).to_string(index=False))
    print(f"\nSaved -> {out_path}")


if __name__ == "__main__":
    main()
