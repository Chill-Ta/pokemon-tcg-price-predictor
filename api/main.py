"""
FastAPI Backend for Pokémon TCG Multi-Horizon Price Forecaster (1D–5Y) & Portfolio Engine.
Serves LightGBM / Hybrid Quantile models + searchable 15,000-card multi-market catalogs
(5,000 Thai + 5,000 Japanese + 5,000 English) with historical price series, multi-horizon
forecasting up to 5 years, Thailand grading ROI, and dual USD ($) + THB (฿) conversion.
"""

import gzip
import io
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parent
ARTIFACTS_DIR = BASE_DIR / "artifacts"
TCGCSV_PATH = ARTIFACTS_DIR / "tcgcsv_latest.json"
PRICECHARTING_PATH = ARTIFACTS_DIR / "pricecharting_psa.json"
PRICECHARTING_DIR = (
    REPO_DIR / "model" / "data" / "pricecharting"
    if (REPO_DIR / "model").exists()
    else BASE_DIR / "data" / "pricecharting"
)

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from model.thai_market.grading_roi import ThaiGradingConfig, compare_grading_options_table
from api.supabase_store import SupabaseCatalogStore

SUPABASE = SupabaseCatalogStore()

app = FastAPI(
    title="Pokémon TCG Price Forecaster API (Up to 5 Years)",
    description="Quant LightGBM Time-Series & Multi-Horizon Forecast API for Pokémon TCG (1 day to 5 years, P10/P90 risk bands, Bullish signal & Fair Value) in USD & THB.",
    version="2.0.0-pokemon-tcg",
)

cors_origins = os.getenv("CORS_ORIGINS", "*").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in cors_origins],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)

VERCEL_DATA_DIR = REPO_DIR / "vercel-api" / "api" / "data"


def _load_catalog_json(filename: str) -> List[Dict[str, Any]]:
    raw_path = ARTIFACTS_DIR / filename
    if raw_path.exists():
        with open(raw_path, "r", encoding="utf-8") as f:
            return json.load(f)
    gz_path = VERCEL_DATA_DIR / f"{filename}.gz"
    if gz_path.exists():
        with gzip.open(gz_path, "rt", encoding="utf-8") as f:
            return json.load(f)
    return []


with open(ARTIFACTS_DIR / "metadata.json", "r", encoding="utf-8") as f:
    META: Dict[str, Any] = json.load(f)

CATALOG: List[Dict[str, Any]] = _load_catalog_json("cards_catalog.json")

CATALOG_BY_ID: Dict[str, Dict[str, Any]] = {c["card_variant_id"]: c for c in CATALOG}
CATALOG_BY_CARD_ID: Dict[str, Dict[str, Any]] = {}
CATALOG_BY_NAME: Dict[str, Dict[str, Any]] = {}
EN_SET_CODES: Dict[str, str] = {}
EN_SEARCH_INDEX: List[Tuple[str, str, str, Dict[str, Any]]] = []
_en_sets_acc: set[str] = set()
_en_rars_acc: set[str] = set()

for _c in CATALOG:
    _cid_low = str(_c.get("card_id", "")).strip().lower()
    if _cid_low and _cid_low not in CATALOG_BY_CARD_ID:
        CATALOG_BY_CARD_ID[_cid_low] = _c
    _nm_low = re.sub(r"[^a-z0-9]+", " ", str(_c.get("name", "")).lower()).strip()
    if _nm_low and _nm_low not in CATALOG_BY_NAME:
        CATALOG_BY_NAME[_nm_low] = _c

    _col = str(_c.get("collection") or "")
    _rar = str(_c.get("rarity") or "")
    if _col:
        _en_sets_acc.add(_col)
        if _col not in EN_SET_CODES:
            _cid_raw = str(_c.get("card_id") or "")
            _pfx = _cid_raw.split("-")[0] if "-" in _cid_raw else _cid_raw
            if _pfx:
                EN_SET_CODES[_col] = _pfx.upper()
    if _rar:
        _en_rars_acc.add(_rar)

    _hay = f"{_c.get('name', '')} {_col} {_c.get('series', '')} {_rar} {_c.get('card_id', '')}".lower()
    EN_SEARCH_INDEX.append((_col.lower(), _rar.lower(), _hay, _c))

EN_SETS: List[str] = sorted(_en_sets_acc)
EN_RARITIES: List[str] = sorted(_en_rars_acc)

MODELS = joblib.load(ARTIFACTS_DIR / "model_bundle.joblib")
USD_TO_THB: float = float(META.get("usd_to_thb", 34.5))
MAX_HORIZON_WEEKS: int = 260  # 5 years
DEFAULT_HORIZON_WEEKS: int = 52  # Default 1 year (not fixed to 4 weeks)

TCGCSV_DATA: Dict[str, Any] = {}
PRICECHARTING_DATA: Dict[str, Any] = {}
THAI_CATALOG: List[Dict[str, Any]] = []
THAI_BY_ID: Dict[str, Dict[str, Any]] = {}
THAI_SETS: List[str] = []
THAI_RARITIES: List[str] = []
THAI_SEARCH_INDEX: List[Tuple[str, str, str, Dict[str, Any]]] = []
JP_CATALOG: List[Dict[str, Any]] = []
JP_BY_ID: Dict[int, Dict[str, Any]] = {}
JP_SETS: List[str] = []
JP_RARITIES: List[str] = []
JP_SEARCH_INDEX: List[Tuple[str, str, str, Dict[str, Any]]] = []


def _load_multi_market_catalogs() -> None:
    global THAI_CATALOG, THAI_BY_ID, THAI_SETS, THAI_RARITIES, THAI_SEARCH_INDEX
    global JP_CATALOG, JP_BY_ID, JP_SETS, JP_RARITIES, JP_SEARCH_INDEX
    try:
        THAI_CATALOG = _load_catalog_json("thai_cards_catalog.json")
        if THAI_CATALOG:
            THAI_BY_ID = {str(c["card_uid"]): c for c in THAI_CATALOG}
            th_sets: set[str] = set()
            th_rars: set[str] = set()
            th_idx: List[Tuple[str, str, str, Dict[str, Any]]] = []
            for c in THAI_CATALOG:
                sc = str(c.get("set_code", ""))
                rar = str(c.get("rarity", ""))
                if sc:
                    th_sets.add(sc)
                if rar:
                    th_rars.add(rar)
                hay = f"{c.get('name_th','')} {c.get('name_en','')} {sc} {c.get('set_name_th','')} {c.get('card_number','')} {rar}".lower()
                summary = {k: v for k, v in c.items() if k != "history"}
                th_idx.append((sc.lower(), rar.lower(), hay, summary))
            THAI_SETS = sorted(th_sets)
            THAI_RARITIES = sorted(th_rars)
            THAI_SEARCH_INDEX = th_idx
    except Exception:
        THAI_CATALOG, THAI_BY_ID, THAI_SETS, THAI_RARITIES, THAI_SEARCH_INDEX = [], {}, [], [], []
    try:
        JP_CATALOG = _load_catalog_json("jp_cards_catalog.json")
        if JP_CATALOG:
            JP_BY_ID = {int(c["product_id"]): c for c in JP_CATALOG}
            jp_sets: set[str] = set()
            jp_rars: set[str] = set()
            jp_idx: List[Tuple[str, str, str, Dict[str, Any]]] = []
            for c in JP_CATALOG:
                sc = str(c.get("jp_set_code", ""))
                rar = str(c.get("rarity", ""))
                if sc:
                    jp_sets.add(sc)
                if rar:
                    jp_rars.add(rar)
                hay = f"{c.get('name_en','')} {sc} {c.get('card_number','')} {rar}".lower()
                summary = {k: v for k, v in c.items() if k != "history"}
                if not summary.get("image_url"):
                    summary["image_url"] = f"https://tcgplayer-cdn.tcgplayer.com/product/{summary['product_id']}_in_400x400.jpg"
                jp_idx.append((sc.lower(), rar.lower(), hay, summary))
            JP_SETS = sorted(jp_sets)
            JP_RARITIES = sorted(jp_rars)
            JP_SEARCH_INDEX = jp_idx
    except Exception:
        JP_CATALOG, JP_BY_ID, JP_SETS, JP_RARITIES, JP_SEARCH_INDEX = [], {}, [], [], []


_load_multi_market_catalogs()


def _reload_external_sources() -> None:
    global TCGCSV_DATA, PRICECHARTING_DATA
    if TCGCSV_PATH.exists():
        try:
            with open(TCGCSV_PATH, "r", encoding="utf-8") as f:
                TCGCSV_DATA = json.load(f)
        except Exception:
            TCGCSV_DATA = {}
    else:
        TCGCSV_DATA = {}

    if PRICECHARTING_PATH.exists():
        try:
            with open(PRICECHARTING_PATH, "r", encoding="utf-8") as f:
                PRICECHARTING_DATA = json.load(f)
        except Exception:
            PRICECHARTING_DATA = {}
    else:
        PRICECHARTING_DATA = {}


_reload_external_sources()


def _get_live_raw_price(card: Dict[str, Any]) -> Tuple[float, str, Optional[Dict[str, Any]]]:
    rec = (TCGCSV_DATA.get("prices") or {}).get(card["card_variant_id"])
    if rec and rec.get("marketPriceUsd") and float(rec["marketPriceUsd"]) >= 0.25:
        return float(rec["marketPriceUsd"]), "tcgcsv", rec
    return float(card["latest_price_usd"]), "catalog", None


def _get_psa_info(card: Dict[str, Any], raw_price_usd: float) -> Dict[str, Any]:
    pc = (PRICECHARTING_DATA.get("cards") or {}).get(card["card_variant_id"])
    age = float(card.get("features", {}).get("card_age_years", 5.0))
    is_vintage = age >= 15.0
    is_mid = 7.0 <= age < 15.0

    est_m9 = 2.6 if is_vintage else (1.9 if is_mid else 1.35)
    est_m10 = 8.5 if is_vintage else (4.8 if is_mid else 2.8)

    if pc and (pc.get("psa9PriceUsd") or pc.get("psa10PriceUsd")):
        p9 = float(pc["psa9PriceUsd"]) if pc.get("psa9PriceUsd") else round(raw_price_usd * est_m9, 2)
        p10 = float(pc["psa10PriceUsd"]) if pc.get("psa10PriceUsd") else round(raw_price_usd * est_m10, 2)
        return {
            "rawUsd": round(raw_price_usd, 2),
            "rawThb": to_thb(raw_price_usd),
            "psa9Usd": round(p9, 2),
            "psa9Thb": to_thb(p9),
            "psa10Usd": round(p10, 2),
            "psa10Thb": to_thb(p10),
            "psaSource": "pricecharting",
            "hasMultiYearHistory": bool(pc.get("historyPoints", 0) >= 12),
            "historyMultiYear": pc.get("historyMultiYear") or [],
            "annualDriftRaw": pc.get("annualDriftRaw"),
            "annualDriftPsa9": pc.get("annualDriftPsa9"),
            "annualDriftPsa10": pc.get("annualDriftPsa10"),
        }

    p9 = round(max(1.0, raw_price_usd * est_m9), 2)
    p10 = round(max(p9 * 1.5, raw_price_usd * est_m10), 2)
    return {
        "rawUsd": round(raw_price_usd, 2),
        "rawThb": to_thb(raw_price_usd),
        "psa9Usd": p9,
        "psa9Thb": to_thb(p9),
        "psa10Usd": p10,
        "psa10Thb": to_thb(p10),
        "psaSource": "estimated",
        "hasMultiYearHistory": False,
        "historyMultiYear": [],
        "annualDriftRaw": None,
        "annualDriftPsa9": None,
        "annualDriftPsa10": None,
    }


def to_thb(usd: float) -> float:
    return round(usd * USD_TO_THB, 2)


def format_horizon_label_th(horizon_weeks: int) -> str:
    if horizon_weeks < 4:
        return f"{horizon_weeks} สัปดาห์"
    if horizon_weeks == 4:
        return "1 เดือน (4 สัปดาห์)"
    if horizon_weeks == 13:
        return "3 เดือน"
    if horizon_weeks == 26:
        return "6 เดือน"
    if horizon_weeks == 39:
        return "9 เดือน"
    if horizon_weeks % 52 == 0:
        return f"{horizon_weeks // 52} ปี"
    if horizon_weeks > 52:
        yrs = horizon_weeks // 52
        mos = round((horizon_weeks % 52) / 4.333)
        if mos <= 0:
            return f"{yrs} ปี"
        if mos >= 12:
            return f"{yrs + 1} ปี"
        return f"{yrs} ปี {mos} เดือน"
    if horizon_weeks % 4 == 0:
        return f"{horizon_weeks // 4} เดือน"
    return f"{horizon_weeks} สัปดาห์"


def _estimate_long_term_params(
    fmap: Dict[str, float],
    current_price_usd: float,
    fair_val_usd: float,
    history: Optional[List[Dict[str, Any]]] = None,
) -> tuple[float, float]:
    """Return (annual_mu, weekly_sigma) for extending forecasts beyond 4 weeks up to 5 years."""
    if history:
        prices = np.array([h["price_usd"] for h in history if h.get("price_usd", 0) > 0], dtype=np.float64)
        if len(prices) >= 6:
            weekly_rets = np.diff(np.log(prices))
            raw_mu_w = float(np.mean(weekly_rets))
            raw_sigma_w = float(np.std(weekly_rets))
            annual_mu_card = float(np.clip(raw_mu_w * 52.0, -0.04, 0.12))
            base_annual_mu = 0.5 * annual_mu_card + 0.5 * 0.05
            sigma_w = float(np.clip(raw_sigma_w, 0.015, 0.045))
            return base_annual_mu, sigma_w

    vintage_bonus = 0.015 if float(fmap.get("is_vintage", 0.0)) >= 0.5 else 0.0
    pop_bonus = 0.01 if float(fmap.get("is_top50_pokemon", 0.0)) >= 0.5 else 0.0
    fv_pull = 0.10 * float(
        np.clip(math.log(max(0.25, fair_val_usd) / max(0.25, current_price_usd)), -0.4, 0.4)
    )
    base_annual_mu = float(np.clip(0.05 + vintage_bonus + pop_bonus + fv_pull, -0.04, 0.12))
    sigma_w = float(np.clip(float(fmap.get("volatility_4w", 0.04)) * 0.45, 0.018, 0.045))
    return base_annual_mu, sigma_w


def _project_horizon_log_returns(
    ret_4w: float,
    p10_ret_4w: float,
    p90_ret_4w: float,
    bull_prob_4w: float,
    horizon_weeks: int,
    annual_mu: float,
    sigma_w: float,
) -> tuple[float, float, float, float]:
    """Scale LightGBM 4-week log-return & P10/P90 quantiles smoothly to any horizon in [1, 260] weeks."""
    lo_spread_4w = max(0.03, ret_4w - p10_ret_4w)
    hi_spread_4w = max(0.03, p90_ret_4w - ret_4w)

    if horizon_weeks == 4:
        return ret_4w, p10_ret_4w, p90_ret_4w, bull_prob_4w

    if horizon_weeks < 4:
        frac = horizon_weeks / 4.0
        ret_h = ret_4w * frac
        p10_h = ret_h - lo_spread_4w * math.sqrt(frac)
        p90_h = ret_h + hi_spread_4w * math.sqrt(frac)
        sigma_h = max(0.02, ((lo_spread_4w + hi_spread_4w) / (2.0 * 1.2816)) * math.sqrt(frac))
        z = (math.log(1.05) - ret_h) / (sigma_h * math.sqrt(2.0))
        prob_normal = 0.5 * math.erfc(z)
        bull_prob_h = float(np.clip(frac * bull_prob_4w + (1.0 - frac) * prob_normal, 0.01, 0.99))
        return ret_h, p10_h, p90_h, bull_prob_h

    extra_w = horizon_weeks - 4
    mu_w = annual_mu / 52.0
    ret_h = ret_4w + mu_w * extra_w
    extra_band = 1.2816 * sigma_w * math.sqrt(extra_w)
    lo_spread_h = math.sqrt(lo_spread_4w ** 2 + extra_band ** 2)
    hi_spread_h = math.sqrt(hi_spread_4w ** 2 + extra_band ** 2)
    p10_h = ret_h - lo_spread_h
    p90_h = ret_h + hi_spread_h

    sigma_h = max(0.03, (lo_spread_h + hi_spread_h) / (2.0 * 1.2816))
    z = (math.log(1.05) - ret_h) / (sigma_h * math.sqrt(2.0))
    prob_normal = 0.5 * math.erfc(z)
    w_ml = math.exp(-extra_w / 8.0)
    bull_prob_h = float(np.clip(w_ml * bull_prob_4w + (1.0 - w_ml) * prob_normal, 0.01, 0.99))
    return ret_h, p10_h, p90_h, bull_prob_h


def classify_signal(expected_ret_pct: float, bullish_prob: float) -> str:
    if bullish_prob >= 0.58 or expected_ret_pct >= 3.5:
        return "Bullish"
    if bullish_prob <= 0.35 or expected_ret_pct <= -3.5:
        return "Bearish"
    return "Neutral"


def parse_pop_rank(val: Any) -> float:
    if val is None:
        return 500.0
    m = re.search(r"(\d+)", str(val))
    return float(m.group(1)) if m else 500.0


def _score_feature_dict(
    fmap: Dict[str, float],
    current_price_usd: float,
    horizon_weeks: int = DEFAULT_HORIZON_WEEKS,
    history: Optional[List[Dict[str, Any]]] = None,
    override_annual_mu: Optional[float] = None,
) -> Dict[str, Any]:
    feats = META["forecast_features"]
    fund_feats = META["fundamental_features"]

    X = np.array([[fmap[c] for c in feats]], dtype=np.float32)
    X_fund = np.array([[fmap[c] for c in fund_feats]], dtype=np.float32)

    ret_4w = float(np.clip(MODELS["forecast_return"].predict(X)[0], -0.6, 0.6))
    p10_ret_4w = float(np.clip(MODELS["forecast_p10"].predict(X)[0], -0.8, 0.4))
    p90_ret_4w = float(np.clip(MODELS["forecast_p90"].predict(X)[0], -0.3, 0.9))
    p10_ret_4w = min(p10_ret_4w, ret_4w - 0.03)
    p90_ret_4w = max(p90_ret_4w, ret_4w + 0.03)

    bull_prob_4w = float(MODELS["bullish_clf"].predict_proba(X)[0, 1])
    fair_val_usd = float(np.exp(np.clip(MODELS["coldstart_fair_value"].predict(X_fund)[0], -1.0, 8.5)))

    annual_mu, sigma_w = _estimate_long_term_params(fmap, current_price_usd, fair_val_usd, history)
    if override_annual_mu is not None:
        annual_mu = float(np.clip(0.65 * override_annual_mu + 0.35 * annual_mu, -0.06, 0.16))
    ret_h, p10_ret, p90_ret, bull_prob = _project_horizon_log_returns(
        ret_4w, p10_ret_4w, p90_ret_4w, bull_prob_4w, horizon_weeks, annual_mu, sigma_w
    )

    pred_usd = max(0.25, current_price_usd * math.exp(ret_h))
    p10_usd = max(0.25, current_price_usd * math.exp(p10_ret))
    p90_usd = max(pred_usd, current_price_usd * math.exp(p90_ret))
    exp_ret_pct = (pred_usd / max(0.01, current_price_usd) - 1.0) * 100.0

    # Counterfactual drivers (in % return impact from LightGBM short-term signal)
    gm = META["encoders"]["global_mean_log_price"]
    cf_variants = [
        (
            "โมเมนตัมราคาย้อนหลัง (1–8 สัปดาห์)",
            {**fmap, "return_1w": 0.0, "return_2w": 0.0, "return_4w": 0.0, "return_8w": 0.0, "ma_4w_ratio": 1.0, "ma_12w_ratio": 1.0, "rsi_4w": 50.0},
        ),
        (
            "วอลุ่มซื้อขายและสภาพคล่อง (Volume Surge)",
            {**fmap, "vol_1w_log": 1.0, "vol_ma_4w_log": 1.0, "vol_surge_ratio": 1.0},
        ),
        (
            "ความผันผวนและ Drawdown จากจุดสูงสุด",
            {**fmap, "volatility_4w": 0.05, "volatility_8w": 0.06, "dist_from_12w_high": -0.05},
        ),
        (
            "ความหายาก / ซีรีส์ / นักวาด (Fundamentals)",
            {**fmap, "rarity_te": gm, "series_te": gm, "artist_te": gm, "is_vintage": 0.0},
        ),
        (
            "ระดับความนิยมของโปเกมอน (Popularity)",
            {**fmap, "popularity_rank_num": 500.0, "is_top50_pokemon": 0.0},
        ),
    ]
    X_cf = np.array([[vm[c] for c in feats] for _, vm in cf_variants], dtype=np.float32)
    cf_rets = np.clip(MODELS["forecast_return"].predict(X_cf), -0.6, 0.6)

    drivers = []
    for i, (label, _) in enumerate(cf_variants):
        delta_pct = (math.exp(ret_4w) - math.exp(float(cf_rets[i]))) * 100.0
        drivers.append({"label": label, "deltaPct": round(delta_pct, 2)})
    drivers.sort(key=lambda d: abs(d["deltaPct"]), reverse=True)

    return {
        "horizonWeeks": horizon_weeks,
        "horizonLabel": format_horizon_label_th(horizon_weeks),
        "currentPriceUsd": round(current_price_usd, 2),
        "currentPriceThb": to_thb(current_price_usd),
        "predictedPriceUsd": round(pred_usd, 2),
        "predictedPriceThb": to_thb(pred_usd),
        "priceP10Usd": round(p10_usd, 2),
        "priceP10Thb": to_thb(p10_usd),
        "priceP90Usd": round(p90_usd, 2),
        "priceP90Thb": to_thb(p90_usd),
        "expectedReturnPct": round(exp_ret_pct, 2),
        "bullishProb": round(bull_prob, 3),
        "signal": classify_signal(exp_ret_pct, bull_prob),
        "fairValueUsd": round(fair_val_usd, 2),
        "fairValueThb": to_thb(fair_val_usd),
        "drivers": drivers,
        "_internal": {
            "ret_4w": ret_4w,
            "p10_ret_4w": p10_ret_4w,
            "p90_ret_4w": p90_ret_4w,
            "bull_prob_4w": bull_prob_4w,
            "annual_mu": annual_mu,
            "sigma_w": sigma_w,
        },
    }


class CustomCardRequest(BaseModel):
    card_name: str = "Charizard"
    rarity: str = "Rare Holo"
    series: str = "Base"
    artist: str = "Mitsuhiro Arita"
    is_holofoil: bool = True
    card_age_years: float = Field(default=10.0, ge=0.0, le=30.0)
    popularity_rank_num: int = Field(default=1, ge=1, le=1000)
    current_price_usd: float = Field(default=45.0, ge=0.25, le=10000.0)
    return_1w_pct: float = Field(default=2.0, ge=-60.0, le=100.0)
    return_4w_pct: float = Field(default=8.0, ge=-70.0, le=150.0)
    volatility_4w: float = Field(default=0.08, ge=0.0, le=0.8)
    weekly_volume: int = Field(default=12, ge=0, le=500)
    vol_surge_ratio: float = Field(default=1.4, ge=0.0, le=10.0)
    horizon_weeks: int = Field(default=DEFAULT_HORIZON_WEEKS, ge=1, le=MAX_HORIZON_WEEKS)


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "models_loaded": list(MODELS.keys()),
        "storage_backend": "supabase" if SUPABASE.is_seeded("th") else "local_json",
        "supabase_configured": SUPABASE.enabled,
        "catalog_cards": len(CATALOG),
        "usd_to_thb": USD_TO_THB,
    }


@app.get("/api/metadata")
def get_metadata() -> Dict[str, Any]:
    return META


@app.get("/api/data-sources")
def get_data_sources() -> Dict[str, Any]:
    return {
        "tcgcsv": {
            "loaded": bool(TCGCSV_DATA.get("prices")),
            "syncedAt": TCGCSV_DATA.get("syncedAt"),
            "snapshotDate": TCGCSV_DATA.get("snapshotDate"),
            "matchedCards": TCGCSV_DATA.get("matchedCards", 0),
            "totalCatalogCards": len(CATALOG),
            "fetchedGroups": TCGCSV_DATA.get("fetchedGroups", 0),
        },
        "pricecharting": {
            "loaded": bool(PRICECHARTING_DATA.get("cards")),
            "ingestedAt": PRICECHARTING_DATA.get("ingestedAt"),
            "matchedCards": PRICECHARTING_DATA.get("matchedCards", 0),
            "multiYearCards": PRICECHARTING_DATA.get("multiYearCards", 0),
            "filesProcessed": PRICECHARTING_DATA.get("filesProcessed", []),
        },
    }


@app.post("/api/tcgcsv/sync")
def trigger_tcgcsv_sync() -> Dict[str, Any]:
    try:
        try:
            from services.fetch_tcgcsv import sync_tcgcsv_prices
        except ImportError:
            from model.en_market.fetch_tcgcsv import sync_tcgcsv_prices

        result = sync_tcgcsv_prices(catalog_path=ARTIFACTS_DIR / "cards_catalog.json", out_path=TCGCSV_PATH)
        _reload_external_sources()
        return {
            "status": "ok",
            "syncedAt": result["syncedAt"],
            "snapshotDate": result["snapshotDate"],
            "matchedCards": result["matchedCards"],
            "totalCatalogCards": result["totalCatalogCards"],
            "fetchedGroups": result["fetchedGroups"],
            "elapsedSec": result["elapsedSec"],
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถซิงค์ราคาจาก TCGCSV ได้: {exc}")


SUPPORTED_TABLE_EXTS = (".csv", ".xlsx", ".xls")


def _read_tabular_bytes(filename: str, raw_bytes: bytes) -> pd.DataFrame:
    lower = filename.lower()
    if lower.endswith(".csv"):
        return pd.read_csv(io.BytesIO(raw_bytes))
    if lower.endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(raw_bytes))
    raise ValueError("รองรับเฉพาะไฟล์ .csv, .xlsx หรือ .xls เท่านั้น")


@app.post("/api/pricecharting/upload")
async def upload_pricecharting_csv(file: UploadFile = File(...)) -> Dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(SUPPORTED_TABLE_EXTS):
        raise HTTPException(
            status_code=400,
            detail="กรุณาอัปโหลดไฟล์ .csv หรือ Excel (.xlsx / .xls) จาก PriceCharting เท่านั้น",
        )
    try:
        PRICECHARTING_DIR.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(file.filename).name)
        dest = PRICECHARTING_DIR / safe_name
        raw_bytes = await file.read()
        with open(dest, "wb") as f:
            f.write(raw_bytes)

        try:
            from services.ingest_pricecharting import ingest_pricecharting
        except ImportError:
            from model.en_market.ingest_pricecharting import ingest_pricecharting

        result = ingest_pricecharting(
            input_dir=PRICECHARTING_DIR,
            catalog_path=ARTIFACTS_DIR / "cards_catalog.json",
            out_path=PRICECHARTING_PATH,
        )
        _reload_external_sources()
        return {
            "status": "ok",
            "fileSaved": safe_name,
            "matchedCards": result.get("matchedCards", 0),
            "multiYearCards": result.get("multiYearCards", 0),
            "totalRowsRead": result.get("totalRowsRead", 0),
            "elapsedSec": result.get("elapsedSec", 0),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ไม่สามารถนำเข้าไฟล์ PriceCharting ได้: {exc}")


@app.get("/api/cards")
def search_cards(
    q: str = Query(default="", description="Search card name, set, series, or rarity"),
    set_name: str = Query(default="", description="Filter by English set/collection name"),
    rarity: str = Query(default="", description="Filter by card rarity"),
    limit: int = Query(default=24, ge=1, le=60),
) -> Dict[str, Any]:
    query = q.strip().lower()
    set_f = set_name.strip().lower()
    rar_f = rarity.strip().lower()

    sb_res = SUPABASE.search_en(q.strip(), set_name.strip(), rarity.strip(), limit)
    if sb_res is not None:
        matched, sb_meta = sb_res
        sets_out = sb_meta.get("sets") or EN_SETS
        rarities_out = sb_meta.get("rarities") or EN_RARITIES
        set_codes_out = (sb_meta.get("extra") or {}).get("set_codes") or EN_SET_CODES
        total_cat = int(sb_meta.get("total_cards") or len(CATALOG))
    else:
        matched = []
        for col_low, rar_low, hay, c in EN_SEARCH_INDEX:
            if set_f and col_low != set_f:
                continue
            if rar_f and rar_low != rar_f:
                continue
            if query and query not in hay:
                continue
            matched.append(c)
            if len(matched) >= limit:
                break
        sets_out = EN_SETS
        rarities_out = EN_RARITIES
        set_codes_out = EN_SET_CODES
        total_cat = len(CATALOG)

    items = []
    for c in matched:
        live_raw, price_src, _ = _get_live_raw_price(c)
        psa_info = _get_psa_info(c, live_raw)
        items.append({
            "card_variant_id": c["card_variant_id"],
            "card_id": c["card_id"],
            "name": c["name"],
            "variant": c["variant"],
            "rarity": c["rarity"],
            "collection": c["collection"],
            "series": c["series"],
            "artist": c["artist"],
            "release_date": c["release_date"],
            "popularity_rank": c["popularity_rank"],
            "images_url": c["images_url"],
            "latest_price_usd": round(live_raw, 2),
            "latest_price_thb": to_thb(live_raw),
            "price_source": price_src,
            "psa9_price_usd": psa_info["psa9Usd"],
            "psa10_price_usd": psa_info["psa10Usd"],
            "psa_source": psa_info["psaSource"],
            "latest_volume": c["latest_volume"],
            "return_4w_pct": c["return_4w_pct"],
        })
    return {
        "cards": items,
        "total": len(items),
        "total_catalog": total_cat,
        "sets": sets_out,
        "set_codes": set_codes_out,
        "rarities": rarities_out,
        "usd_to_thb": USD_TO_THB,
        "tcgcsv_synced_at": TCGCSV_DATA.get("syncedAt"),
    }


@app.get("/api/cards/{card_variant_id}/forecast")
def forecast_catalog_card(
    card_variant_id: str,
    horizon_weeks: int = Query(
        default=DEFAULT_HORIZON_WEEKS,
        ge=1,
        le=MAX_HORIZON_WEEKS,
        description="Forecast horizon in weeks (1 week up to 260 weeks / 5 years)",
    ),
    grade: str = Query(
        default="raw",
        pattern="^(raw|psa9|psa10)$",
        description="Card grading tier: raw (TCGCSV live), psa9, or psa10",
    ),
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    card = SUPABASE.get_en_by_id(card_variant_id) or CATALOG_BY_ID.get(card_variant_id)
    if not card:
        raise HTTPException(status_code=404, detail="ไม่พบการ์ดที่ระบุในแคตตาล็อก")

    live_raw_usd, raw_price_source, tcgcsv_rec = _get_live_raw_price(card)
    psa_info = _get_psa_info(card, live_raw_usd)

    if grade == "psa9":
        p0 = psa_info["psa9Usd"]
        override_drift = psa_info["annualDriftPsa9"]
        grade_mult = p0 / max(0.01, float(card["latest_price_usd"]))
    elif grade == "psa10":
        p0 = psa_info["psa10Usd"]
        override_drift = psa_info["annualDriftPsa10"]
        grade_mult = p0 / max(0.01, float(card["latest_price_usd"]))
    else:
        p0 = live_raw_usd
        override_drift = psa_info["annualDriftRaw"]
        grade_mult = 1.0

    # Use PriceCharting multi-year history if available for this card & grade, else 52W TCGplayer history
    pc_multi = psa_info["historyMultiYear"]
    pc_field = "psa9_usd" if grade == "psa9" else ("psa10_usd" if grade == "psa10" else "ungraded_usd")
    pc_series = [
        {"date": pt["date"], "price_usd": float(pt[pc_field]), "volume": 0}
        for pt in pc_multi
        if pt.get(pc_field) is not None and float(pt[pc_field]) > 0
    ]

    if len(pc_series) >= 6:
        hist = pc_series
        history_source = "PriceCharting Multi-Year"
    else:
        # Scale 52-week TCGplayer history for PSA 9 / PSA 10 view if PriceCharting CSV not uploaded yet
        hist = [
            {
                "date": h["date"],
                "price_usd": round(float(h["price_usd"]) * grade_mult, 2),
                "volume": h["volume"],
            }
            for h in card["history"]
        ]
        history_source = "TCGplayer 52W"

    # Append live TCGCSV daily price point if newer than the last historical date (for Raw grade)
    if grade == "raw" and tcgcsv_rec and hist:
        snap_dt = tcgcsv_rec.get("date")
        if snap_dt and snap_dt > hist[-1]["date"]:
            hist = hist + [{"date": f"{snap_dt} (Live)", "price_usd": round(p0, 2), "volume": card["latest_volume"]}]

    scored = _score_feature_dict(
        card["features"],
        p0,
        horizon_weeks=horizon_weeks,
        history=hist,
        override_annual_mu=override_drift,
    )
    internal = scored.pop("_internal")
    scored["grade"] = grade
    scored["priceSource"] = raw_price_source if grade == "raw" else psa_info["psaSource"]
    scored["historySource"] = history_source

    chart_series = [
        {
            "date": h["date"],
            "actual_usd": h["price_usd"],
            "actual_thb": to_thb(h["price_usd"]),
            "forecast_usd": None,
            "forecast_thb": None,
            "p10_usd": None,
            "p90_usd": None,
            "p10_thb": None,
            "p90_thb": None,
            "volume": h["volume"],
        }
        for h in hist
    ]

    if hist:
        raw_last_dt = hist[-1]["date"].split(" ")[0]
        last_dt = pd.to_datetime(raw_last_dt)
        # Anchor forecast cone at the last observed point
        chart_series[-1]["forecast_usd"] = round(p0, 2)
        chart_series[-1]["forecast_thb"] = to_thb(p0)
        chart_series[-1]["p10_usd"] = round(p0, 2)
        chart_series[-1]["p90_usd"] = round(p0, 2)
        chart_series[-1]["p10_thb"] = to_thb(p0)
        chart_series[-1]["p90_thb"] = to_thb(p0)

        if horizon_weeks <= 12:
            steps = list(range(1, horizon_weeks + 1))
        elif horizon_weeks <= 52:
            steps = list(range(4, horizon_weeks + 1, 4))
            if steps[-1] != horizon_weeks:
                steps.append(horizon_weeks)
        else:
            steps = list(range(13, horizon_weeks + 1, 13))
            if steps[-1] != horizon_weeks:
                steps.append(horizon_weeks)

        for step in steps:
            f_dt = (last_dt + pd.Timedelta(weeks=step)).strftime("%Y-%m-%d")
            ret_s, p10_s, p90_s, _ = _project_horizon_log_returns(
                internal["ret_4w"],
                internal["p10_ret_4w"],
                internal["p90_ret_4w"],
                internal["bull_prob_4w"],
                step,
                internal["annual_mu"],
                internal["sigma_w"],
            )
            f_usd = round(max(0.25, p0 * math.exp(ret_s)), 2)
            lo_usd = round(max(0.25, p0 * math.exp(p10_s)), 2)
            hi_usd = round(max(f_usd, p0 * math.exp(p90_s)), 2)
            if step % 52 == 0:
                step_tag = f"+{step // 52}ปี"
            elif step >= 13:
                step_tag = f"+{round(step / 4.333)}ด."
            else:
                step_tag = f"+{step}w"
            chart_series.append({
                "date": f"{f_dt} ({step_tag})",
                "actual_usd": None,
                "actual_thb": None,
                "forecast_usd": f_usd,
                "forecast_thb": to_thb(f_usd),
                "p10_usd": lo_usd,
                "p90_usd": hi_usd,
                "p10_thb": to_thb(lo_usd),
                "p90_thb": to_thb(hi_usd),
                "volume": 0,
            })

    return {
        "card": {
            "card_variant_id": card["card_variant_id"],
            "card_id": card["card_id"],
            "name": card["name"],
            "variant": card["variant"],
            "rarity": card["rarity"],
            "collection": card["collection"],
            "series": card["series"],
            "artist": card["artist"],
            "release_date": card["release_date"],
            "popularity_rank": card["popularity_rank"],
            "images_url": card["images_url"],
            "latest_volume": card["latest_volume"],
        },
        "forecast": scored,
        "psaSummary": {
            "rawUsd": psa_info["rawUsd"],
            "rawThb": psa_info["rawThb"],
            "psa9Usd": psa_info["psa9Usd"],
            "psa9Thb": psa_info["psa9Thb"],
            "psa10Usd": psa_info["psa10Usd"],
            "psa10Thb": psa_info["psa10Thb"],
            "psaSource": psa_info["psaSource"],
            "hasMultiYearHistory": psa_info["hasMultiYearHistory"],
            "tcgcsvDate": tcgcsv_rec.get("date") if tcgcsv_rec else None,
            "tcgplayerUrl": tcgcsv_rec.get("tcgplayerUrl") if tcgcsv_rec else None,
        },
        "chartSeries": chart_series,
        "inferenceTimeMs": round((time.perf_counter() - t0) * 1000.0, 1),
    }


@app.get("/api/cards/{card_variant_id}/montecarlo")
def montecarlo_long_term(
    card_variant_id: str,
    years: int = Query(default=3, ge=1, le=5, description="Forecast horizon in years (1 to 5)"),
    scenario: str = Query(default="base", description="Market scenario: bear, base, or bull"),
    grade: str = Query(default="raw", pattern="^(raw|psa9|psa10)$"),
    n_sims: int = Query(default=1000, ge=200, le=3000),
) -> Dict[str, Any]:
    """
    Pure Monte Carlo Simulation (1–5 years) using the card's actual historical
    log-return mean & volatility (with PriceCharting multi-year drift & TCGCSV live anchor when available).
    """
    t0 = time.perf_counter()
    card = SUPABASE.get_en_by_id(card_variant_id) or CATALOG_BY_ID.get(card_variant_id)
    if not card:
        raise HTTPException(status_code=404, detail="ไม่พบการ์ดที่ระบุในแคตตาล็อก")

    live_raw_usd, _, _ = _get_live_raw_price(card)
    psa_info = _get_psa_info(card, live_raw_usd)
    if grade == "psa9":
        p0 = float(psa_info["psa9Usd"])
        pc_drift = psa_info["annualDriftPsa9"]
    elif grade == "psa10":
        p0 = float(psa_info["psa10Usd"])
        pc_drift = psa_info["annualDriftPsa10"]
    else:
        p0 = float(live_raw_usd)
        pc_drift = psa_info["annualDriftRaw"]

    hist = card["history"]
    prices = np.array([h["price_usd"] for h in hist if h["price_usd"] > 0], dtype=np.float64)

    if len(prices) >= 6:
        weekly_rets = np.diff(np.log(prices))
        raw_mu_w = float(np.mean(weekly_rets))
        raw_sigma_w = float(np.std(weekly_rets))
    else:
        raw_mu_w = 0.001
        raw_sigma_w = 0.04

    annual_mu_card = float(np.clip(raw_mu_w * 52.0, -0.04, 0.12))
    base_annual_mu = 0.5 * annual_mu_card + 0.5 * 0.05
    if pc_drift is not None:
        base_annual_mu = float(np.clip(0.65 * pc_drift + 0.35 * base_annual_mu, -0.06, 0.16))
    sigma_w = float(np.clip(raw_sigma_w, 0.015, 0.045))

    scenario_key = scenario.strip().lower()
    scenario_shift = {"bear": -0.07, "base": 0.0, "bull": 0.07}.get(scenario_key, 0.0)
    annual_mu = base_annual_mu + scenario_shift
    mu_w = annual_mu / 52.0

    total_weeks = years * 52
    rng = np.random.default_rng(42)  # Deterministic seed per card/scenario for clean UI UX
    shocks = rng.normal(loc=mu_w, scale=sigma_w, size=(n_sims, total_weeks))
    cum_log = np.cumsum(shocks, axis=1)
    paths = p0 * np.exp(cum_log)  # shape: (n_sims, total_weeks)

    # Sample quarterly points (every 13 weeks) for a smooth Fan Chart
    quarterly_points = [
        {
            "label": "วันนี้",
            "year": 0.0,
            "p10_usd": round(p0, 2),
            "p50_usd": round(p0, 2),
            "p90_usd": round(p0, 2),
            "p10_thb": to_thb(p0),
            "p50_thb": to_thb(p0),
            "p90_thb": to_thb(p0),
        }
    ]
    for w in range(13, total_weeks + 1, 13):
        col = paths[:, w - 1]
        q10 = float(np.percentile(col, 10))
        q50 = float(np.percentile(col, 50))
        q90 = float(np.percentile(col, 90))
        yr_num = round(w / 52.0, 2)
        lbl = f"ปีที่ {int(yr_num)}" if w % 52 == 0 else f"{w // 4}ด."
        quarterly_points.append({
            "label": lbl,
            "year": yr_num,
            "p10_usd": round(q10, 2),
            "p50_usd": round(q50, 2),
            "p90_usd": round(q90, 2),
            "p10_thb": to_thb(q10),
            "p50_thb": to_thb(q50),
            "p90_thb": to_thb(q90),
        })

    final_prices = paths[:, -1]
    end_p10 = float(np.percentile(final_prices, 10))
    end_p50 = float(np.percentile(final_prices, 50))
    end_p90 = float(np.percentile(final_prices, 90))
    prob_profit = float(np.mean(final_prices > p0) * 100.0)
    median_return_pct = (end_p50 / max(0.01, p0) - 1.0) * 100.0

    return {
        "card_variant_id": card_variant_id,
        "years": years,
        "scenario": scenario_key,
        "n_sims": n_sims,
        "annualized_drift_pct": round(annual_mu * 100.0, 1),
        "annualized_vol_pct": round(sigma_w * math.sqrt(52.0) * 100.0, 1),
        "currentPriceUsd": round(p0, 2),
        "currentPriceThb": to_thb(p0),
        "p10Usd": round(end_p10, 2),
        "p10Thb": to_thb(end_p10),
        "p50Usd": round(end_p50, 2),
        "p50Thb": to_thb(end_p50),
        "p90Usd": round(end_p90, 2),
        "p90Thb": to_thb(end_p90),
        "medianReturnPct": round(median_return_pct, 1),
        "probProfitPct": round(prob_profit, 1),
        "fanChart": quarterly_points,
        "inferenceTimeMs": round((time.perf_counter() - t0) * 1000.0, 1),
    }


@app.post("/api/predict-card")
def predict_custom_card(req: CustomCardRequest) -> Dict[str, Any]:
    t0 = time.perf_counter()
    enc = META["encoders"]
    gm = enc["global_mean_log_price"]

    r1 = math.log(max(0.2, 1.0 + req.return_1w_pct / 100.0))
    r4 = math.log(max(0.2, 1.0 + req.return_4w_pct / 100.0))
    ma4_ratio = min(2.5, max(0.4, 1.0 + (req.return_4w_pct / 200.0)))
    rsi = min(95.0, max(5.0, 50.0 + req.return_4w_pct * 1.2))
    vol_log = math.log1p(max(0, req.weekly_volume))

    fmap = {
        "log_price_t": math.log(max(0.25, req.current_price_usd)),
        "return_1w": r1,
        "return_2w": (r1 + r4) * 0.5,
        "return_4w": r4,
        "return_8w": r4 * 1.2,
        "ma_4w_ratio": ma4_ratio,
        "ma_12w_ratio": min(3.0, max(0.3, ma4_ratio * 1.02)),
        "volatility_4w": float(req.volatility_4w),
        "volatility_8w": float(req.volatility_4w * 1.05),
        "dist_from_12w_high": min(0.0, -abs(req.volatility_4w) * 1.2) if req.return_4w_pct < 0 else -0.02,
        "rsi_4w": rsi,
        "vol_1w_log": vol_log,
        "vol_ma_4w_log": math.log1p(max(0.0, req.weekly_volume / max(0.2, req.vol_surge_ratio))),
        "vol_surge_ratio": float(req.vol_surge_ratio),
        "card_age_years": float(req.card_age_years),
        "is_vintage": 1.0 if req.card_age_years >= 15.0 else 0.0,
        "is_holofoil": 1.0 if req.is_holofoil else 0.0,
        "popularity_rank_num": float(req.popularity_rank_num),
        "is_top50_pokemon": 1.0 if req.popularity_rank_num <= 50 else 0.0,
        "rarity_te": float(enc["rarity_te"].get(req.rarity.strip(), gm)),
        "series_te": float(enc["series_te"].get(req.series.strip(), gm)),
        "artist_te": float(enc["artist_te"].get(req.artist.strip(), gm)),
    }

    scored = _score_feature_dict(fmap, req.current_price_usd, horizon_weeks=req.horizon_weeks)
    scored.pop("_internal", None)
    scored["inferenceTimeMs"] = round((time.perf_counter() - t0) * 1000.0, 1)
    return scored


@app.post("/api/predict-csv")
async def predict_portfolio_csv(
    file: UploadFile = File(...),
    horizon_weeks: int = Query(
        default=DEFAULT_HORIZON_WEEKS,
        ge=1,
        le=MAX_HORIZON_WEEKS,
        description="Forecast horizon in weeks (1 week up to 260 weeks / 5 years)",
    ),
) -> Dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(SUPPORTED_TABLE_EXTS):
        raise HTTPException(
            status_code=400,
            detail="กรุณาอัปโหลดไฟล์นามสกุล .csv หรือ Excel (.xlsx / .xls) เท่านั้น",
        )

    t0 = time.perf_counter()
    raw_bytes = await file.read()
    try:
        df_raw = _read_tabular_bytes(file.filename, raw_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"ไม่สามารถอ่านไฟล์ได้: {exc}")

    if len(df_raw) == 0:
        raise HTTPException(status_code=400, detail="ไฟล์ที่อัปโหลดไม่มีข้อมูล")
    if len(df_raw) > 20000:
        raise HTTPException(status_code=400, detail="รองรับสูงสุด 20,000 แถวต่อครั้ง")

    # Drop completely empty rows/columns
    df_raw = df_raw.dropna(how="all").reset_index(drop=True)
    if len(df_raw) == 0:
        raise HTTPException(status_code=400, detail="ไฟล์ที่อัปโหลดไม่มีข้อมูล")

    orig_cols = [str(c) for c in df_raw.columns]
    df_raw.columns = orig_cols

    def _norm_hdr(h: str) -> str:
        return re.sub(r"[\s_\-()\[\]/]+", "", str(h).strip().lower())

    col_norm_map = {_norm_hdr(c): c for c in orig_cols}
    used_cols: set[str] = set()
    detected_columns: Dict[str, str] = {}

    def find_col(exact_aliases: List[str], contains_keywords: Optional[List[str]] = None) -> Optional[str]:
        for alias in exact_aliases:
            k = _norm_hdr(alias)
            if k in col_norm_map and col_norm_map[k] not in used_cols:
                return col_norm_map[k]
        if contains_keywords:
            for c in orig_cols:
                if c in used_cols:
                    continue
                nc = _norm_hdr(c)
                if any(_norm_hdr(kw) in nc for kw in contains_keywords):
                    return c
        return None

    def pick_smart(
        field_key: str,
        exact_aliases: List[str],
        contains_keywords: Optional[List[str]] = None,
        default: Any = None,
    ) -> Tuple[pd.Series, Optional[str]]:
        col = find_col(exact_aliases, contains_keywords)
        if col is not None:
            used_cols.add(col)
            detected_columns[field_key] = col
            return df_raw[col], col
        return pd.Series([default] * len(df_raw), index=df_raw.index), None

    def clean_numeric_series(s: pd.Series) -> pd.Series:
        cleaned = s.astype(str).str.replace(r"[$,฿%\s]|(?i:usd|thb|baht)|บาท|ใบ|ชิ้น", "", regex=True)
        return pd.to_numeric(cleaned, errors="coerce")

    enc = META["encoders"]
    gm = enc["global_mean_log_price"]
    warnings: List[str] = []

    # 1. Smart column detection (English + Thai + Collectr/TCGplayer/PriceCharting aliases)
    name_s, name_col = pick_smart(
        "card_name",
        ["card_name", "name", "product_name", "product name", "card", "title", "item", "pokemon", "ชื่อการ์ด", "ชื่อ", "การ์ด", "รายการ"],
        ["cardname", "productname", "ชื่อการ์ด", "ชื่อโปเกมอน"],
        default=None,
    )
    # Heuristic fallback: if no name column matched, pick the first text-like column
    if name_col is None:
        for c in orig_cols:
            if c in used_cols:
                continue
            sample = df_raw[c].dropna().astype(str).head(20)
            if len(sample) == 0:
                continue
            num_ratio = pd.to_numeric(sample.str.replace(r"[$,฿,\s]", "", regex=True), errors="coerce").notna().mean()
            url_ratio = sample.str.startswith("http").mean()
            if num_ratio < 0.5 and url_ratio < 0.5:
                used_cols.add(c)
                detected_columns["card_name"] = f"{c} (ตรวจจับอัตโนมัติ)"
                name_s = df_raw[c]
                name_col = c
                break

    card_names = (name_s if name_col else pd.Series([f"Card #{i + 1}" for i in range(len(df_raw))])).fillna("Unknown Card").astype(str).str.strip()

    id_s, _ = pick_smart("card_id", ["card_id", "id", "card_number", "number", "sku", "code", "รหัส", "รหัสการ์ด", "เลขการ์ด"], ["cardid", "รหัส"], default="")
    card_ids = id_s.fillna("").astype(str).str.strip()

    var_s, var_col = pick_smart("variant", ["variant", "printing", "finish", "subtype", "subtypename", "edition", "ฟอยล์", "รูปแบบ", "เวอร์ชัน"], ["variant", "holo", "ฟอยล์"], default="")
    rar_s, rar_col = pick_smart("rarity", ["rarity", "ระดับความหายาก", "ความหายาก", "แรร์"], ["rarity", "หายาก"], default="")
    ser_s, ser_col = pick_smart("series", ["series", "set", "set_name", "collection", "expansion", "console_name", "ชุด", "ซีรีส์", "คอลเลกชัน"], ["series", "setname", "ชุด"], default="")
    art_s, art_col = pick_smart("artist", ["artist", "illustrator", "นักวาด", "ผู้วาด"], ["artist", "วาด"], default="")
    img_s, img_col = pick_smart("images_url", ["images_url", "image_url", "image", "img", "รูป", "รูปภาพ"], ["image", "img"], default="")
    qty_s, _ = pick_smart("quantity", ["quantity_owned", "qty", "quantity", "count", "owned", "amount", "จำนวน", "จำนวนใบ"], ["qty", "quantity", "จำนวน"], default=1)
    rel_s, rel_col = pick_smart("release_date", ["release_date", "released", "date", "year", "ปีที่ออก", "วันวางจำหน่าย", "วันที่ออก"], ["release", "วางจำหน่าย"], default="")
    pop_s, _ = pick_smart("popularity_rank", ["popularity_rank", "popularity_rank_num", "popularity", "rank", "ความนิยม"], None, default=500)

    price_s, price_col = pick_smart(
        "price",
        [
            "current_price_usd", "price_usd", "market_price", "market_price_usd", "price", "ungraded_price",
            "holofoil_price", "value", "current_value", "unit_price", "avg_price", "cost",
            "price_thb", "current_price_thb", "thb", "ราคา", "ราคาปัจจุบัน", "ราคาตลาด", "ราคาบาท", "มูลค่า", "ราคาต่อใบ",
        ],
        ["price", "value", "ราคา", "มูลค่า", "บาท", "thb", "usd"],
        default=np.nan,
    )
    # Heuristic fallback for price: check if any unused column contains $ or ฿ values
    if price_col is None:
        for c in orig_cols:
            if c in used_cols:
                continue
            sample = df_raw[c].dropna().astype(str).head(20)
            if len(sample) > 0 and sample.str.contains(r"[$฿]", regex=True).mean() >= 0.3:
                used_cols.add(c)
                detected_columns["price"] = f"{c} (ตรวจจับอัตโนมัติ)"
                price_s = df_raw[c]
                price_col = c
                break

    # Auto-detect THB vs USD currency
    is_thb_col = False
    if price_col is not None:
        nc_p = _norm_hdr(price_col)
        has_baht_sym = price_s.dropna().astype(str).head(30).str.contains("฿|บาท", regex=True).any()
        if has_baht_sym or any(tok in nc_p for tok in ("thb", "baht", "บาท")) or (
            any(tok in nc_p for tok in ("ราคา", "มูลค่า")) and "usd" not in nc_p and "$" not in price_col
        ):
            is_thb_col = True
            detected_columns["price"] = f"{price_col} (แปลง THB → USD)"

    cur_price = clean_numeric_series(price_s)
    if is_thb_col:
        cur_price = cur_price / USD_TO_THB

    r1_s, _ = pick_smart("return_1w_pct", ["return_1w_pct", "return_1w", "change_1w"], None, default=0.0)
    r4_s, _ = pick_smart("return_4w_pct", ["return_4w_pct", "return_4w", "change_4w", "change_30d"], None, default=0.0)
    vol4_s, _ = pick_smart("volatility_4w", ["volatility_4w", "volatility"], None, default=0.08)
    wvol_s, _ = pick_smart("weekly_volume", ["weekly_volume", "quantity_sold", "volume", "sales"], None, default=5)

    # 2. Auto-enrich missing metadata & prices from our 1,200-card catalog + live TCGCSV!
    variants_list = var_s.fillna("").astype(str).str.strip().tolist()
    rarities_list = rar_s.fillna("").astype(str).str.strip().tolist()
    series_list = ser_s.fillna("").astype(str).str.strip().tolist()
    artists_list = art_s.fillna("").astype(str).str.strip().tolist()
    images_list = img_s.fillna("").astype(str).str.strip().tolist()
    rel_list = rel_s.fillna("").astype(str).str.strip().tolist()
    price_list = cur_price.tolist()
    names_list = card_names.tolist()
    ids_list = card_ids.tolist()

    catalog_matched_rows = 0
    for i in range(len(df_raw)):
        matched_card = CATALOG_BY_CARD_ID.get(ids_list[i].lower())
        if not matched_card:
            nm_key = re.sub(r"[^a-z0-9]+", " ", names_list[i].lower()).strip()
            matched_card = CATALOG_BY_NAME.get(nm_key)
        if matched_card:
            catalog_matched_rows += 1
            if not variants_list[i]:
                variants_list[i] = matched_card["variant"]
            if not rarities_list[i]:
                rarities_list[i] = matched_card["rarity"]
            if not series_list[i]:
                series_list[i] = matched_card["series"]
            if not artists_list[i]:
                artists_list[i] = matched_card["artist"]
            if not images_list[i]:
                images_list[i] = matched_card["images_url"]
            if not rel_list[i]:
                rel_list[i] = matched_card["release_date"]
            if pd.isna(price_list[i]) or float(price_list[i]) < 0.25:
                live_p, _, _ = _get_live_raw_price(matched_card)
                price_list[i] = live_p

        # Fill clean defaults for any still-empty metadata
        if not variants_list[i]:
            variants_list[i] = "Holofoil"
        if not rarities_list[i]:
            rarities_list[i] = "Rare Holo"
        if not series_list[i]:
            series_list[i] = "Sword & Shield"
        if not artists_list[i]:
            artists_list[i] = "Unknown"
        if not rel_list[i]:
            rel_list[i] = "2020-01-01"

    variants = pd.Series(variants_list, index=df_raw.index)
    rarities = pd.Series(rarities_list, index=df_raw.index)
    series_s = pd.Series(series_list, index=df_raw.index)
    artists = pd.Series(artists_list, index=df_raw.index)
    images = pd.Series(images_list, index=df_raw.index)
    qty_owned = clean_numeric_series(qty_s).fillna(1).clip(lower=1).astype(int)

    rel_dt = pd.to_datetime(pd.Series(rel_list, index=df_raw.index), errors="coerce").fillna(pd.Timestamp("2020-01-01"))
    card_age = ((pd.Timestamp.now() - rel_dt).dt.days / 365.25).clip(0.0, 30.0)
    pop_rank = pop_s.apply(parse_pop_rank)

    cur_price = pd.Series(price_list, index=df_raw.index, dtype="float64")
    has_price = cur_price.notna() & (cur_price >= 0.25)

    r1_pct = clean_numeric_series(r1_s).fillna(0.0).clip(-60, 100)
    r4_pct = clean_numeric_series(r4_s).fillna(0.0).clip(-70, 150)
    vol4 = clean_numeric_series(vol4_s).fillna(0.08).clip(0.0, 0.8)
    w_vol = clean_numeric_series(wvol_s).fillna(5).clip(lower=0)

    extra_columns = [c for c in orig_cols if c not in used_cols]

    if not has_price.any():
        warnings.append("ไม่พบคอลัมน์ราคาปัจจุบันในไฟล์ — ระบบประเมินราคาเริ่มต้นจากคุณสมบัติการ์ดให้อัตโนมัติ")
    elif catalog_matched_rows > 0:
        warnings.append(f"จับคู่ชื่อการ์ดกับฐานข้อมูลแคตตาล็อกอัตโนมัติได้ {catalog_matched_rows} รายการ (เติมรูป/ความหายาก/ราคาล่าสุดให้ครบ)")

    # Compute Fundamental Fair Value for ALL rows
    fund_df = pd.DataFrame({
        "card_age_years": card_age,
        "is_vintage": (card_age >= 15.0).astype(int),
        "is_holofoil": variants.str.lower().str.contains("holo").astype(int),
        "popularity_rank_num": pop_rank,
        "is_top50_pokemon": (pop_rank <= 50).astype(int),
        "rarity_te": rarities.map(enc["rarity_te"]).fillna(gm),
        "series_te": series_s.map(enc["series_te"]).fillna(gm),
        "artist_te": artists.map(enc["artist_te"]).fillna(gm),
    })

    X_fund = fund_df[META["fundamental_features"]].to_numpy(dtype=np.float32)
    fair_vals_usd = np.exp(np.clip(MODELS["coldstart_fair_value"].predict(X_fund), -1.0, 8.5))

    # Build forecast matrix (using current price where available, else fair value)
    anchor_price = np.where(has_price.to_numpy(), cur_price.fillna(1.0).to_numpy(), fair_vals_usd)
    r1_log = np.log(np.maximum(0.2, 1.0 + r1_pct.to_numpy() / 100.0))
    r4_log = np.log(np.maximum(0.2, 1.0 + r4_pct.to_numpy() / 100.0))
    ma4_ratio = np.clip(1.0 + r4_pct.to_numpy() / 200.0, 0.4, 2.5)
    rsi = np.clip(50.0 + r4_pct.to_numpy() * 1.2, 5.0, 95.0)

    fc_df = pd.DataFrame({
        "log_price_t": np.log(np.maximum(0.25, anchor_price)),
        "return_1w": r1_log,
        "return_2w": (r1_log + r4_log) * 0.5,
        "return_4w": r4_log,
        "return_8w": r4_log * 1.2,
        "ma_4w_ratio": ma4_ratio,
        "ma_12w_ratio": np.clip(ma4_ratio * 1.02, 0.3, 3.0),
        "volatility_4w": vol4.to_numpy(),
        "volatility_8w": vol4.to_numpy() * 1.05,
        "dist_from_12w_high": np.where(r4_pct.to_numpy() < 0, -vol4.to_numpy() * 1.2, -0.02),
        "rsi_4w": rsi,
        "vol_1w_log": np.log1p(w_vol.to_numpy()),
        "vol_ma_4w_log": np.log1p(w_vol.to_numpy()),
        "vol_surge_ratio": np.ones(len(df_raw)),
        **{c: fund_df[c].to_numpy() for c in META["fundamental_features"]},
    })

    X_fc = fc_df[META["forecast_features"]].to_numpy(dtype=np.float32)
    ret_preds = np.clip(MODELS["forecast_return"].predict(X_fc), -0.6, 0.6)
    p10_rets = np.clip(MODELS["forecast_p10"].predict(X_fc), -0.8, 0.4)
    p90_rets = np.clip(MODELS["forecast_p90"].predict(X_fc), -0.3, 0.9)
    bull_probs = MODELS["bullish_clf"].predict_proba(X_fc)[:, 1]

    raw_records = df_raw.fillna("").astype(str).to_dict(orient="records")
    predictions = []
    tot_cur_usd = 0.0
    tot_pred_usd = 0.0

    horizon_label = format_horizon_label_th(horizon_weeks)
    for i in range(len(df_raw)):
        is_fc = bool(has_price.iloc[i])
        base_usd = float(anchor_price[i])
        ret_4w = float(ret_preds[i]) if is_fc else 0.0
        p10_4w = min(float(p10_rets[i]), ret_4w - 0.03)
        p90_4w = max(float(p90_rets[i]), ret_4w + 0.03)
        bprob_4w = float(bull_probs[i])

        if is_fc:
            row_fmap = {
                "is_vintage": float(fund_df["is_vintage"].iloc[i]),
                "is_top50_pokemon": float(fund_df["is_top50_pokemon"].iloc[i]),
                "volatility_4w": float(vol4.iloc[i]),
            }
            ann_mu, sig_w = _estimate_long_term_params(row_fmap, base_usd, float(fair_vals_usd[i]))
            ret_h, p10_h, p90_h, bprob = _project_horizon_log_returns(
                ret_4w, p10_4w, p90_4w, bprob_4w, horizon_weeks, ann_mu, sig_w
            )
            pred_usd = max(0.25, base_usd * math.exp(ret_h))
            lo_usd = max(0.25, base_usd * math.exp(p10_h))
            hi_usd = max(pred_usd, base_usd * math.exp(p90_h))
            exp_pct = (pred_usd / max(0.01, base_usd) - 1.0) * 100.0
        else:
            pred_usd = float(fair_vals_usd[i])
            lo_usd = max(0.25, base_usd * math.exp(p10_4w))
            hi_usd = max(pred_usd, base_usd * math.exp(p90_4w))
            exp_pct = 0.0
            bprob = bprob_4w

        q = int(qty_owned.iloc[i])

        tot_cur_usd += base_usd * q
        tot_pred_usd += pred_usd * q

        predictions.append({
            "rowIndex": i,
            "card_id": card_ids.iloc[i] or f"CARD-{i + 1}",
            "card_name": card_names.iloc[i],
            "rarity": rarities.iloc[i],
            "series": series_s.iloc[i],
            "images_url": images.iloc[i],
            "quantity_owned": q,
            "mode": "Forecast" if is_fc else "Fair-Value",
            "current_price_usd": round(base_usd, 2),
            "current_price_thb": to_thb(base_usd),
            "predicted_price_usd": round(pred_usd, 2),
            "predicted_price_thb": to_thb(pred_usd),
            "price_p10_usd": round(lo_usd, 2),
            "price_p90_usd": round(hi_usd, 2),
            "price_p10_thb": to_thb(lo_usd),
            "price_p90_thb": to_thb(hi_usd),
            "expected_return_pct": round(exp_pct, 2),
            "bullish_prob": round(bprob, 3),
            "signal": classify_signal(exp_pct, bprob) if is_fc else "Fair Value",
            "rawRow": raw_records[i],
        })

    pnl_usd = tot_pred_usd - tot_cur_usd
    pnl_pct = (pnl_usd / max(0.01, tot_cur_usd)) * 100.0

    return {
        "predictions": predictions,
        "report": {
            "horizonWeeks": horizon_weeks,
            "horizonLabel": horizon_label,
            "totalRows": len(df_raw),
            "forecastRows": int(has_price.sum()),
            "fairValueRows": int((~has_price).sum()),
            "portfolioCurrentUsd": round(tot_cur_usd, 2),
            "portfolioCurrentThb": to_thb(tot_cur_usd),
            "portfolioForecastUsd": round(tot_pred_usd, 2),
            "portfolioForecastThb": to_thb(tot_pred_usd),
            "portfolioPnlUsd": round(pnl_usd, 2),
            "portfolioPnlThb": to_thb(pnl_usd),
            "portfolioPnlPct": round(pnl_pct, 2),
            "detectedColumns": detected_columns,
            "extraColumns": extra_columns,
            "catalogMatchedRows": catalog_matched_rows,
            "warnings": warnings,
            "inferenceTimeMs": round((time.perf_counter() - t0) * 1000.0, 1),
        },
    }


# ── Multi-Market Endpoints: Thai (TH) & Japanese (JP) + Grading ROI ──────────

PLATFORM_LABELS_TH: Dict[str, str] = {
    "facebook_local": "กลุ่ม Facebook / นัดรับ",
    "shopee_lazada": "Shopee / Lazada",
    "ebay_intl": "eBay ต่างประเทศ",
}


class GradingRoiRequest(BaseModel):
    raw_price_thb: float = Field(default=3000.0, ge=50.0, le=500000.0)
    expected_return_4w_pct: float = Field(default=0.0, ge=-50.0, le=80.0)
    gem10_prob_pct: float = Field(default=50.0, ge=5.0, le=95.0)
    customs_risk_pct: float = Field(default=15.0, ge=0.0, le=100.0)


def _compute_grading_roi_options(
    raw_price_thb: float,
    ret_p10: float = -0.09,
    ret_p50: float = 0.0,
    ret_p90: float = 0.09,
    gem10_prob: float = 0.50,
    customs_prob: float = 0.15,
) -> List[Dict[str, Any]]:
    p9 = max(0.05, min(0.85, (1.0 - gem10_prob) * 0.78))
    p8 = max(0.0, 1.0 - gem10_prob - p9)
    cfg = ThaiGradingConfig(
        prob_grade_10=gem10_prob,
        prob_grade_9=p9,
        prob_grade_8_or_less=p8,
        customs_inspect_prob=customs_prob,
    )
    df = compare_grading_options_table(raw_price_thb, ret_p10, ret_p50, ret_p90, cfg=cfg)
    rows: List[Dict[str, Any]] = []
    for _, r in df.iterrows():
        plat = str(r["exit_platform"])
        be = float(r["breakeven_gem10_rate"])
        rows.append(
            {
                "company": str(r["company"]),
                "exit_platform": plat,
                "exit_platform_th": PLATFORM_LABELS_TH.get(plat, plat),
                "turnaround_weeks": int(r["turnaround_weeks"]),
                "total_cost_thb": float(r["total_cost_thb"]),
                "grading_overhead_thb": float(r["grading_overhead_thb"]),
                "expected_customs_vat_thb": float(r["expected_customs_vat_thb"]),
                "grade10_net_thb": float(r["grade10_net_p50_thb"]),
                "grade9_net_thb": float(r["grade9_net_p50_thb"]),
                "expected_profit_thb": float(r["expected_profit_p50_thb"]),
                "downside_profit_thb": float(r["expected_profit_p10_thb"]),
                "upside_profit_thb": float(r["expected_profit_p90_thb"]),
                "expected_roi_pct": float(r["expected_roi_pct"]),
                "breakeven_gem10_pct": round(min(100.0, be * 100.0), 1),
                "is_worth_grading": bool(float(r["expected_profit_p50_thb"]) > 0 and float(r["grading_alpha_vs_raw_thb"]) > 0),
            }
        )
    return rows


@app.get("/api/thai/cards")
def search_thai_cards(
    q: str = Query(default="", description="ค้นหาชื่อการ์ดไทย/อังกฤษ รหัสชุด หรือความหายาก"),
    set_code: str = Query(default="", description="กรองตามรหัสชุด เช่น SV8a, MA1"),
    rarity: str = Query(default="", description="กรองตามระดับความหายาก เช่น SAR, SR, AR"),
    limit: int = Query(default=24, ge=1, le=60),
) -> Dict[str, Any]:
    query = q.strip().lower()
    sc_f = set_code.strip().lower()
    rar_f = rarity.strip().lower()

    sb_res = SUPABASE.search_thai(q.strip(), set_code.strip(), rarity.strip(), limit)
    if sb_res is not None:
        matched, sb_meta = sb_res
        return {
            "cards": matched,
            "total_catalog": int(sb_meta.get("total_cards") or len(THAI_CATALOG)),
            "sets": sb_meta.get("sets") or THAI_SETS,
            "rarities": sb_meta.get("rarities") or THAI_RARITIES,
        }

    matched = []
    for sc_low, rar_low, hay, summary in THAI_SEARCH_INDEX:
        if sc_f and sc_low != sc_f:
            continue
        if rar_f and rar_low != rar_f:
            continue
        if query and query not in hay:
            continue
        matched.append(summary)
        if len(matched) >= limit:
            break

    return {
        "cards": matched,
        "total_catalog": len(THAI_CATALOG),
        "sets": THAI_SETS,
        "rarities": THAI_RARITIES,
    }


@app.get("/api/thai/cards/{card_uid}")
def get_thai_card_detail(
    card_uid: str,
    gem10_prob_pct: float = Query(default=50.0, ge=5.0, le=95.0),
) -> Dict[str, Any]:
    card = SUPABASE.get_thai_by_uid(card_uid) or THAI_BY_ID.get(card_uid)
    if not card:
        raise HTTPException(status_code=404, detail="ไม่พบการ์ดภาษาไทยที่ระบุ")

    p0 = float(card["price_thb"])
    r10 = math.log(max(1.0, float(card["forecast_4w_p10_thb"])) / max(1.0, p0))
    r50 = math.log(max(1.0, float(card["forecast_4w_p50_thb"])) / max(1.0, p0))
    r90 = math.log(max(1.0, float(card["forecast_4w_p90_thb"])) / max(1.0, p0))

    grading_options = _compute_grading_roi_options(
        raw_price_thb=p0,
        ret_p10=r10,
        ret_p50=r50,
        ret_p90=r90,
        gem10_prob=gem10_prob_pct / 100.0,
    )
    return {
        "card": {k: v for k, v in card.items() if k != "history"},
        "history": card.get("history") or [],
        "gradingOptions": grading_options,
        "bestGrading": grading_options[0] if grading_options else None,
    }


@app.post("/api/thai/grading-roi")
def calculate_thai_grading_roi(req: GradingRoiRequest) -> Dict[str, Any]:
    r50 = math.log(max(0.2, 1.0 + req.expected_return_4w_pct / 100.0))
    options = _compute_grading_roi_options(
        raw_price_thb=req.raw_price_thb,
        ret_p10=r50 - 0.10,
        ret_p50=r50,
        ret_p90=r50 + 0.10,
        gem10_prob=req.gem10_prob_pct / 100.0,
        customs_prob=req.customs_risk_pct / 100.0,
    )
    return {"options": options, "best": options[0] if options else None}


@app.get("/api/jp/cards")
def search_jp_cards(
    q: str = Query(default="", description="ค้นหาชื่อการ์ดญี่ปุ่น (อังกฤษ) รหัสชุด หรือความหายาก"),
    set_code: str = Query(default="", description="กรองตามรหัสชุด JP เช่น SV8a, SV2a, S6a"),
    rarity: str = Query(default="", description="กรองตามระดับความหายาก เช่น SAR, SR, AR"),
    limit: int = Query(default=24, ge=1, le=60),
) -> Dict[str, Any]:
    query = q.strip().lower()
    sc_f = set_code.strip().lower()
    rar_f = rarity.strip().lower()

    sb_res = SUPABASE.search_jp(q.strip(), set_code.strip(), rarity.strip(), limit)
    if sb_res is not None:
        matched, sb_meta = sb_res
        return {
            "cards": matched,
            "total_catalog": int(sb_meta.get("total_cards") or len(JP_CATALOG)),
            "sets": sb_meta.get("sets") or JP_SETS,
            "rarities": sb_meta.get("rarities") or JP_RARITIES,
        }

    matched = []
    for sc_low, rar_low, hay, summary in JP_SEARCH_INDEX:
        if sc_f and sc_low != sc_f:
            continue
        if rar_f and rar_low != rar_f:
            continue
        if query and query not in hay:
            continue
        matched.append(summary)
        if len(matched) >= limit:
            break

    return {
        "cards": matched,
        "total_catalog": len(JP_CATALOG),
        "sets": JP_SETS,
        "rarities": JP_RARITIES,
    }


@app.get("/api/jp/cards/{product_id}")
def get_jp_card_detail(product_id: int) -> Dict[str, Any]:
    card = SUPABASE.get_jp_by_id(product_id) or JP_BY_ID.get(product_id)
    if not card:
        raise HTTPException(status_code=404, detail="ไม่พบการ์ดญี่ปุ่นที่ระบุ")

    hist = card.get("history") or []
    chart_series = [
        {
            "date": h["date"],
            "actual_thb": h["price_thb"],
            "forecast_thb": None,
            "p10_thb": None,
            "p90_thb": None,
        }
        for h in hist
    ]
    if hist:
        last_dt = pd.to_datetime(hist[-1]["date"])
        p0 = float(card["price_thb"])
        p10 = float(card["forecast_4w_p10_thb"])
        p50 = float(card["forecast_4w_p50_thb"])
        p90 = float(card["forecast_4w_p90_thb"])
        chart_series[-1]["forecast_thb"] = p0
        chart_series[-1]["p10_thb"] = p0
        chart_series[-1]["p90_thb"] = p0
        for step in (1, 2, 3, 4):
            frac = step / 4.0
            f_dt = (last_dt + pd.Timedelta(weeks=step)).strftime("%Y-%m-%d")
            chart_series.append(
                {
                    "date": f"{f_dt} (+{step}สัปดาห์)",
                    "actual_thb": None,
                    "forecast_thb": round(p0 + (p50 - p0) * frac, 2),
                    "p10_thb": round(p0 + (p10 - p0) * math.sqrt(frac), 2),
                    "p90_thb": round(p0 + (p90 - p0) * math.sqrt(frac), 2),
                }
            )

    card_out = {k: v for k, v in card.items() if k != "history"}
    if not card_out.get("image_url"):
        card_out["image_url"] = f"https://tcgplayer-cdn.tcgplayer.com/product/{card_out['product_id']}_in_400x400.jpg"
    return {
        "card": card_out,
        "chartSeries": chart_series,
    }
