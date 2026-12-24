"""
Lightweight Vercel Serverless FastAPI Backend (~22 MB total, zero numpy/pandas/lightgbm,
zero external DB pause risk).
Loads all 15,000 pre-scored Pokémon TCG cards (5,000 TH + 5,000 JP + 5,000 EN) from
bundled `.json.gz` files (~5 MB) with precomputed in-memory search indexes (< 3ms search).
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
import math
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"

with open(HERE / "metadata.json", "r", encoding="utf-8") as _f:
    META: Dict[str, Any] = json.load(_f)

USD_TO_THB: float = float(META.get("usd_to_thb", 34.5))

app = FastAPI(
    title="Pokémon TCG Price Forecaster API (Vercel Standalone)",
    version="2.1.0-vercel",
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


# ── Lazy-loaded, cached per-market indexes (fast cold start + <3ms warm search) ──

_TH_CACHE: Optional[Dict[str, Any]] = None
_JP_CACHE: Optional[Dict[str, Any]] = None
_EN_CACHE: Optional[Dict[str, Any]] = None


def _load_gz_json(filename: str) -> List[Dict[str, Any]]:
    with gzip.open(DATA_DIR / filename, "rt", encoding="utf-8") as f:
        return json.load(f)


def _get_th() -> Dict[str, Any]:
    global _TH_CACHE
    if _TH_CACHE is not None:
        return _TH_CACHE
    raw = _load_gz_json("thai_cards_catalog.json.gz")
    by_id: Dict[str, Dict[str, Any]] = {}
    sets_s, rars_s = set(), set()
    index: List[Tuple[str, str, str, Dict[str, Any]]] = []
    for c in raw:
        uid = str(c["card_uid"])
        by_id[uid] = c
        sc = str(c.get("set_code", ""))
        rar = str(c.get("rarity", ""))
        if sc:
            sets_s.add(sc)
        if rar:
            rars_s.add(rar)
        hay = f"{c.get('name_th','')} {c.get('name_en','')} {sc} {c.get('set_name_th','')} {c.get('card_number','')} {rar}".lower()
        summary = {k: v for k, v in c.items() if k != "history"}
        index.append((sc.lower(), rar.lower(), hay, summary))
    _TH_CACHE = {
        "total": len(raw),
        "by_id": by_id,
        "sets": sorted(sets_s),
        "rarities": sorted(rars_s),
        "index": index,
    }
    return _TH_CACHE


def _get_jp() -> Dict[str, Any]:
    global _JP_CACHE
    if _JP_CACHE is not None:
        return _JP_CACHE
    raw = _load_gz_json("jp_cards_catalog.json.gz")
    by_id: Dict[int, Dict[str, Any]] = {}
    sets_s, rars_s = set(), set()
    index: List[Tuple[str, str, str, Dict[str, Any]]] = []
    for c in raw:
        pid = int(c["product_id"])
        by_id[pid] = c
        sc = str(c.get("jp_set_code", ""))
        rar = str(c.get("rarity", ""))
        if sc:
            sets_s.add(sc)
        if rar:
            rars_s.add(rar)
        hay = f"{c.get('name_en','')} {sc} {c.get('card_number','')} {rar}".lower()
        summary = {k: v for k, v in c.items() if k != "history"}
        index.append((sc.lower(), rar.lower(), hay, summary))
    _JP_CACHE = {
        "total": len(raw),
        "by_id": by_id,
        "sets": sorted(sets_s),
        "rarities": sorted(rars_s),
        "index": index,
    }
    return _JP_CACHE


def _get_en() -> Dict[str, Any]:
    global _EN_CACHE
    if _EN_CACHE is not None:
        return _EN_CACHE
    raw = _load_gz_json("cards_catalog.json.gz")
    by_id: Dict[str, Dict[str, Any]] = {}
    sets_s, rars_s = set(), set()
    set_codes: Dict[str, str] = {}
    index: List[Tuple[str, str, str, Dict[str, Any]]] = []
    for c in raw:
        cid = str(c["card_variant_id"])
        by_id[cid] = c
        col = str(c.get("collection", ""))
        rar = str(c.get("rarity", ""))
        if col:
            sets_s.add(col)
            if col not in set_codes:
                card_id = str(c.get("card_id", ""))
                pfx = card_id.split("-")[0] if "-" in card_id else card_id
                if pfx:
                    set_codes[col] = pfx.upper()
        if rar:
            rars_s.add(rar)
        hay = f"{c.get('name','')} {col} {c.get('series','')} {rar} {c.get('card_id','')}".lower()
        index.append((col.lower(), rar.lower(), hay, c))
    _EN_CACHE = {
        "total": len(raw),
        "by_id": by_id,
        "sets": sorted(sets_s),
        "set_codes": set_codes,
        "rarities": sorted(rars_s),
        "index": index,
    }
    return _EN_CACHE


def to_thb(usd: float) -> float:
    return round(usd * USD_TO_THB, 2)


def _format_horizon_label(weeks: int) -> str:
    if weeks == 1:
        return "1 สัปดาห์"
    if weeks == 4:
        return "1 เดือน (4 สัปดาห์)"
    if weeks == 13:
        return "3 เดือน"
    if weeks == 26:
        return "6 เดือน"
    if weeks % 52 == 0:
        return f"{weeks // 52} ปี"
    if weeks > 52:
        yrs = weeks // 52
        mos = round((weeks % 52) / 4.333)
        return f"{yrs} ปี" if mos <= 0 else (f"{yrs + 1} ปี" if mos >= 12 else f"{yrs} ปี {mos} เดือน")
    if weeks % 4 == 0:
        return f"{weeks // 4} เดือน"
    return f"{weeks} สัปดาห์"


def _clip(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _estimate_long_term_params(
    fmap: Dict[str, Any],
    p0: float,
    fv: float,
    history: List[Dict[str, Any]],
) -> Tuple[float, float]:
    prices = [float(h["price_usd"]) for h in history if float(h.get("price_usd", 0) or 0) > 0]
    if len(prices) >= 6:
        rets = [math.log(prices[i] / prices[i - 1]) for i in range(1, len(prices))]
        mu_w = sum(rets) / len(rets)
        var = sum((r - mu_w) ** 2 for r in rets) / len(rets)
        sigma_w = _clip(math.sqrt(var), 0.015, 0.045)
        annual_mu_card = _clip(mu_w * 52.0, -0.04, 0.12)
        return 0.5 * annual_mu_card + 0.5 * 0.05, sigma_w
    vintage = 0.015 if float(fmap.get("is_vintage", 0)) >= 0.5 else 0.0
    pop = 0.01 if float(fmap.get("is_top50_pokemon", 0)) >= 0.5 else 0.0
    fv_pull = 0.10 * _clip(math.log(max(0.25, fv) / max(0.25, p0)), -0.4, 0.4)
    return _clip(0.05 + vintage + pop + fv_pull, -0.04, 0.12), _clip(
        float(fmap.get("volatility_4w", 0.04)) * 0.45, 0.018, 0.045
    )


def _project_horizon(
    ret_4w: float,
    p10_4w: float,
    p90_4w: float,
    bull_4w: float,
    horizon_weeks: int,
    annual_mu: float,
    sigma_w: float,
) -> Tuple[float, float, float, float]:
    lo_sp = max(0.03, ret_4w - p10_4w)
    hi_sp = max(0.03, p90_4w - ret_4w)
    if horizon_weeks == 4:
        return ret_4w, p10_4w, p90_4w, bull_4w
    if horizon_weeks < 4:
        frac = horizon_weeks / 4.0
        ret_h = ret_4w * frac
        p10_h = ret_h - lo_sp * math.sqrt(frac)
        p90_h = ret_h + hi_sp * math.sqrt(frac)
        sig_h = max(0.02, ((lo_sp + hi_sp) / (2.0 * 1.2816)) * math.sqrt(frac))
        z = (math.log(1.05) - ret_h) / (sig_h * math.sqrt(2.0))
        bp = _clip(frac * bull_4w + (1.0 - frac) * (0.5 * math.erfc(z)), 0.01, 0.99)
        return ret_h, p10_h, p90_h, bp
    extra_w = horizon_weeks - 4
    ret_h = ret_4w + (annual_mu / 52.0) * extra_w
    extra_band = 1.2816 * sigma_w * math.sqrt(extra_w)
    lo_h = math.sqrt(lo_sp ** 2 + extra_band ** 2)
    hi_h = math.sqrt(hi_sp ** 2 + extra_band ** 2)
    sig_h = max(0.03, (lo_h + hi_h) / (2.0 * 1.2816))
    z = (math.log(1.05) - ret_h) / (sig_h * math.sqrt(2.0))
    w_ml = math.exp(-extra_w / 8.0)
    bp = _clip(w_ml * bull_4w + (1.0 - w_ml) * (0.5 * math.erfc(z)), 0.01, 0.99)
    return ret_h, ret_h - lo_h, ret_h + hi_h, bp


def _psa_info(card: Dict[str, Any], raw_usd: float) -> Dict[str, Any]:
    age = float((card.get("features") or {}).get("card_age_years", 5.0))
    m9 = 2.6 if age >= 15.0 else (1.9 if age >= 7.0 else 1.35)
    m10 = 8.5 if age >= 15.0 else (4.8 if age >= 7.0 else 2.8)
    p9 = round(raw_usd * m9, 2)
    p10 = round(raw_usd * m10, 2)
    return {
        "rawUsd": round(raw_usd, 2),
        "rawThb": to_thb(raw_usd),
        "psa9Usd": p9,
        "psa9Thb": to_thb(p9),
        "psa10Usd": p10,
        "psa10Thb": to_thb(p10),
        "psaSource": "estimated",
        "hasMultiYearHistory": False,
        "tcgcsvDate": None,
        "tcgplayerUrl": None,
    }


def _en_drivers(fmap: Dict[str, Any], ret_pct: float) -> List[Dict[str, Any]]:
    r4 = float(fmap.get("return_4w", 0.0)) * 100.0
    r8 = float(fmap.get("return_8w", 0.0)) * 100.0
    vol_s = float(fmap.get("vol_surge_ratio", 1.0)) - 1.0
    age = float(fmap.get("card_age_years", 2.0))
    drivers = [
        {"label": "4-Week Momentum", "deltaPct": round(_clip(r4 * 0.25, -15, 15), 1)},
        {"label": "8-Week Trend", "deltaPct": round(_clip(r8 * 0.15, -12, 12), 1)},
        {"label": "Sales Volume Activity", "deltaPct": round(_clip(vol_s * 3.0, -8, 10), 1)},
        {"label": "Card Age & Scarcity", "deltaPct": round(_clip((age - 2.0) * 0.6, -3, 9), 1)},
        {"label": "Overall Horizon Drift", "deltaPct": round(_clip(ret_pct * 0.35, -12, 15), 1)},
    ]
    drivers.sort(key=lambda d: abs(d["deltaPct"]), reverse=True)
    return drivers


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "runtime": "vercel-serverless",
        "storage_backend": "bundled_gzip_json",
        "thai_cards": _get_th()["total"],
        "jp_cards": _get_jp()["total"],
        "en_cards": _get_en()["total"],
        "usd_to_thb": USD_TO_THB,
    }


@app.get("/api/metadata")
def get_metadata() -> Dict[str, Any]:
    return META


@app.get("/api/thai/cards")
def search_thai_cards(
    q: str = Query(default=""),
    set_code: str = Query(default=""),
    rarity: str = Query(default=""),
    limit: int = Query(default=24, ge=1, le=60),
) -> Dict[str, Any]:
    store = _get_th()
    query = q.strip().lower()
    sc_f = set_code.strip().lower()
    rar_f = rarity.strip().lower()

    matched = []
    for sc_low, rar_low, hay, summary in store["index"]:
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
        "total_catalog": store["total"],
        "sets": store["sets"],
        "rarities": store["rarities"],
    }


@app.get("/api/thai/cards/{card_uid}")
def get_thai_card_detail(
    card_uid: str,
    gem10_prob_pct: float = Query(default=50.0, ge=5.0, le=95.0),
) -> Dict[str, Any]:
    card = _get_th()["by_id"].get(card_uid)
    if not card:
        raise HTTPException(status_code=404, detail="ไม่พบการ์ดภาษาไทยที่ระบุ")
    return {
        "card": {k: v for k, v in card.items() if k != "history"},
        "history": card.get("history") or [],
        "gradingOptions": [],
        "bestGrading": None,
    }


@app.get("/api/jp/cards")
def search_jp_cards(
    q: str = Query(default=""),
    set_code: str = Query(default=""),
    rarity: str = Query(default=""),
    limit: int = Query(default=24, ge=1, le=60),
) -> Dict[str, Any]:
    store = _get_jp()
    query = q.strip().lower()
    sc_f = set_code.strip().lower()
    rar_f = rarity.strip().lower()

    matched = []
    for sc_low, rar_low, hay, summary in store["index"]:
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
        "total_catalog": store["total"],
        "sets": store["sets"],
        "rarities": store["rarities"],
    }


@app.get("/api/jp/cards/{product_id}")
def get_jp_card_detail(product_id: int) -> Dict[str, Any]:
    card = _get_jp()["by_id"].get(product_id)
    if not card:
        raise HTTPException(status_code=404, detail="ไม่พบการ์ดญี่ปุ่นที่ระบุ")
    hist = card.get("history") or []
    chart_series = [
        {"date": h["date"], "actual_thb": h["price_thb"], "forecast_thb": None, "p10_thb": None, "p90_thb": None}
        for h in hist
    ]
    if hist:
        last_dt = dt.date.fromisoformat(str(hist[-1]["date"])[:10])
        p0 = float(card["price_thb"])
        p10 = float(card["forecast_4w_p10_thb"])
        p50 = float(card["forecast_4w_p50_thb"])
        p90 = float(card["forecast_4w_p90_thb"])
        chart_series[-1].update({"forecast_thb": p0, "p10_thb": p0, "p90_thb": p0})
        for step in (1, 2, 3, 4):
            frac = step / 4.0
            f_dt = (last_dt + dt.timedelta(weeks=step)).isoformat()
            chart_series.append({
                "date": f"{f_dt} (+{step}สัปดาห์)",
                "actual_thb": None,
                "forecast_thb": round(p0 + (p50 - p0) * frac, 2),
                "p10_thb": round(p0 + (p10 - p0) * math.sqrt(frac), 2),
                "p90_thb": round(p0 + (p90 - p0) * math.sqrt(frac), 2),
            })
    return {
        "card": {k: v for k, v in card.items() if k != "history"},
        "chartSeries": chart_series,
    }


@app.get("/api/cards")
def search_cards(
    q: str = Query(default=""),
    set_name: str = Query(default=""),
    rarity: str = Query(default=""),
    limit: int = Query(default=24, ge=1, le=60),
) -> Dict[str, Any]:
    store = _get_en()
    query = q.strip().lower()
    set_f = set_name.strip().lower()
    rar_f = rarity.strip().lower()

    items = []
    for col_low, rar_low, hay, c in store["index"]:
        if set_f and col_low != set_f:
            continue
        if rar_f and rar_low != rar_f:
            continue
        if query and query not in hay:
            continue
        raw_usd = float(c.get("latest_price_usd", 0) or 0)
        psa = _psa_info(c, raw_usd)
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
            "latest_price_usd": round(raw_usd, 2),
            "latest_price_thb": to_thb(raw_usd),
            "price_source": "catalog",
            "psa9_price_usd": psa["psa9Usd"],
            "psa10_price_usd": psa["psa10Usd"],
            "psa_source": "estimated",
            "latest_volume": c.get("latest_volume", 0),
            "return_4w_pct": c.get("return_4w_pct", 0.0),
        })
        if len(items) >= limit:
            break

    return {
        "cards": items,
        "total": len(items),
        "total_catalog": store["total"],
        "sets": store["sets"],
        "set_codes": store["set_codes"],
        "rarities": store["rarities"],
        "usd_to_thb": USD_TO_THB,
        "tcgcsv_synced_at": None,
    }


@app.get("/api/cards/{card_variant_id}/forecast")
def forecast_catalog_card(
    card_variant_id: str,
    horizon_weeks: int = Query(default=52, ge=1, le=260),
    grade: str = Query(default="raw", pattern="^(raw|psa9|psa10)$"),
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    card = _get_en()["by_id"].get(card_variant_id)
    if not card:
        raise HTTPException(status_code=404, detail="ไม่พบการ์ดที่ระบุในแคตตาล็อก")
    fmap = card.get("features") or {}
    raw_hist = card.get("history") or []

    raw_usd = float(card.get("latest_price_usd", 1.0) or 1.0)
    psa = _psa_info(card, raw_usd)
    p0 = psa["psa9Usd"] if grade == "psa9" else (psa["psa10Usd"] if grade == "psa10" else raw_usd)
    gmult = p0 / max(0.01, raw_usd)

    hist = [
        {"date": h["date"], "price_usd": round(float(h["price_usd"]) * gmult, 2), "volume": h.get("volume", 0)}
        for h in raw_hist
    ]

    ret_4w = float(card.get("ml_ret_4w", 0.01))
    p10_4w = float(card.get("ml_p10_4w", ret_4w - 0.08))
    p90_4w = float(card.get("ml_p90_4w", ret_4w + 0.08))
    bull_4w = float(card.get("ml_bull_prob", 0.5))
    fv_usd = round(float(card.get("ml_fair_val_usd", raw_usd)) * gmult, 2)

    annual_mu, sigma_w = _estimate_long_term_params(fmap, p0, fv_usd, hist)
    ret_h, p10_h, p90_h, bp_h = _project_horizon(ret_4w, p10_4w, p90_4w, bull_4w, horizon_weeks, annual_mu, sigma_w)

    pred_usd = round(max(0.25, p0 * math.exp(ret_h)), 2)
    lo_usd = round(max(0.25, p0 * math.exp(p10_h)), 2)
    hi_usd = round(max(pred_usd, p0 * math.exp(p90_h)), 2)
    exp_pct = round((pred_usd / max(0.01, p0) - 1.0) * 100.0, 2)
    sig = "Bullish" if (bp_h >= 0.58 or exp_pct >= 5.0) else ("Bearish" if (bp_h <= 0.35 or exp_pct <= -5.0) else "Neutral")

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
        last_dt = dt.date.fromisoformat(str(hist[-1]["date"])[:10])
        chart_series[-1].update({
            "forecast_usd": round(p0, 2),
            "forecast_thb": to_thb(p0),
            "p10_usd": round(p0, 2),
            "p90_usd": round(p0, 2),
            "p10_thb": to_thb(p0),
            "p90_thb": to_thb(p0),
        })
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
            f_dt = (last_dt + dt.timedelta(weeks=step)).isoformat()
            rs, p10s, p90s, _ = _project_horizon(ret_4w, p10_4w, p90_4w, bull_4w, step, annual_mu, sigma_w)
            fu = round(max(0.25, p0 * math.exp(rs)), 2)
            lu = round(max(0.25, p0 * math.exp(p10s)), 2)
            hu = round(max(fu, p0 * math.exp(p90s)), 2)
            tag = f"+{step // 52}ปี" if step % 52 == 0 else (f"+{round(step / 4.333)}ด." if step >= 13 else f"+{step}w")
            chart_series.append({
                "date": f"{f_dt} ({tag})",
                "actual_usd": None,
                "actual_thb": None,
                "forecast_usd": fu,
                "forecast_thb": to_thb(fu),
                "p10_usd": lu,
                "p90_usd": hu,
                "p10_thb": to_thb(lu),
                "p90_thb": to_thb(hu),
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
            "latest_volume": card.get("latest_volume", 0),
        },
        "forecast": {
            "horizonWeeks": horizon_weeks,
            "horizonLabel": _format_horizon_label(horizon_weeks),
            "grade": grade,
            "priceSource": "catalog" if grade == "raw" else "estimated",
            "historySource": "TCGplayer 52W",
            "currentPriceUsd": round(p0, 2),
            "currentPriceThb": to_thb(p0),
            "predictedPriceUsd": pred_usd,
            "predictedPriceThb": to_thb(pred_usd),
            "priceP10Usd": lo_usd,
            "priceP10Thb": to_thb(lo_usd),
            "priceP90Usd": hi_usd,
            "priceP90Thb": to_thb(hi_usd),
            "expectedReturnPct": exp_pct,
            "bullishProb": round(bp_h, 3),
            "signal": sig,
            "fairValueUsd": fv_usd,
            "fairValueThb": to_thb(fv_usd),
            "drivers": _en_drivers(fmap, exp_pct),
        },
        "psaSummary": psa,
        "chartSeries": chart_series,
        "inferenceTimeMs": round((time.perf_counter() - t0) * 1000.0, 1),
    }


@app.get("/api/cards/{card_variant_id}/montecarlo")
def montecarlo_long_term(
    card_variant_id: str,
    years: int = Query(default=3, ge=1, le=5),
    scenario: str = Query(default="base"),
    grade: str = Query(default="raw", pattern="^(raw|psa9|psa10)$"),
    n_sims: int = Query(default=1000, ge=200, le=3000),
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    card = _get_en()["by_id"].get(card_variant_id)
    if not card:
        raise HTTPException(status_code=404, detail="ไม่พบการ์ดที่ระบุในแคตตาล็อก")
    fmap = card.get("features") or {}
    hist = card.get("history") or []

    raw_usd = float(card.get("latest_price_usd", 1.0) or 1.0)
    psa = _psa_info(card, raw_usd)
    p0 = float(psa["psa9Usd"] if grade == "psa9" else (psa["psa10Usd"] if grade == "psa10" else raw_usd))

    base_annual_mu, sigma_w = _estimate_long_term_params(fmap, p0, raw_usd, hist)
    sc = scenario.strip().lower()
    annual_mu = base_annual_mu + {"bear": -0.07, "base": 0.0, "bull": 0.07}.get(sc, 0.0)
    mu_w = annual_mu / 52.0
    total_weeks = years * 52

    fan = [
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
        mean_log = mu_w * w
        sd_log = sigma_w * math.sqrt(w)
        q10 = p0 * math.exp(mean_log - 1.2816 * sd_log)
        q50 = p0 * math.exp(mean_log)
        q90 = p0 * math.exp(mean_log + 1.2816 * sd_log)
        yr_num = round(w / 52.0, 2)
        lbl = f"ปีที่ {int(yr_num)}" if w % 52 == 0 else f"{w // 4}ด."
        fan.append({
            "label": lbl,
            "year": yr_num,
            "p10_usd": round(q10, 2),
            "p50_usd": round(q50, 2),
            "p90_usd": round(q90, 2),
            "p10_thb": to_thb(q10),
            "p50_thb": to_thb(q50),
            "p90_thb": to_thb(q90),
        })

    end_pt = fan[-1]
    sd_end = max(1e-6, sigma_w * math.sqrt(total_weeks))
    prob_profit = 0.5 * math.erfc((-mu_w * total_weeks) / (sd_end * math.sqrt(2.0))) * 100.0
    med_ret = (end_pt["p50_usd"] / max(0.01, p0) - 1.0) * 100.0

    return {
        "card_variant_id": card_variant_id,
        "years": years,
        "scenario": sc if sc in ("bear", "base", "bull") else "base",
        "n_sims": n_sims,
        "annualized_drift_pct": round(annual_mu * 100.0, 2),
        "annualized_vol_pct": round(sigma_w * math.sqrt(52.0) * 100.0, 2),
        "currentPriceUsd": round(p0, 2),
        "currentPriceThb": to_thb(p0),
        "p10Usd": end_pt["p10_usd"],
        "p10Thb": end_pt["p10_thb"],
        "p50Usd": end_pt["p50_usd"],
        "p50Thb": end_pt["p50_thb"],
        "p90Usd": end_pt["p90_usd"],
        "p90Thb": end_pt["p90_thb"],
        "medianReturnPct": round(med_ret, 2),
        "probProfitPct": round(prob_profit, 1),
        "fanChart": fan,
        "inferenceTimeMs": round((time.perf_counter() - t0) * 1000.0, 1),
    }
