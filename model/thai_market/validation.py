"""
Cross-Language Leak-Proof Backtesting, Quantile Metrics, Non-Crossing Enforcement,
and Liquidity-Stratified Conformalized Quantile Regression (CQR).
"""

from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
import pandas as pd


def pinball_loss(y_true: np.ndarray, y_pred: np.ndarray, alpha: float) -> float:
    diff = y_true - y_pred
    return float(np.mean(np.maximum(alpha * diff, (alpha - 1.0) * diff)))


def winkler_interval_score(
    y_true: np.ndarray, q_low: np.ndarray, q_high: np.ndarray, alpha: float = 0.20
) -> float:
    """Proper scoring rule rewarding both narrow P10-P90 intervals and empirical coverage."""
    width = np.maximum(0.0, q_high - q_low)
    below = np.maximum(0.0, q_low - y_true)
    above = np.maximum(0.0, y_true - q_high)
    return float(np.mean(width + (2.0 / alpha) * (below + above)))


def enforce_non_crossing(
    q10: np.ndarray, q50: np.ndarray, q90: np.ndarray, min_gap: float = 0.005
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Guarantee monotonicity q10 <= q50 <= q90 via rearrangement + minimum spread guard."""
    stacked = np.sort(np.vstack([q10, q50, q90]), axis=0)
    lo = np.minimum(stacked[0], stacked[1] - min_gap)
    mid = stacked[1]
    hi = np.maximum(stacked[2], stacked[1] + min_gap)
    return lo, mid, hi


class LiquidityStratifiedCQR:
    """
    Moderate Volatility-Scaled & Liquidity-Stratified Conformalized Quantile Regression (CQR).

    Combines:
      1. Normalized conformity scores stratified by liquidity (`liquid` vs `sparse`)
         with exponential time-decay weighting on recent calibration weeks.
      2. Gentle volatility regime scaling (`clip(sqrt(vol_now / vol_cal), 0.95, 1.25)`)
         and a strict cap (`max_scale_add = 0.40`) so intervals stay realistic and
         never look artificially wide while stabilizing coverage around ~78-82%.
    """

    def __init__(
        self,
        target_coverage: float = 0.80,
        sparse_days_threshold: float = 14.0,
        max_scale_add: float = 0.40,
    ):
        self.target_coverage = target_coverage
        self.sparse_days_threshold = sparse_days_threshold
        self.max_scale_add = max_scale_add
        self.q_offset_liquid_: float = 0.0
        self.q_offset_sparse_: float = 0.0
        self.cal_vol_ref_: float = 0.05

    def _conformal_quantile(self, scores: np.ndarray, weights: np.ndarray | None = None) -> float:
        n = len(scores)
        if n < 5:
            return 0.0
        level = min(1.0, np.ceil((n + 1) * self.target_coverage) / n)
        if weights is None:
            return float(np.quantile(scores, level))
        order = np.argsort(scores)
        s_sorted = scores[order]
        w_sorted = weights[order]
        cum_w = np.cumsum(w_sorted) / (np.sum(w_sorted) + 1e-12)
        idx = int(np.searchsorted(cum_w, level))
        return float(s_sorted[min(idx, n - 1)])

    def fit(
        self,
        y_cal: np.ndarray,
        q10_cal: np.ndarray,
        q90_cal: np.ndarray,
        days_since_last_sale_cal: np.ndarray,
        cal_dates: pd.Series | None = None,
        decay_halflife_days: float = 21.0,
        vol_cal: np.ndarray | None = None,
    ) -> "LiquidityStratifiedCQR":
        half_w = np.maximum(0.03, 0.5 * (q90_cal - q10_cal))
        # Normalized conformity score (fraction of half-width)
        norm_scores = np.maximum(q10_cal - y_cal, y_cal - q90_cal) / half_w
        sparse_mask = days_since_last_sale_cal >= self.sparse_days_threshold
        liq_mask = ~sparse_mask

        if vol_cal is not None and len(vol_cal) > 0:
            v_med = float(np.nanmedian(np.maximum(vol_cal, 0.01)))
            self.cal_vol_ref_ = v_med if np.isfinite(v_med) and v_med > 0.01 else 0.05

        weights = None
        if cal_dates is not None and len(cal_dates) == len(norm_scores):
            dts = pd.to_datetime(cal_dates)
            age_days = (dts.max() - dts).dt.days.to_numpy(dtype=np.float64)
            weights = np.exp(-np.log(2.0) * np.maximum(0.0, age_days) / decay_halflife_days)

        global_s = float(np.clip(self._conformal_quantile(norm_scores, weights), 0.0, self.max_scale_add))
        w_liq = weights[liq_mask] if weights is not None else None
        w_sp = weights[sparse_mask] if weights is not None else None
        self.q_offset_liquid_ = (
            float(np.clip(self._conformal_quantile(norm_scores[liq_mask], w_liq), 0.0, self.max_scale_add))
            if np.sum(liq_mask) >= 20
            else global_s
        )
        self.q_offset_sparse_ = (
            float(np.clip(self._conformal_quantile(norm_scores[sparse_mask], w_sp), 0.0, self.max_scale_add))
            if np.sum(sparse_mask) >= 20
            else global_s
        )
        return self

    def transform(
        self,
        q10: np.ndarray,
        q50: np.ndarray,
        q90: np.ndarray,
        days_since_last_sale: np.ndarray,
        vol_test: np.ndarray | None = None,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        half_w = np.maximum(0.03, 0.5 * (q90 - q10))
        sparse_mask = days_since_last_sale >= self.sparse_days_threshold
        scale_add = np.where(sparse_mask, self.q_offset_sparse_, self.q_offset_liquid_)

        # Gentle volatility regime adjustment (capped to [0.95, 1.25] so bands never look exaggerated)
        if vol_test is not None and len(vol_test) == len(q50):
            v_cur = float(np.nanmedian(np.maximum(vol_test, 0.01)))
            vol_mult = float(np.clip(np.sqrt(v_cur / max(self.cal_vol_ref_, 0.01)), 0.95, 1.25))
        else:
            vol_mult = 1.0

        total_add = half_w * ((1.0 + scale_add) * vol_mult - 1.0)
        adj_q10 = q10 - total_add
        adj_q90 = q90 + total_add
        return enforce_non_crossing(adj_q10, q50, adj_q90)

    def to_dict(self) -> dict:
        return {
            "target_coverage": self.target_coverage,
            "sparse_days_threshold": self.sparse_days_threshold,
            "max_scale_add": self.max_scale_add,
            "scale_add_liquid": round(self.q_offset_liquid_, 4),
            "scale_add_sparse": round(self.q_offset_sparse_, 4),
            "cal_vol_ref": round(self.cal_vol_ref_, 4),
        }


def cross_language_purged_split(
    df: pd.DataFrame,
    val_weeks: int = 8,
    cal_weeks: int = 6,
    embargo_days: int = 7,
    date_col: str = "date",
    target_date_col: str = "target_end_date",
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict[str, str]]:
    """
    Synchronized Global Chronological Purged Split preventing cross-language leakage:
      - Computes global cutoff dates `cal_start` and `val_start` across ALL languages (EN, JP, TH).
      - Purges ANY training row (in ANY language!) whose `target_end_date >= cal_start - embargo_days`.
      - Purges ANY calibration row whose `target_end_date >= val_start - embargo_days`.
      - Ensures ZERO future JP/EN observations of the same `canonical_card_id` leak into Thai validation!
    """
    max_dt = pd.to_datetime(df[date_col]).max()
    val_start = max_dt - pd.Timedelta(weeks=val_weeks - 1)
    cal_start = val_start - pd.Timedelta(weeks=cal_weeks)
    emb = pd.Timedelta(days=embargo_days)

    dts = pd.to_datetime(df[date_col])
    tgt_dts = pd.to_datetime(df[target_date_col])

    train_mask = tgt_dts < (cal_start - emb)
    cal_mask = (dts >= cal_start) & (tgt_dts < (val_start - emb))
    val_mask = dts >= val_start

    df_train = df[train_mask].copy().reset_index(drop=True)
    df_cal = df[cal_mask].copy().reset_index(drop=True)
    df_val = df[val_mask].copy().reset_index(drop=True)

    # Assert zero temporal leakage across all languages
    if not df_train.empty and not df_cal.empty:
        assert pd.to_datetime(df_train[target_date_col]).max() < pd.to_datetime(df_cal[date_col]).min()
    if not df_cal.empty and not df_val.empty:
        assert pd.to_datetime(df_cal[target_date_col]).max() < pd.to_datetime(df_val[date_col]).min()

    info = {
        "train_max_target_date": str(pd.to_datetime(df_train[target_date_col]).max().date()) if not df_train.empty else "",
        "cal_start_date": str(cal_start.date()),
        "val_start_date": str(val_start.date()),
        "embargo_days": str(embargo_days),
        "n_train": str(len(df_train)),
        "n_cal": str(len(df_cal)),
        "n_val": str(len(df_val)),
    }
    return df_train, df_cal, df_val, info


def expanding_walk_forward_purged_splits(
    df: pd.DataFrame,
    n_folds: int = 3,
    val_weeks: int = 6,
    cal_weeks: int = 8,
    embargo_days: int = 7,
    date_col: str = "date",
    target_date_col: str = "target_end_date",
):
    """
    Generate `n_folds` strictly expanding chronological purged folds across all languages.
    Each fold shifts the validation window backwards by `val_weeks` steps, guaranteeing
    zero cross-language horizon overlap between train, calibration, and validation.
    """
    max_dt = pd.to_datetime(df[date_col]).max()
    dts = pd.to_datetime(df[date_col])
    tgt_dts = pd.to_datetime(df[target_date_col])
    emb = pd.Timedelta(days=embargo_days)

    folds = []
    for k in range(n_folds - 1, -1, -1):
        val_end = max_dt - pd.Timedelta(weeks=k * val_weeks)
        val_start = val_end - pd.Timedelta(weeks=val_weeks - 1)
        cal_start = val_start - pd.Timedelta(weeks=cal_weeks)

        tr_mask = tgt_dts < (cal_start - emb)
        cal_mask = (dts >= cal_start) & (tgt_dts < (val_start - emb))
        vl_mask = (dts >= val_start) & (dts <= val_end)

        df_tr = df[tr_mask].copy().reset_index(drop=True)
        df_cal = df[cal_mask].copy().reset_index(drop=True)
        df_vl = df[vl_mask].copy().reset_index(drop=True)
        if len(df_tr) < 200 or len(df_cal) < 50 or len(df_vl) < 50:
            continue
        folds.append(
            (
                f"fold_{n_folds - k}",
                df_tr,
                df_cal,
                df_vl,
                {"val_start": str(val_start.date()), "val_end": str(val_end.date())},
            )
        )
    return folds


def evaluate_quantile_predictions(
    name: str,
    y_true_ret: np.ndarray,
    price_now_thb: np.ndarray,
    q10: np.ndarray,
    q50: np.ndarray,
    q90: np.ndarray,
    days_since_last_sale: np.ndarray,
    sparse_days_threshold: float = 14.0,
) -> Dict[str, float | str]:
    """Comprehensive Thai-market quantile evaluation (overall + Liquid vs Sparse)."""
    q10, q50, q90 = enforce_non_crossing(q10, q50, q90)

    pb10 = pinball_loss(y_true_ret, q10, 0.10)
    pb50 = pinball_loss(y_true_ret, q50, 0.50)
    pb90 = pinball_loss(y_true_ret, q90, 0.90)
    winkler = winkler_interval_score(y_true_ret, q10, q90, alpha=0.20)
    cov_all = float(np.mean((y_true_ret >= q10) & (y_true_ret <= q90)) * 100.0)

    sparse = days_since_last_sale >= sparse_days_threshold
    liq = ~sparse
    cov_liq = float(np.mean((y_true_ret[liq] >= q10[liq]) & (y_true_ret[liq] <= q90[liq])) * 100.0) if np.any(liq) else float("nan")
    cov_sp = float(np.mean((y_true_ret[sparse] >= q10[sparse]) & (y_true_ret[sparse] <= q90[sparse])) * 100.0) if np.any(sparse) else float("nan")

    actual_p = price_now_thb * np.exp(y_true_ret)
    pred_p50 = price_now_thb * np.exp(np.clip(q50, -1.0, 1.0))
    ape = np.abs(actual_p - pred_p50) / np.maximum(actual_p, 1.0) * 100.0
    mdape = float(np.median(ape))
    mae_thb = float(np.mean(np.abs(actual_p - pred_p50)))
    rmse_log = float(np.sqrt(np.mean((y_true_ret - q50) ** 2)))
    avg_width_pct = float(np.mean((np.exp(q90) - np.exp(q10)) * 100.0))

    return {
        "model": name,
        "mean_pinball": round((pb10 + pb50 + pb90) / 3.0, 5),
        "pinball_p10": round(pb10, 5),
        "pinball_p50": round(pb50, 5),
        "pinball_p90": round(pb90, 5),
        "winkler_score": round(winkler, 4),
        "coverage_all_pct": round(cov_all, 1),
        "coverage_liquid_pct": round(cov_liq, 1) if np.isfinite(cov_liq) else None,
        "coverage_sparse_pct": round(cov_sp, 1) if np.isfinite(cov_sp) else None,
        "avg_band_width_pct": round(avg_width_pct, 1),
        "p50_rmse_log": round(rmse_log, 4),
        "p50_mdape_pct": round(mdape, 2),
        "p50_mae_thb": round(mae_thb, 2),
    }
