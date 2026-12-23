"""
Thai Pokémon TCG Feature Engineering Module:
  1. Cross-Market Lead-Lag & Anchor Features (JP/EN price ratios, 7/14/30d momentum,
     THB/JPY & THB/USD FX levels/momentum, release-lag lifecycle).
  2. Sparse Data & Low Liquidity Features (Exponential Time-Decayed Channel-Weighted
     Median & MAD, Bid-Ask Spread Proxies, Days Since Last Sale, Censoring Flags,
     Active Listings, Sell-Through Rate, Seller Type Share, Comp Confidence).
  3. Hierarchical Empirical Bayes Target Encoding (shrinking sparse TH stats toward
     global/JP priors — fit strictly inside training folds).
  4. Optional Local Thai Comps Importer (Facebook Groups / Shopee / Lazada / Local Shops).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

# Channel reliability weights for liquidity-weighted comp estimation
CHANNEL_WEIGHTS: Dict[str, float] = {
    "fb_group_sold": 1.00,
    "verified_sold": 1.00,
    "tcgplayer_sold": 1.00,
    "ebay_sold": 0.75,
    "cardstreet_mkt": 0.65,
    "local_shop_ask": 0.45,
    "shopee_ask": 0.35,
    "lazada_ask": 0.35,
    "fb_group_ask": 0.40,
}

LANGUAGE_TO_ID: Dict[str, int] = {"EN": 0, "JP": 1, "TH": 2}

# Full feature list shared by LightGBM & PyTorch models
THAI_MODEL_FEATURES: List[str] = [
    # Core price & time-decayed liquidity-weighted comps (replacing naive rolling MAs)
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
    # Cross-market lead-lag & FX anchors (strictly causal)
    "log_jp_to_th_ratio",
    "log_en_to_th_ratio",
    "jp_to_th_ratio_zscore_30d",
    "jp_mom_7d",
    "jp_mom_14d",
    "jp_mom_30d",
    "en_mom_14d",
    "en_mom_30d",
    "jp_vol_surge_14d",
    # Stationary FX momentum & 90d z-scores (NO raw FX levels to prevent date memorization!)
    "fx_thb_jpy_ret_14d",
    "fx_thb_usd_ret_14d",
    "fx_thb_jpy_ret_30d",
    "fx_thb_jpy_zscore_90d",
    "fx_thb_usd_zscore_90d",
    # Global Macro Regime (TickerMint Pokemon 100 Index)
    "macro_idx_ret_14d",
    "macro_idx_ret_30d",
    "macro_idx_dd_from_peak",
    # Release lag & lifecycle
    "release_lag_days_jp_to_th",
    "days_since_release_log",
    "is_post_release_decay_window",
    # Sparse data, bid-ask spread & censoring / liquidity
    "bid_ask_spread_proxy",
    "local_vs_ebay_basis",
    "log1p_days_since_last_sale",
    "is_right_censored",
    "log1p_active_listings",
    "log1p_sold_30d",
    "sell_through_rate_30d",
    "seller_type_shop_share",
    "comp_confidence_weight",
    # Fundamentals & hierarchical pooling
    "language_id",
    "is_thai_market",
    "card_age_years",
    "is_vintage",
    "is_holofoil",
    "popularity_rank_num",
    "rarity_te",
    "series_te",
    "lang_rarity_te",
]


def weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    """Compute weighted median robustly (immune to single-comp outliers)."""
    mask = np.isfinite(values) & np.isfinite(weights) & (weights > 0)
    if not np.any(mask):
        return float("nan")
    v = values[mask]
    w = weights[mask]
    if len(v) == 1:
        return float(v[0])
    order = np.argsort(v)
    v = v[order]
    w = w[order]
    cum_w = np.cumsum(w)
    cutoff = 0.5 * cum_w[-1]
    idx = int(np.searchsorted(cum_w, cutoff))
    return float(v[min(idx, len(v) - 1)])


def weighted_mad(log_values: np.ndarray, weights: np.ndarray, center: Optional[float] = None) -> float:
    """Compute weighted Median Absolute Deviation in log-price space."""
    mask = np.isfinite(log_values) & np.isfinite(weights) & (weights > 0)
    if np.sum(mask) < 2:
        return 0.0
    v = log_values[mask]
    w = weights[mask]
    med = weighted_median(v, w) if center is None else center
    return float(weighted_median(np.abs(v - med), w))


def compute_time_decayed_series_features(
    dates: pd.Series,
    prices_thb: pd.Series,
    quantities: pd.Series,
    channel_weight_series: Optional[pd.Series] = None,
) -> pd.DataFrame:
    """
    Compute strictly past-only time-decayed liquidity-weighted comp features
    and censoring indicators for a single card time-series sorted by date.
    """
    n = len(prices_thb)
    p = prices_thb.to_numpy(dtype=np.float64)
    q = np.maximum(0.0, quantities.to_numpy(dtype=np.float64))
    t_days = (dates - dates.iloc[0]).dt.days.to_numpy(dtype=np.float64)
    ch_w = (
        channel_weight_series.to_numpy(dtype=np.float64)
        if channel_weight_series is not None
        else np.ones(n, dtype=np.float64)
    )
    log_p = np.log(np.maximum(p, 1.0))

    td_med_14 = np.empty(n, dtype=np.float64)
    td_med_45 = np.empty(n, dtype=np.float64)
    td_mad_30 = np.empty(n, dtype=np.float64)
    dist_90d_hi = np.empty(n, dtype=np.float64)
    days_since_sale = np.empty(n, dtype=np.float64)
    sold_30d = np.empty(n, dtype=np.float64)

    ln2 = np.log(2.0)
    last_sale_day = t_days[0] - 14.0

    for i in range(n):
        ti = t_days[i]
        if q[i] > 0:
            last_sale_day = ti
        days_since_sale[i] = max(0.0, ti - last_sale_day)

        # Lookback window up to 90 days (strictly <= ti)
        j0 = i
        while j0 > 0 and (ti - t_days[j0 - 1]) <= 90.0:
            j0 -= 1
        dt = ti - t_days[j0 : i + 1]
        p_win = p[j0 : i + 1]
        lp_win = log_p[j0 : i + 1]
        q_win = q[j0 : i + 1]
        c_win = ch_w[j0 : i + 1]

        # Weight by exponential time decay * channel reliability * (1 + log1p(qty))
        liq_boost = 1.0 + np.log1p(q_win)
        w14 = np.exp(-ln2 * dt / 14.0) * c_win * liq_boost
        w45 = np.exp(-ln2 * dt / 45.0) * c_win * liq_boost
        w30 = np.exp(-ln2 * dt / 30.0) * c_win * liq_boost

        m14 = weighted_median(p_win, w14)
        m45 = weighted_median(p_win, w45)
        td_med_14[i] = m14 if np.isfinite(m14) else p[i]
        td_med_45[i] = m45 if np.isfinite(m45) else p[i]
        td_mad_30[i] = weighted_mad(lp_win, w30)
        hi90 = float(np.max(p_win))
        dist_90d_hi[i] = np.clip(p[i] / max(hi90, 1.0) - 1.0, -0.9, 0.0)

        m30_mask = dt <= 30.0
        sold_30d[i] = float(np.sum(q_win[m30_mask]))

    s_lp = pd.Series(log_p)
    s_ret1 = s_lp.diff(1)
    gain = s_ret1.clip(lower=0.0).rolling(4, min_periods=1).mean()
    loss = (-s_ret1.clip(upper=0.0)).rolling(4, min_periods=1).mean()
    rsi = (100.0 - 100.0 / (1.0 + gain / (loss + 1e-6))).fillna(50.0).to_numpy()

    is_censored = ((q <= 0) & (days_since_sale >= 14.0)).astype(np.float32)
    comp_conf = np.exp(-days_since_sale / 30.0) * (sold_30d / (sold_30d + 3.0))

    return pd.DataFrame(
        {
            "log_price_thb_t": log_p,
            "return_1w": s_ret1.fillna(0.0).clip(-1.0, 1.0).to_numpy(),
            "return_2w": s_lp.diff(2).fillna(0.0).clip(-1.2, 1.2).to_numpy(),
            "return_4w": s_lp.diff(4).fillna(0.0).clip(-1.5, 1.5).to_numpy(),
            "return_8w": s_lp.diff(8).fillna(0.0).clip(-2.0, 2.0).to_numpy(),
            "price_to_td_med_14d": np.clip(p / np.maximum(td_med_14, 1.0), 0.3, 3.0),
            "price_to_td_med_45d": np.clip(p / np.maximum(td_med_45, 1.0), 0.3, 3.0),
            "td_mad_30d": np.clip(td_mad_30, 0.0, 1.0),
            "dist_from_90d_high": dist_90d_hi,
            "rsi_4w": rsi,
            "days_since_last_sale": days_since_sale,
            "log1p_days_since_last_sale": np.log1p(days_since_sale),
            "is_right_censored": is_censored,
            "sold_30d": sold_30d,
            "log1p_sold_30d": np.log1p(sold_30d),
            "comp_confidence_weight": np.clip(comp_conf, 0.05, 1.0),
        }
    )


def merge_causal_fx(df: pd.DataFrame, df_fx: pd.DataFrame, date_col: str = "date") -> pd.DataFrame:
    """Strictly backward as-of merge of stationary FX momentum & 90d rolling z-scores."""
    fx = df_fx.copy()
    fx["fx_date"] = pd.to_datetime(fx["date"])
    fx = fx.sort_values("fx_date").reset_index(drop=True)
    fx["fx_thb_jpy_ret_14d"] = np.log(fx["jpy_to_thb"] / fx["jpy_to_thb"].shift(14)).fillna(0.0).clip(-0.2, 0.2)
    fx["fx_thb_usd_ret_14d"] = np.log(fx["usd_to_thb"] / fx["usd_to_thb"].shift(14)).fillna(0.0).clip(-0.2, 0.2)
    fx["fx_thb_jpy_ret_30d"] = np.log(fx["jpy_to_thb"] / fx["jpy_to_thb"].shift(30)).fillna(0.0).clip(-0.3, 0.3)

    # Stationary 90-day rolling z-score (captures FX regime without leaking calendar date!)
    jpy_mu90 = fx["jpy_to_thb"].rolling(90, min_periods=14).mean()
    jpy_sd90 = fx["jpy_to_thb"].rolling(90, min_periods=14).std().clip(lower=1e-4)
    usd_mu90 = fx["usd_to_thb"].rolling(90, min_periods=14).mean()
    usd_sd90 = fx["usd_to_thb"].rolling(90, min_periods=14).std().clip(lower=1e-3)
    fx["fx_thb_jpy_zscore_90d"] = ((fx["jpy_to_thb"] - jpy_mu90) / jpy_sd90).fillna(0.0).clip(-3.5, 3.5)
    fx["fx_thb_usd_zscore_90d"] = ((fx["usd_to_thb"] - usd_mu90) / usd_sd90).fillna(0.0).clip(-3.5, 3.5)
    fx = fx.rename(columns={"jpy_to_thb": "thb_jpy_rate", "usd_to_thb": "thb_usd_rate"})

    left = df.copy()
    left["_orig_order"] = np.arange(len(left))
    left["_dt"] = pd.to_datetime(left[date_col])
    left = left.sort_values("_dt")

    fx_cols = [
        "fx_date",
        "thb_jpy_rate",
        "thb_usd_rate",
        "fx_thb_jpy_ret_14d",
        "fx_thb_usd_ret_14d",
        "fx_thb_jpy_ret_30d",
        "fx_thb_jpy_zscore_90d",
        "fx_thb_usd_zscore_90d",
    ]
    merged = pd.merge_asof(left, fx[fx_cols], left_on="_dt", right_on="fx_date", direction="backward")
    for c in fx_cols[1:]:
        merged[c] = merged[c].bfill().fillna(0.0)
    merged = merged.sort_values("_orig_order").drop(columns=["_orig_order", "_dt", "fx_date"]).reset_index(drop=True)
    return merged


def merge_causal_macro_index(df: pd.DataFrame, df_tm: pd.DataFrame, date_col: str = "date") -> pd.DataFrame:
    """Strictly backward as-of merge of TickerMint Pokémon 100 Macro Index regime features."""
    tm = df_tm.copy()
    tm["tm_date"] = pd.to_datetime(tm["date"])
    tm = tm.sort_values("tm_date").reset_index(drop=True)
    full_idx = pd.date_range(tm["tm_date"].min(), tm["tm_date"].max(), freq="D")
    tm = tm.set_index("tm_date")[["level"]].reindex(full_idx).ffill().reset_index().rename(columns={"index": "tm_date"})
    tm["macro_idx_ret_14d"] = np.log(tm["level"] / tm["level"].shift(14)).fillna(0.0).clip(-0.3, 0.3)
    tm["macro_idx_ret_30d"] = np.log(tm["level"] / tm["level"].shift(30)).fillna(0.0).clip(-0.4, 0.4)
    tm["macro_idx_dd_from_peak"] = (tm["level"] / tm["level"].cummax() - 1.0).fillna(0.0).clip(-0.5, 0.0)

    left = df.copy()
    left["_orig_order"] = np.arange(len(left))
    left["_dt"] = pd.to_datetime(left[date_col])
    left = left.sort_values("_dt")

    merged = pd.merge_asof(
        left,
        tm[["tm_date", "macro_idx_ret_14d", "macro_idx_ret_30d", "macro_idx_dd_from_peak"]],
        left_on="_dt",
        right_on="tm_date",
        direction="backward",
    )
    for c in ["macro_idx_ret_14d", "macro_idx_ret_30d", "macro_idx_dd_from_peak"]:
        merged[c] = merged[c].fillna(0.0)
    return merged.sort_values("_orig_order").drop(columns=["_orig_order", "_dt", "tm_date"]).reset_index(drop=True)


ICONIC_POKEMON_PATTERN = re.compile(
    r"charizard|pikachu|umbreon|gengar|mewtwo|\bmew\b|eevee|rayquaza|lugia|gardevoir|"
    r"sylveon|espeon|leafeon|glaceon|vaporeon|flareon|jolteon|latias|latios|giratina|"
    r"lucario|dragonite|blastoise|venusaur|gyarados|arceus|greninja|zekrom|reshiram|"
    r"ลิซาร์ดอน|พิคาชู|แบล็กกี|เก็งกา|มิวทู|มิว|อีวุย|เร็คควอซา|ลูเกีย|เซอไนท์|นิมเฟีย|เอฟี|ลาทิอาส|ลูคาริโอ|คาเม็กซ์",
    re.I,
)
TRAINER_WAIFU_PATTERN = re.compile(
    r"\blillie\b|\biono\b|\berika\b|\bmisty\b|\bcynthia\b|\bsabrina\b|\bmarnie\b|"
    r"\bmiriam\b|\bacerola\b|\bcarmine\b|\brosa\b|\bserena\b|\blisia\b|\bred\b|"
    r"ลิเลีย|นันจาโม|เอริกะ|คาสึมิ|ชิโรนะ|แมรี|เซเรนา",
    re.I,
)


def parse_card_number_features(card_num_series: pd.Series) -> pd.DataFrame:
    """Extract numeric card index, set official total, ratio (num/denom), and secret-rare flag."""
    nums, denoms, ratios, is_sr = [], [], [], []
    for raw in card_num_series.astype(str):
        m = re.match(r"^\s*0*(\d+)\s*/\s*0*(\d+)", raw)
        if m:
            n, d = float(m.group(1)), max(1.0, float(m.group(2)))
            nums.append(n)
            denoms.append(d)
            ratios.append(min(3.0, n / d))
            is_sr.append(1.0 if n > d else 0.0)
        else:
            nums.append(np.nan)
            denoms.append(np.nan)
            ratios.append(np.nan)
            is_sr.append(0.0)
    return pd.DataFrame(
        {
            "card_num_int": nums,
            "set_denom_int": denoms,
            "card_num_ratio": ratios,
            "is_secret_rare_number": is_sr,
        },
        index=card_num_series.index,
    )


def extract_collectibility_flags(name_en: pd.Series, name_th: Optional[pd.Series] = None) -> pd.DataFrame:
    """Detect iconic collector Pokémon and popular Trainer/Waifu cards across EN & TH text."""
    combined = name_en.fillna("").astype(str)
    if name_th is not None:
        combined = combined + " " + name_th.fillna("").astype(str)
    return pd.DataFrame(
        {
            "is_iconic_pokemon": combined.str.contains(ICONIC_POKEMON_PATTERN, regex=True).astype(float),
            "is_trainer_waifu": combined.str.contains(TRAINER_WAIFU_PATTERN, regex=True).astype(float),
        },
        index=name_en.index,
    )


class HierarchicalTargetEncoder:
    """
    Empirical Bayes Hierarchical Target Encoder for multi-language collectibles.
    Shrinks sparse (language, rarity) estimates toward global rarity prior,
    and global rarity/series estimates toward overall grand mean.
    MUST be fit strictly inside training folds!
    """

    def __init__(self, m_global: float = 20.0, m_lang: float = 15.0):
        self.m_global = m_global
        self.m_lang = m_lang
        self.grand_mean_: float = 0.0
        self.rarity_map_: Dict[str, float] = {}
        self.series_map_: Dict[str, float] = {}
        self.lang_rarity_map_: Dict[str, float] = {}

    def fit(self, df: pd.DataFrame, target_col: str = "log_price_thb_t") -> "HierarchicalTargetEncoder":
        # Deduplicate to card-language mean so high-frequency cards don't dominate priors
        card_lvl = (
            df.groupby(["canonical_card_id", "language"])
            .agg(
                val=(target_col, "mean"),
                rarity_std=("rarity_std", "first"),
                series=("series", "first"),
            )
            .reset_index()
        )
        self.grand_mean_ = float(card_lvl["val"].mean())

        def _eb(grp_col: str, prior: float, m: float) -> Dict[str, float]:
            g = card_lvl.groupby(grp_col)["val"].agg(["count", "mean"])
            sm = (g["count"] * g["mean"] + m * prior) / (g["count"] + m)
            return {str(k): round(float(v), 5) for k, v in sm.items()}

        self.rarity_map_ = _eb("rarity_std", self.grand_mean_, self.m_global)
        self.series_map_ = _eb("series", self.grand_mean_, self.m_global)

        # Level-2 hierarchical shrinkage: (language, rarity) -> rarity global prior
        card_lvl["lr_key"] = card_lvl["language"].astype(str) + "__" + card_lvl["rarity_std"].astype(str)
        g_lr = card_lvl.groupby(["lr_key", "rarity_std"])["val"].agg(["count", "mean"]).reset_index()
        lr_map: Dict[str, float] = {}
        for _, r in g_lr.iterrows():
            prior = self.rarity_map_.get(str(r["rarity_std"]), self.grand_mean_)
            val = (r["count"] * r["mean"] + self.m_lang * prior) / (r["count"] + self.m_lang)
            lr_map[str(r["lr_key"])] = round(float(val), 5)
        self.lang_rarity_map_ = lr_map
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out["rarity_te"] = out["rarity_std"].astype(str).map(self.rarity_map_).fillna(self.grand_mean_)
        out["series_te"] = out["series"].astype(str).map(self.series_map_).fillna(self.grand_mean_)
        lr_keys = out["language"].astype(str) + "__" + out["rarity_std"].astype(str)
        out["lang_rarity_te"] = lr_keys.map(self.lang_rarity_map_).fillna(out["rarity_te"])
        return out

    def to_dict(self) -> dict:
        return {
            "grand_mean": round(self.grand_mean_, 5),
            "rarity_te": self.rarity_map_,
            "series_te": self.series_map_,
            "lang_rarity_te": self.lang_rarity_map_,
        }


def load_local_thai_comps(local_comps_dir: Path) -> pd.DataFrame:
    """
    Optional importer for user-provided local Thai comps (CSV/Excel from Facebook Groups,
    Shopee, Lazada, or Thai card shops) placed in `model/data/thai_market/local_comps/`.
    Standardizes columns to:
      date, set_code, card_number, name_th, price_thb, record_type (sold/ask/bid),
      channel (fb_group/shopee/lazada/local_shop), seller_type (local_shop/individual), grade.
    """
    if not local_comps_dir.exists():
        return pd.DataFrame()
    files = sorted(
        p for p in local_comps_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".csv", ".xlsx", ".xls"}
    )
    if not files:
        return pd.DataFrame()

    frames = []
    for p in files:
        try:
            df = pd.read_excel(p) if p.suffix.lower() in {".xlsx", ".xls"} else pd.read_csv(p)
        except Exception:
            continue
        if df.empty:
            continue
        lower_map = {re.sub(r"[\s_\-]+", "", str(c).lower()): c for c in df.columns}

        def _pick(cands: List[str], default=None):
            for k in cands:
                if k in lower_map:
                    return df[lower_map[k]]
            return pd.Series([default] * len(df))

        price_raw = _pick(["pricethb", "price", "thb", "ราคา", "ราคาบาท", "ราคาจบ"])
        price_num = pd.to_numeric(
            price_raw.astype(str).str.replace(r"[฿,\sบาทTHBthb]", "", regex=True), errors="coerce"
        )
        out = pd.DataFrame(
            {
                "date": pd.to_datetime(_pick(["date", "วันที่", "timestamp", "solddate"]), errors="coerce"),
                "set_code": _pick(["setcode", "set", "ชุด", "รหัสชุด"], "").astype(str).str.strip(),
                "card_number": _pick(["cardnumber", "number", "เลขการ์ด"], "").astype(str).str.strip(),
                "name_th": _pick(["nameth", "name", "cardname", "ชื่อการ์ด", "ชื่อ"], "").astype(str).str.strip(),
                "price_thb": price_num,
                "record_type": _pick(["recordtype", "type", "ประเภท"], "sold").astype(str).str.lower().str.strip(),
                "channel": _pick(["channel", "source", "platform", "ช่องทาง"], "fb_group").astype(str).str.lower().str.strip(),
                "seller_type": _pick(["sellertype", "seller", "ผู้ขาย"], "individual").astype(str).str.lower().str.strip(),
                "grade": _pick(["grade", "เกรด", "condition"], "raw").astype(str).str.lower().str.strip(),
            }
        )
        out = out.dropna(subset=["date", "price_thb"])
        out = out[out["price_thb"] >= 1.0]
        frames.append(out)

    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
