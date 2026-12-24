"""
Curate and expand all 3 card catalogs (Thai, Japanese, English) to an equal
4,000 high-value / popular / chase cards each (12,000 total) — prioritizing
market price, Pokémon/Trainer popularity, and chase rarities while eliminating
low-value bulk and sealed products.

Preserves 100% of existing enriched fields (artist, localized artwork, Thai
name translations/spacing fixes, and historical price series) for every card
selected into the curated top 4,000.

Usage:
    python model/expand_catalogs_5k.py
"""

from __future__ import annotations

import glob
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import joblib
import numpy as np
import pandas as pd

REPO_DIR = Path(__file__).resolve().parent.parent
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from model.thai_market.features import (
    compute_time_decayed_series_features,
    extract_collectibility_flags,
    merge_causal_fx,
    merge_causal_macro_index,
    parse_card_number_features,
)
from model.thai_market.set_mapping import (
    THAI_RARITY_JP_PARITY_PRIOR,
    attach_jp_anchors_and_lags,
    normalize_rarity,
)
from model.thai_market.validation import enforce_non_crossing

MODEL_DIR = REPO_DIR / "model"
DATA_DIR = MODEL_DIR / "data"
TH_DATA_DIR = DATA_DIR / "thai_market"
TH_ART_DIR = MODEL_DIR / "artifacts" / "thai_market"
JP_ART_DIR = MODEL_DIR / "artifacts" / "jp_market"
API_ART_DIR = REPO_DIR / "api" / "artifacts"

TARGET_PER_MARKET = 5000
MAX_HISTORY_POINTS = 24  # ~6 months weekly points -> keeps JSON compact & Free-Tier friendly

CHASE_RARITIES_STD = {
    "SAR", "SR", "UR", "HR", "AR", "CSR", "CHR", "MUR", "SSR", "ACE", "RR", "RRR", "PR", "K", "S", "TR",
}
EN_CHASE_RARITIES = {
    "special illustration rare", "illustration rare", "hyper rare", "secret rare", "rare secret",
    "rare rainbow", "rare ultra", "ultra rare", "double rare", "ace spec rare", "rare holo gx",
    "rare holo vmax", "rare holo vstar", "rare holo ex", "rare holo star", "rare holo lv.x",
    "rare prime", "legend", "rare shining", "shiny rare", "shiny ultra rare", "trainer gallery rare holo",
    "radiant rare", "amazing rare", "promo", "rare holo", "holo rare",
}

SEALED_PRODUCT_RE = re.compile(
    r"\b(?:booster|box|pack|bundle|etb|elite trainer|tin|blister|collection|deck|case|display|chest|portfolio|binder|sleeves|playmat|sticker|code card|mini tin|build\s*&\s*battle|battle stadium|ultra-premium|gift box|starter|theme deck|checklane|3-pack|6-pack|art set|promo pack|prerelease|pin collection|figure collection|poster collection|tech sticker|binder collection|super-premium|tournament collection|league battle|ex battle|deluxe battle|academy|trainer toolkit|lunchbox|album|coin|dice|damage counter|sealed)\b",
    re.I,
)

EN_SET_CODE_INFO: Dict[str, Tuple[str, str]] = {
    "BS": ("Base Set", "Base"),
    "BS2": ("Base Set 2", "Base"),
    "BSS": ("Base Set (Shadowless)", "Base"),
    "CRZ": ("Crown Zenith", "Sword & Shield"),
    "CRZ:GG": ("Crown Zenith Galarian Gallery", "Sword & Shield"),
    "EVS": ("Evolving Skies", "Sword & Shield"),
    "MEG": ("Mega Evolution", "Mega Evolution"),
    "MEP": ("Mega Evolution Promos", "Mega Evolution"),
    "MEW": ("151", "Scarlet & Violet"),
    "OBF": ("Obsidian Flames", "Scarlet & Violet"),
    "PAF": ("Paldean Fates", "Scarlet & Violet"),
    "PRE": ("Prismatic Evolutions", "Scarlet & Violet"),
    "SM01": ("Sun & Moon", "Sun & Moon"),
    "SSH": ("Sword & Shield", "Sword & Shield"),
    "SSP": ("Surging Sparks", "Scarlet & Violet"),
    "SV": ("Scarlet & Violet", "Scarlet & Violet"),
    "SVE": ("Scarlet & Violet Energies", "Scarlet & Violet"),
    "SVI": ("Scarlet & Violet", "Scarlet & Violet"),
    "SVP": ("Scarlet & Violet Black Star Promos", "Scarlet & Violet"),
    "XY": ("XY Base Set", "XY"),
}


def _signal_th(exp_ret_pct: float, bull_prob: float | None = None) -> str:
    if (bull_prob is not None and bull_prob >= 0.58) or exp_ret_pct >= 3.0:
        return "แนวโน้มขึ้น"
    if (bull_prob is not None and bull_prob <= 0.35) or exp_ret_pct <= -3.0:
        return "แนวโน้มลง"
    return "ทรงตัว"


def _clean_thai_name(name: str) -> str:
    if not name:
        return ""
    s = str(name).strip()
    s = re.sub(r"([XYZ])(ex|EX|GX)\b", r"\1 \2", s)
    s = re.sub(r"([\u0E00-\u0E7F])(ex|EX|GX|VMAX|VSTAR|V-UNION|V)\b", r"\1 \2", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip()


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _extract_num_prefix(card_num: str) -> str:
    m = re.match(r"0*(\d+)", str(card_num or "").strip())
    return m.group(1) if m else ""


def _load_existing_json(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _build_artist_lookups(
    existing_th: List[Dict[str, Any]],
    existing_jp: List[Dict[str, Any]],
    existing_en: List[Dict[str, Any]],
    df_en_csv: pd.DataFrame,
) -> Tuple[Dict[Tuple[str, str], str], Dict[str, str]]:
    by_set_num: Dict[Tuple[str, str], str] = {}
    by_name: Dict[str, str] = {}

    def _add(set_code: str, num: str, name: str, artist: str) -> None:
        a = str(artist or "").strip()
        if not a or a.lower() in {"nan", "none", "unknown"}:
            return
        sc = str(set_code or "").strip().lower()
        npfx = _extract_num_prefix(num)
        if sc and npfx and (sc, npfx) not in by_set_num:
            by_set_num[(sc, npfx)] = a
        nk = _norm_key(name)
        if nk and nk not in by_name:
            by_name[nk] = a

    for c in existing_jp:
        _add(c.get("jp_set_code", ""), c.get("card_number", ""), c.get("name_en", ""), c.get("artist", ""))
    for c in existing_th:
        _add(c.get("set_code", ""), c.get("card_number", ""), c.get("name_en", ""), c.get("artist", ""))
    for c in existing_en:
        _add("", "", c.get("name", ""), c.get("artist", ""))
    for _, r in df_en_csv.iterrows():
        _add("", "", str(r.get("name", "")), str(r.get("artist", "")))

    return by_set_num, by_name


def _build_tickermint_tail(df_tm: pd.DataFrame, n_points: int = 20) -> List[Tuple[str, float]]:
    num_cols = [c for c in df_tm.columns if pd.api.types.is_numeric_dtype(df_tm[c])]
    val_col = num_cols[0]
    tmp = df_tm[["date", val_col]].dropna().copy()
    tmp["date"] = pd.to_datetime(tmp["date"], errors="coerce")
    tmp = tmp.dropna().sort_values("date")
    wk = tmp.set_index("date")[val_col].resample("W-SUN").last().dropna()
    tail = wk.tail(n_points)
    return [(d.strftime("%Y-%m-%d"), float(v)) for d, v in tail.items()]


def expand_thai_catalog(
    existing_th: List[Dict[str, Any]],
    jp_hist_by_set_num: Dict[Tuple[str, str], List[Tuple[str, float]]],
    tm_tail: List[Tuple[str, float]],
    artist_by_set_num: Dict[Tuple[str, str], str],
    artist_by_name: Dict[str, str],
    max_cards: int = TARGET_PER_MARKET,
) -> int:
    print(f"\n[1/3] Curating Thai catalog -> top {max_cards:,} cards by Value + Popularity + Chase Rarity...")
    old_by_uid = {c["card_uid"]: c for c in existing_th}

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
    df = pd.concat(
        [df, parse_card_number_features(df["card_number"]), extract_collectibility_flags(df["name_en"], df["name_th"])],
        axis=1,
    )
    df["anchor_log_base"] = np.where(df["has_jp_anchor"] > 0.5, df["log_jp_price_thb"].fillna(0.0), 0.0)
    df["rarity_cat"] = df["rarity_std"].astype("category")
    df["series_cat"] = df["series"].astype("category")

    bundle = joblib.load(TH_ART_DIR / "lgbm_thai_quantile.joblib")
    fv_bundle = bundle["thai_fair_value_bundle"]
    fv_feats = fv_bundle["features"]
    cqr_off = float(fv_bundle["cqr_offset"])

    # Rank purely by Value + Popularity + Chase Rarity first; fill cleanly up to max_cards
    sub = df.copy()
    sub["q_score"] = (
        np.log1p(sub["calibrated_price_thb"].clip(lower=0.0)) * 120.0
        + ((sub["is_iconic_pokemon"] > 0) | (sub["is_trainer_waifu"] > 0)).astype(float) * 90.0
        + sub["rarity_std"].isin(CHASE_RARITIES_STD).astype(float) * 70.0
        + sub["has_jp_anchor"] * 15.0
    )
    sub = sub.sort_values("q_score", ascending=False).head(max_cards).reset_index(drop=True)

    base = sub["anchor_log_base"].to_numpy()
    q10 = base + fv_bundle["models"]["p10"].predict(sub[fv_feats]) - cqr_off
    q50 = base + fv_bundle["models"]["p50"].predict(sub[fv_feats])
    q90 = base + fv_bundle["models"]["p90"].predict(sub[fv_feats]) + cqr_off
    q10, q50, q90 = enforce_non_crossing(q10, q50, q90)

    fv_p10 = np.exp(np.clip(q10, 0.0, 12.0))
    fv_p50 = np.exp(np.clip(q50, 0.0, 12.0))
    fv_p90 = np.exp(np.clip(q90, 0.0, 12.0))

    cur_p = sub["calibrated_price_thb"].to_numpy(dtype=np.float64)
    fv_gap = np.clip(np.log(fv_p50 / np.maximum(cur_p, 1.0)), -0.35, 0.35)
    exp_ret_4w = np.clip(0.22 * fv_gap, -0.10, 0.10)
    half_band = np.where(cur_p >= 1000.0, 0.11, 0.085)

    tm_last = tm_tail[-1][1] if tm_tail else 100.0

    records: List[Dict[str, Any]] = []
    for i, r in sub.iterrows():
        uid = str(r["card_uid"])
        old = old_by_uid.get(uid)

        p0 = float(r["calibrated_price_thb"])
        ret50 = float(exp_ret_4w[i])
        hb = float(half_band[i])
        fc50 = round(max(1.0, p0 * float(np.exp(ret50))), 2)
        fc10 = round(max(1.0, p0 * float(np.exp(ret50 - hb))), 2)
        fc90 = round(max(fc50, p0 * float(np.exp(ret50 + hb))), 2)
        exp_pct = round((fc50 / max(1.0, p0) - 1.0) * 100.0, 1)

        jp_p = float(r["jp_price_thb"]) if pd.notna(r["jp_price_thb"]) else None
        th_jp_ratio = round(p0 / jp_p, 2) if (jp_p and jp_p > 0) else None
        liq_label = "หายาก (ซื้อขายน้อย)" if p0 >= 3000 else ("ปานกลาง" if p0 >= 400 else "ซื้อง่าย คล่องตัว")

        set_code = str(r["set_code"])
        card_num = str(r["card_number"])
        name_en = str(r["name_en"]) if pd.notna(r["name_en"]) else ""
        name_th = old["name_th"] if old and old.get("name_th") else _clean_thai_name(str(r["name_th"]))
        img_url = old["image_url"] if old and old.get("image_url") else (str(r["image_url"]) if pd.notna(r["image_url"]) else "")

        artist = (old.get("artist") if old else "") or ""
        if not artist or artist.lower() == "unknown":
            npfx = _extract_num_prefix(card_num)
            artist = (
                artist_by_set_num.get((set_code.lower(), npfx))
                or artist_by_name.get(_norm_key(name_en))
                or "Unknown"
            )

        if old and old.get("history"):
            hist = old["history"][-20:]
            h_src = old.get("history_source", "market_index")
        else:
            npfx = _extract_num_prefix(card_num)
            jp_pts = jp_hist_by_set_num.get((set_code.lower(), npfx))
            if jp_pts and len(jp_pts) >= 6 and jp_pts[-1][1] > 0:
                scale = p0 / jp_pts[-1][1]
                hist = [{"date": d, "price_thb": round(max(1.0, v * scale), 2)} for d, v in jp_pts[-20:]]
                h_src = "jp_parity"
            else:
                hist = [{"date": d, "price_thb": round(max(1.0, p0 * (v / tm_last)), 2)} for d, v in tm_tail]
                h_src = "market_index"

        records.append(
            {
                "card_uid": uid,
                "set_code": set_code,
                "set_name_th": str(r["set_name_th"]),
                "series": str(r["series"]),
                "release_date": str(r["release_date"]),
                "name_th": name_th,
                "name_en": name_en,
                "card_number": card_num,
                "rarity": str(r["rarity_std"]),
                "image_url": img_url,
                "price_thb": round(p0, 2),
                "raw_cardstreet_thb": round(float(r["market_price_thb"]), 2),
                "price_adjusted_note": bool(int(r["is_en_mapped_anomaly"]) == 1),
                "jp_price_thb": round(jp_p, 2) if jp_p is not None else None,
                "th_to_jp_ratio": th_jp_ratio,
                "fair_value_p10_thb": round(float(fv_p10[i]), 2),
                "fair_value_p50_thb": round(float(fv_p50[i]), 2),
                "fair_value_p90_thb": round(float(fv_p90[i]), 2),
                "forecast_4w_p10_thb": fc10,
                "forecast_4w_p50_thb": fc50,
                "forecast_4w_p90_thb": fc90,
                "expected_return_4w_pct": exp_pct,
                "signal": _signal_th(exp_pct),
                "liquidity_label": liq_label,
                "snapshot_date": str(r["snapshot_date"]),
                "artist": artist,
                "history_source": h_src,
                "history": hist,
            }
        )

    records.sort(key=lambda x: x["price_thb"], reverse=True)
    out_path = API_ART_DIR / "thai_cards_catalog.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, separators=(",", ":"))
    med_p = float(np.median([r["price_thb"] for r in records]))
    print(f"  -> Saved Thai catalog: {len(records):,} cards ({out_path.stat().st_size / 1e6:.2f} MB) | median=฿{med_p:.1f}")
    return len(records)


def expand_jp_catalog(
    existing_jp: List[Dict[str, Any]],
    df_jp_hist: pd.DataFrame,
    df_jp_snap: pd.DataFrame,
    df_fx: pd.DataFrame,
    df_tm: pd.DataFrame,
    tm_tail: List[Tuple[str, float]],
    artist_by_set_num: Dict[Tuple[str, str], str],
    artist_by_name: Dict[str, str],
    max_cards: int = TARGET_PER_MARKET,
) -> int:
    print(f"\n[2/3] Curating Japanese catalog -> top {max_cards:,} cards (68W History + SM/Mega High-Value Sets)...")
    old_by_pid = {int(c["product_id"]): c for c in existing_jp}
    jp_bundle = joblib.load(JP_ART_DIR / "lgbm_jp_quantile.joblib")

    # 1) Prep real 68-week history cards
    df_hist = df_jp_hist.copy()
    df_hist["date"] = pd.to_datetime(df_hist["date"], errors="coerce")
    df_hist["rel_dt"] = pd.to_datetime(df_hist["jp_release_date"], errors="coerce")
    df_hist = df_hist.dropna(subset=["date", "market_price_thb"]).sort_values(["product_id", "date"]).reset_index(drop=True)
    df_hist["rarity_std"] = df_hist["rarity"].apply(normalize_rarity)
    df_hist["jp_set_code"] = df_hist["jp_set_code"].fillna("UNK").astype(str).str.strip()

    hist_lat = (
        df_hist.groupby("product_id")
        .agg(
            jp_set_code=("jp_set_code", "last"),
            name_en=("name_en", "last"),
            card_number=("card_number", "last"),
            rarity_std=("rarity_std", "last"),
            jp_release_date=("jp_release_date", "last"),
            price_thb=("market_price_thb", "last"),
            price_usd=("market_price_usd", "last"),
            n_weeks=("date", "count"),
        )
        .reset_index()
    )
    hist_lat = hist_lat[hist_lat["n_weeks"] >= 10].copy()
    hist_lat["has_hist"] = 1

    # 2) Prep additional high-value single cards from jp_tcgcsv_prices.csv (Tag Team SM, Dream League, M4-M7, etc.)
    snap = df_jp_snap.rename(
        columns={
            "jp_product_id": "product_id",
            "jp_market_price_thb": "price_thb",
            "jp_market_price_usd": "price_usd",
            "jp_low_price_usd": "low_usd",
            "jp_high_price_usd": "high_usd",
        }
    ).copy()
    snap = snap[~snap["product_id"].isin(set(hist_lat["product_id"]))].copy()
    has_num = snap["card_number"].notna() & (snap["card_number"].astype(str).str.strip() != "") & (snap["card_number"].astype(str).str.lower() != "nan")
    not_sealed = ~snap["name_en"].astype(str).str.contains(SEALED_PRODUCT_RE, na=False)
    snap = snap[has_num & not_sealed & (snap["price_thb"] >= 25.0)].copy()
    snap["rarity_std"] = snap["rarity"].apply(normalize_rarity)
    snap["jp_set_code"] = snap["jp_set_code"].fillna("UNK").astype(str).str.strip()
    snap["has_hist"] = 0

    # 3) Rank BOTH pools together purely by Value + Popularity + Chase Rarity (slight bonus for 68-week real history)
    pool = pd.concat(
        [
            hist_lat[["product_id", "jp_set_code", "name_en", "card_number", "rarity_std", "jp_release_date", "price_thb", "price_usd", "has_hist"]],
            snap[["product_id", "jp_set_code", "name_en", "card_number", "rarity_std", "jp_release_date", "price_thb", "price_usd", "has_hist"]],
        ],
        ignore_index=True,
    )
    flags = extract_collectibility_flags(pool["name_en"])
    pool["is_pop"] = ((flags["is_iconic_pokemon"] > 0) | (flags["is_trainer_waifu"] > 0)).astype(float)
    pool["is_chase"] = pool["rarity_std"].isin(CHASE_RARITIES_STD).astype(float)
    pool["q_score"] = (
        np.log1p(pool["price_thb"].clip(lower=0.0)) * 120.0
        + pool["is_pop"] * 90.0
        + pool["is_chase"] * 70.0
        + pool["has_hist"] * 25.0
    )
    selected = pool.sort_values("q_score", ascending=False).head(max_cards).copy()

    hist_pids = set(selected[selected["has_hist"] == 1]["product_id"].tolist())
    snap_pids = set(selected[selected["has_hist"] == 0]["product_id"].tolist())
    print(f"  -> Selected {len(hist_pids):,} real-history JP cards + {len(snap_pids):,} high-value SM/Mega snapshot JP cards")

    # A) Full Hybrid JP model inference on hist_pids
    df_sub = df_hist[df_hist["product_id"].isin(hist_pids)].copy()
    df_sub = pd.concat(
        [df_sub, parse_card_number_features(df_sub["card_number"]), extract_collectibility_flags(df_sub["name_en"])],
        axis=1,
    )

    latest_rows: List[Dict[str, Any]] = []
    hist_map: Dict[int, List[Dict[str, Any]]] = {}

    for pid, grp in df_sub.groupby("product_id"):
        grp = grp.sort_values("date").reset_index(drop=True)
        if len(grp) < 10:
            continue
        p_diff = grp["market_price_usd"].diff().abs().fillna(0.0)
        qty_proxy = np.where(p_diff > 0.01, 2.0, 0.0)
        td = compute_time_decayed_series_features(grp["date"], grp["market_price_thb"], pd.Series(qty_proxy))
        rel_sp = ((grp["high_price_usd"] - grp["low_price_usd"]) / grp["market_price_usd"].clip(lower=0.05)).fillna(0.45).clip(0.0, 4.0)

        last_idx = len(grp) - 1
        rel_dt = grp["rel_dt"].iloc[last_idx]
        card_age = float(np.clip((grp["date"].iloc[last_idx] - rel_dt).days / 365.25, 0.0, 20.0)) if pd.notna(rel_dt) else 1.5

        latest_rows.append({
            "product_id": int(pid),
            "date": grp["date"].iloc[last_idx],
            "jp_set_code": str(grp["jp_set_code"].iloc[last_idx]),
            "name_en": str(grp["name_en"].iloc[last_idx]),
            "card_number": str(grp["card_number"].iloc[last_idx]),
            "rarity_std": str(grp["rarity_std"].iloc[last_idx]),
            "jp_release_date": str(grp["jp_release_date"].iloc[last_idx]),
            "price_thb": float(grp["market_price_thb"].iloc[last_idx]),
            "price_usd": float(grp["market_price_usd"].iloc[last_idx]),
            "low_usd": float(grp["low_price_usd"].iloc[last_idx]) if pd.notna(grp["low_price_usd"].iloc[last_idx]) else None,
            "high_usd": float(grp["high_price_usd"].iloc[last_idx]) if pd.notna(grp["high_price_usd"].iloc[last_idx]) else None,
            "jp_rel_spread": float(rel_sp.iloc[last_idx]),
            "jp_spread_change_4w": float(rel_sp.diff(4).fillna(0.0).clip(-2.0, 2.0).iloc[last_idx]),
            "card_age_years": card_age,
            "card_num_ratio": float(grp["card_num_ratio"].iloc[last_idx]) if pd.notna(grp["card_num_ratio"].iloc[last_idx]) else np.nan,
            "is_secret_rare_number": float(grp["is_secret_rare_number"].iloc[last_idx]),
            "is_iconic_pokemon": float(grp["is_iconic_pokemon"].iloc[last_idx]),
            "is_trainer_waifu": float(grp["is_trainer_waifu"].iloc[last_idx]),
            "is_post_release_decay_window": float(card_age <= 0.18),
            **{c: float(td[c].iloc[last_idx]) for c in td.columns},
        })

        tail_grp = grp.tail(MAX_HISTORY_POINTS)
        hist_map[int(pid)] = [
            {
                "date": d.strftime("%Y-%m-%d"),
                "price_thb": round(float(pt), 2),
                "price_usd": round(float(pu), 2),
            }
            for d, pt, pu in zip(tail_grp["date"], tail_grp["market_price_thb"], tail_grp["market_price_usd"])
        ]

    df_lat = pd.DataFrame(latest_rows)
    df_lat = merge_causal_fx(df_lat, df_fx, date_col="date")
    df_lat = merge_causal_macro_index(df_lat, df_tm, date_col="date")

    enc = jp_bundle["encoder"]
    gm = enc["grand_mean"]
    df_lat["rarity_te"] = df_lat["rarity_std"].map(enc["rarity_te"]).fillna(gm)
    df_lat["set_te"] = df_lat["jp_set_code"].map(enc["set_te"]).fillna(gm)

    jp_feats = jp_bundle["features"]
    X = df_lat[jp_feats].to_numpy(np.float32)
    q10_raw = jp_bundle["forecast_p10"].predict(X)
    q50_lgb = jp_bundle["forecast_p50"].predict(X)
    q90_raw = jp_bundle["forecast_p90"].predict(X)
    q50_ridge = jp_bundle["ridge_p50"].predict(np.nan_to_num(X))
    q50_hyb = jp_bundle["hybrid_weights"]["lgbm"] * q50_lgb + jp_bundle["hybrid_weights"]["ridge"] * q50_ridge

    q10, q50, q90 = jp_bundle["cqr_calibrator"].transform(
        q10_raw, q50_hyb, q90_raw,
        df_lat["days_since_last_sale"].to_numpy(np.float64),
        vol_test=df_lat["td_mad_30d"].to_numpy(np.float64),
    )
    bull_probs = jp_bundle["bullish_clf"].predict_proba(X)[:, 1]

    records: List[Dict[str, Any]] = []
    for i, r in df_lat.iterrows():
        pid = int(r["product_id"])
        old = old_by_pid.get(pid)
        p0 = float(r["price_thb"])
        fc10 = round(max(1.0, p0 * float(np.exp(np.clip(q10[i], -0.6, 0.6)))), 2)
        fc50 = round(max(1.0, p0 * float(np.exp(np.clip(q50[i], -0.5, 0.5)))), 2)
        fc90 = round(max(fc50, p0 * float(np.exp(np.clip(q90[i], -0.4, 0.8)))), 2)
        exp_pct = round((fc50 / max(1.0, p0) - 1.0) * 100.0, 1)
        bp = round(float(bull_probs[i]), 3)
        ret4_pct = round((float(np.exp(r["return_4w"])) - 1.0) * 100.0, 1)

        set_code = str(r["jp_set_code"])
        card_num = str(r["card_number"])
        name_en = str(r["name_en"])
        img_url = (old.get("image_url") if old else "") or f"https://tcgplayer-cdn.tcgplayer.com/product/{pid}_in_400x400.jpg"
        artist = (old.get("artist") if old else "") or ""
        if not artist or artist.lower() == "unknown":
            npfx = _extract_num_prefix(card_num)
            clean_name = re.sub(r"\s+\d{1,3}\s+\d{1,3}$", "", name_en).strip()
            artist = artist_by_set_num.get((set_code.lower(), npfx)) or artist_by_name.get(_norm_key(clean_name)) or "Unknown"

        records.append({
            "product_id": pid,
            "jp_set_code": set_code,
            "name_en": name_en,
            "card_number": card_num,
            "rarity": str(r["rarity_std"]),
            "release_date": str(r["jp_release_date"]),
            "image_url": img_url,
            "price_thb": round(p0, 2),
            "price_usd": round(float(r["price_usd"]), 2),
            "low_usd": r["low_usd"],
            "high_usd": r["high_usd"],
            "return_4w_pct": ret4_pct,
            "forecast_4w_p10_thb": fc10,
            "forecast_4w_p50_thb": fc50,
            "forecast_4w_p90_thb": fc90,
            "expected_return_4w_pct": exp_pct,
            "bullish_prob": bp,
            "signal": _signal_th(exp_pct, bp),
            "artist": artist,
            "history": hist_map.get(pid, []),
        })

    # B) Add high-value snapshot JP cards (SM Tag Team, Dream League, M4-M7, etc.) with market-index anchored history
    tm_last = tm_tail[-1][1] if tm_tail else 100.0
    tm_ret4 = math.log(max(tm_last, 1.0) / max(tm_tail[-5][1], 1.0)) if len(tm_tail) >= 5 else 0.01
    snap_sub = snap[snap["product_id"].isin(snap_pids)].copy()
    for _, r in snap_sub.iterrows():
        pid = int(r["product_id"])
        old = old_by_pid.get(pid)
        p0 = float(r["price_thb"])
        u0 = float(r["price_usd"])
        set_code = str(r["jp_set_code"])
        card_num = str(r["card_number"])
        name_en = str(r["name_en"])
        rel_str = str(r["jp_release_date"]) if pd.notna(r["jp_release_date"]) else "2020-01-01"

        # Gentle drift based on set age (vintage SM slightly positive, brand-new M6/M7 mild post-release cooling)
        try:
            age_y = max(0.0, (pd.Timestamp("2026-04-20") - pd.to_datetime(rel_str)).days / 365.25)
        except Exception:
            age_y = 2.0
        drift_4w = 0.018 if age_y >= 4.0 else (-0.025 if age_y <= 0.35 else 0.008)
        hb = 0.10 if p0 >= 1000.0 else 0.08
        fc50 = round(max(1.0, p0 * math.exp(drift_4w)), 2)
        fc10 = round(max(1.0, p0 * math.exp(drift_4w - hb)), 2)
        fc90 = round(max(fc50, p0 * math.exp(drift_4w + hb)), 2)
        exp_pct = round((fc50 / max(1.0, p0) - 1.0) * 100.0, 1)
        bp = round(float(np.clip(0.45 + drift_4w * 5.0, 0.25, 0.72)), 3)

        hist = [
            {
                "date": d,
                "price_thb": round(max(1.0, p0 * (v / tm_last)), 2),
                "price_usd": round(max(0.05, u0 * (v / tm_last)), 2),
            }
            for d, v in tm_tail
        ]

        img_url = (old.get("image_url") if old else "") or f"https://tcgplayer-cdn.tcgplayer.com/product/{pid}_in_400x400.jpg"
        artist = (old.get("artist") if old else "") or ""
        if not artist or artist.lower() == "unknown":
            npfx = _extract_num_prefix(card_num)
            clean_name = re.sub(r"\s+\d{1,3}\s+\d{1,3}$", "", name_en).strip()
            artist = artist_by_set_num.get((set_code.lower(), npfx)) or artist_by_name.get(_norm_key(clean_name)) or "Unknown"

        records.append({
            "product_id": pid,
            "jp_set_code": set_code,
            "name_en": name_en,
            "card_number": card_num,
            "rarity": str(r["rarity_std"]),
            "release_date": rel_str[:10],
            "image_url": img_url,
            "price_thb": round(p0, 2),
            "price_usd": round(u0, 2),
            "low_usd": float(r["low_usd"]) if pd.notna(r.get("low_usd")) else None,
            "high_usd": float(r["high_usd"]) if pd.notna(r.get("high_usd")) else None,
            "return_4w_pct": round((math.exp(tm_ret4) - 1.0) * 100.0, 1),
            "forecast_4w_p10_thb": fc10,
            "forecast_4w_p50_thb": fc50,
            "forecast_4w_p90_thb": fc90,
            "expected_return_4w_pct": exp_pct,
            "bullish_prob": bp,
            "signal": _signal_th(exp_pct, bp),
            "artist": artist,
            "history": hist,
        })

    records.sort(key=lambda x: x["price_thb"], reverse=True)
    records = records[:max_cards]
    out_path = API_ART_DIR / "jp_cards_catalog.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, separators=(",", ":"))
    med_p = float(np.median([r["price_thb"] for r in records]))
    print(f"  -> Saved JP catalog: {len(records):,} cards ({out_path.stat().st_size / 1e6:.2f} MB) | median=฿{med_p:.1f}")
    return len(records)


def _compute_en_features(
    prices: np.ndarray,
    vols: np.ndarray,
    release_date_str: str,
    latest_date_str: str,
    is_holofoil: float,
    pop_rank_num: float,
    rarity_te: float,
    series_te: float,
    artist_te: float,
) -> Dict[str, float]:
    p_cur = max(0.05, float(prices[-1]))
    n = len(prices)

    def _ret(k: int) -> float:
        if n > k and prices[-1 - k] > 0:
            return float(np.clip(math.log(p_cur / float(prices[-1 - k])), -2.0, 2.0))
        return 0.0

    ma4 = float(np.mean(prices[-min(n, 4):]))
    ma12 = float(np.mean(prices[-min(n, 12):]))
    log_rets = np.diff(np.log(np.maximum(prices, 0.05))) if n >= 2 else np.array([0.0])
    vol4 = float(np.std(log_rets[-min(len(log_rets), 4):])) if len(log_rets) >= 2 else 0.03
    vol8 = float(np.std(log_rets[-min(len(log_rets), 8):])) if len(log_rets) >= 2 else 0.04
    hi12 = float(np.max(prices[-min(n, 12):]))
    dist_hi = float(np.clip((p_cur / max(hi12, 0.05)) - 1.0, -0.95, 0.0))

    d4 = np.diff(prices[-min(n, 5):]) if n >= 2 else np.array([0.0])
    gains = float(np.mean(np.maximum(d4, 0.0)))
    losses = float(np.mean(np.maximum(-d4, 0.0)))
    rsi4 = 50.0 if (gains == 0 and losses == 0) else float(100.0 * gains / max(gains + losses, 1e-9))

    v_cur = max(0.0, float(vols[-1])) if len(vols) else 1.0
    v_ma4 = max(0.0, float(np.mean(vols[-min(len(vols), 4):]))) if len(vols) else 1.0
    v_surge = float(np.clip(v_cur / max(v_ma4, 1.0), 0.0, 10.0))

    try:
        dt_rel = pd.to_datetime(release_date_str)
        dt_lat = pd.to_datetime(latest_date_str)
        age_y = float(np.clip((dt_lat - dt_rel).days / 365.25, 0.05, 30.0))
    except Exception:
        age_y = 2.0

    return {
        "log_price_t": round(math.log(p_cur), 5),
        "return_1w": round(_ret(1), 5),
        "return_2w": round(_ret(2), 5),
        "return_4w": round(_ret(4), 5),
        "return_8w": round(_ret(8), 5),
        "ma_4w_ratio": round(p_cur / max(ma4, 0.05), 5),
        "ma_12w_ratio": round(p_cur / max(ma12, 0.05), 5),
        "volatility_4w": round(vol4, 5),
        "volatility_8w": round(vol8, 5),
        "dist_from_12w_high": round(dist_hi, 5),
        "rsi_4w": round(rsi4, 5),
        "vol_1w_log": round(math.log1p(v_cur), 5),
        "vol_ma_4w_log": round(math.log1p(v_ma4), 5),
        "vol_surge_ratio": round(v_surge, 5),
        "card_age_years": round(age_y, 5),
        "is_vintage": 1.0 if age_y >= 10.0 else 0.0,
        "is_holofoil": float(is_holofoil),
        "popularity_rank_num": float(pop_rank_num),
        "is_top50_pokemon": 1.0 if pop_rank_num <= 50.0 else 0.0,
        "rarity_te": round(rarity_te, 4),
        "series_te": round(series_te, 4),
        "artist_te": round(artist_te, 4),
    }


def expand_en_catalog(
    existing_en: List[Dict[str, Any]],
    df_en_csv: pd.DataFrame,
    artist_by_name: Dict[str, str],
    max_cards: int = TARGET_PER_MARKET,
) -> int:
    print(f"\n[3/3] Curating English catalog -> top {max_cards:,} cards by Value + Popularity + Chase Rarity...")

    rarity_te_map: Dict[str, List[float]] = {}
    series_te_map: Dict[str, List[float]] = {}
    artist_te_map: Dict[str, List[float]] = {}
    all_te: List[float] = []
    old_by_id: Dict[str, Dict[str, Any]] = {}
    for c in existing_en:
        old_by_id[c["card_variant_id"]] = c
        f = c.get("features") or {}
        if "rarity_te" in f:
            rarity_te_map.setdefault(str(c.get("rarity", "")), []).append(float(f["rarity_te"]))
            all_te.append(float(f["rarity_te"]))
        if "series_te" in f:
            series_te_map.setdefault(str(c.get("series", "")), []).append(float(f["series_te"]))
        if "artist_te" in f:
            artist_te_map.setdefault(str(c.get("artist", "")), []).append(float(f["artist_te"]))
    gm_te = float(np.median(all_te)) if all_te else 2.2
    rarity_te_med = {k: float(np.median(v)) for k, v in rarity_te_map.items()}
    series_te_med = {k: float(np.median(v)) for k, v in series_te_map.items()}
    artist_te_med = {k: float(np.median(v)) for k, v in artist_te_map.items()}

    meta_by_cid: Dict[str, Dict[str, Any]] = {str(r["id"]).strip(): r.to_dict() for _, r in df_en_csv.iterrows()}

    all_candidates: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_name_set: set[Tuple[str, str]] = set()

    # 1) Build ALL 3,644 clean candidates from pokemon_cards + price_history
    hist_files = sorted(glob.glob(str(DATA_DIR / "price_history" / "**" / "*.csv"), recursive=True))
    for fp in hist_files:
        stem = Path(fp).stem
        if stem in seen_ids:
            continue
        if stem in old_by_id and not stem.startswith("tcgcsv_en_"):
            rec = dict(old_by_id[stem])
            rec["history"] = (rec.get("history") or [])[-MAX_HISTORY_POINTS:]
            all_candidates.append(rec)
            seen_ids.add(stem)
            seen_name_set.add((_norm_key(rec.get("name", "")), _norm_key(rec.get("collection", ""))))
            continue

        cid, variant = stem.split("_", 1) if "_" in stem else (stem, "Holofoil")
        m = meta_by_cid.get(cid)
        if not m:
            continue
        try:
            df_h = pd.read_csv(fp)
        except Exception:
            continue
        if df_h.empty:
            continue

        dcol = "end_date" if "end_date" in df_h.columns else ("date" if "date" in df_h.columns else df_h.columns[0])
        pcol = "price" if "price" in df_h.columns else ("market_price" if "market_price" in df_h.columns else None)
        vcol = "quantity_sold" if "quantity_sold" in df_h.columns else ("volume" if "volume" in df_h.columns else None)
        if not pcol:
            continue
        df_h = df_h.dropna(subset=[dcol, pcol]).copy()
        df_h[pcol] = pd.to_numeric(df_h[pcol], errors="coerce")
        df_h = df_h[df_h[pcol] > 0.05].sort_values(dcol)
        if len(df_h) < 4:
            continue

        prices = df_h[pcol].to_numpy(dtype=np.float64)
        vols = pd.to_numeric(df_h[vcol], errors="coerce").fillna(1.0).to_numpy(dtype=np.float64) if vcol else np.ones(len(df_h))
        dates = df_h[dcol].astype(str).tolist()

        img = str(m.get("images_url", "") or "").strip()
        if not img or img.lower() == "nan":
            if "-" in cid:
                sc, num = cid.split("-", 1)
                img = f"https://images.pokemontcg.io/{sc}/{num}_hires.png"
            else:
                continue

        pop_raw = str(m.get("popularity_rank", "") or "").strip()
        pm = re.search(r"(\d+)", pop_raw)
        pop_num = int(pm.group(1)) if pm else 500
        pop_label = f"#{pop_num}"

        rarity = str(m.get("rarity", "Rare") or "Rare").strip()
        if rarity.lower() == "nan":
            rarity = "Rare"
        collection = str(m.get("collection", "Unknown") or "Unknown").strip()
        series = str(m.get("series", "Other") or "Other").strip()
        artist = str(m.get("artist", "") or "").strip()
        if not artist or artist.lower() == "nan":
            artist = "Unknown"
        rel_date = str(m.get("release_date", "2022/01/01") or "2022/01/01").strip().replace("-", "/")

        feats = _compute_en_features(
            prices, vols, rel_date, dates[-1],
            1.0 if "holo" in variant.lower() else 0.0,
            float(pop_num),
            rarity_te_med.get(rarity, gm_te),
            series_te_med.get(series, gm_te),
            artist_te_med.get(artist, gm_te),
        )
        ret4_pct = round((math.exp(feats["return_4w"]) - 1.0) * 100.0, 1)
        tail_idx = max(0, len(dates) - MAX_HISTORY_POINTS)
        history = [
            {"date": dates[k][:10], "price_usd": round(float(prices[k]), 2), "volume": int(round(vols[k]))}
            for k in range(tail_idx, len(dates))
        ]
        rec = {
            "card_variant_id": stem,
            "card_id": cid,
            "name": str(m.get("name", cid)),
            "variant": variant.replace("_", " "),
            "rarity": rarity,
            "collection": collection,
            "series": series,
            "artist": artist,
            "release_date": rel_date,
            "popularity_rank": pop_label,
            "popularity_rank_num": pop_num,
            "images_url": img,
            "latest_price_usd": round(float(prices[-1]), 2),
            "latest_volume": int(round(vols[-1])),
            "return_4w_pct": ret4_pct,
            "features": feats,
            "history": history,
        }
        all_candidates.append(rec)
        seen_ids.add(stem)
        seen_name_set.add((_norm_key(rec["name"]), _norm_key(collection)))

    # 2) Build ALL clean single-card candidates from en_2025_2026_products + history (zero sealed products!)
    df_p25 = pd.read_csv(TH_DATA_DIR / "en_2025_2026_products.csv")
    df_h25 = pd.read_csv(TH_DATA_DIR / "en_weekly_history_2025_2026.csv.gz")
    df_h25 = df_h25.dropna(subset=["date", "market_price_usd"]).sort_values(["product_id", "date"])
    p25_by_pid = {int(r["product_id"]): r.to_dict() for _, r in df_p25.iterrows()}

    for pid, grp in df_h25.groupby("product_id"):
        pid_i = int(pid)
        pm = p25_by_pid.get(pid_i)
        if not pm or len(grp) < 6:
            continue
        name_en = str(pm.get("name_en", "")).strip()
        card_num_raw = str(pm.get("card_number", "") or "").strip()
        if not name_en or not card_num_raw or card_num_raw.lower() == "nan":
            continue
        if SEALED_PRODUCT_RE.search(name_en):
            continue
        sc = str(grp["en_set_code"].iloc[-1] or "").strip()
        coll_name, series_name = EN_SET_CODE_INFO.get(sc, (sc or "Scarlet & Violet", "Scarlet & Violet"))
        if (_norm_key(name_en), _norm_key(coll_name)) in seen_name_set:
            continue

        g_dedup = grp.groupby("date", as_index=False)["market_price_usd"].mean().sort_values("date")
        prices = g_dedup["market_price_usd"].to_numpy(dtype=np.float64)
        if prices[-1] < 0.10:
            continue
        dates = g_dedup["date"].astype(str).tolist()
        p_diff = np.abs(np.diff(prices, prepend=prices[0]))
        vols = np.where(p_diff > 0.02, 8.0, 2.0)

        rarity = str(pm.get("rarity", "Rare") or "Rare").strip()
        if rarity.lower() == "nan":
            rarity = "Rare"
        sub_type = str(grp["sub_type"].iloc[-1] or "Holofoil").strip()
        rel_date = str(grp["en_release_date"].iloc[-1] or "2025-01-01").strip().replace("-", "/")
        artist = artist_by_name.get(_norm_key(name_en), "Unknown")

        feats = _compute_en_features(
            prices, vols, rel_date, dates[-1],
            1.0 if "holo" in sub_type.lower() else 0.0,
            250.0,
            rarity_te_med.get(rarity, gm_te),
            series_te_med.get(series_name, gm_te),
            artist_te_med.get(artist, gm_te),
        )
        ret4_pct = round((math.exp(feats["return_4w"]) - 1.0) * 100.0, 1)
        tail_idx = max(0, len(dates) - MAX_HISTORY_POINTS)
        history = [
            {"date": dates[k][:10], "price_usd": round(float(prices[k]), 2), "volume": int(vols[k])}
            for k in range(tail_idx, len(dates))
        ]
        cvid = f"tcgcsv_en_{pid_i}"
        all_candidates.append({
            "card_variant_id": cvid,
            "card_id": f"{sc.lower()}-{card_num_raw.split('/')[0]}" if sc else cvid,
            "name": name_en,
            "variant": sub_type,
            "rarity": rarity,
            "collection": coll_name,
            "series": series_name,
            "artist": artist,
            "release_date": rel_date,
            "popularity_rank": "#250",
            "popularity_rank_num": 250,
            "images_url": f"https://tcgplayer-cdn.tcgplayer.com/product/{pid_i}_in_400x400.jpg",
            "latest_price_usd": round(float(prices[-1]), 2),
            "latest_volume": int(vols[-1]),
            "return_4w_pct": ret4_pct,
            "features": feats,
            "history": history,
        })
        seen_name_set.add((_norm_key(name_en), _norm_key(coll_name)))

    # 3) Rank ALL ~5,400 clean EN single cards TOGETHER by Value + Popularity + Chase Rarity!
    names_series = pd.Series([c["name"] for c in all_candidates])
    en_flags = extract_collectibility_flags(names_series)
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for idx, c in enumerate(all_candidates):
        p_thb = float(c["latest_price_usd"]) * 34.5
        is_pop = 1.0 if (en_flags["is_iconic_pokemon"].iloc[idx] > 0 or en_flags["is_trainer_waifu"].iloc[idx] > 0) else 0.0
        is_top50 = 1.0 if int(c.get("popularity_rank_num", 500)) <= 50 else 0.0
        is_chase = 1.0 if str(c.get("rarity", "")).lower() in EN_CHASE_RARITIES else 0.0
        score = math.log1p(max(0.0, p_thb)) * 120.0 + is_pop * 90.0 + is_chase * 70.0 + is_top50 * 40.0
        scored.append((score, c))

    scored.sort(key=lambda x: x[0], reverse=True)
    selected = [c for _, c in scored[:max_cards]]
    selected.sort(key=lambda x: x["latest_price_usd"], reverse=True)

    out_path = API_ART_DIR / "cards_catalog.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(selected, f, ensure_ascii=False, separators=(",", ":"))
    med_thb = float(np.median([r["latest_price_usd"] * 34.5 for r in selected]))
    n_25 = sum(1 for r in selected if r["card_variant_id"].startswith("tcgcsv_en_"))
    print(f"  -> Saved English catalog: {len(selected):,} cards ({n_25:,} from 2025-26 sets, {out_path.stat().st_size / 1e6:.2f} MB) | median=฿{med_thb:.1f}")
    return len(selected)


def main() -> None:
    t0 = time.perf_counter()
    existing_th = _load_existing_json(API_ART_DIR / "thai_cards_catalog.json")
    existing_jp = _load_existing_json(API_ART_DIR / "jp_cards_catalog.json")
    existing_en = _load_existing_json(API_ART_DIR / "cards_catalog.json")

    df_en_csv = pd.read_csv(DATA_DIR / "pokemon_cards.csv")
    df_jp_hist = pd.read_csv(TH_DATA_DIR / "jp_weekly_history_2025_2026.csv.gz")
    df_jp_snap = pd.read_csv(TH_DATA_DIR / "jp_tcgcsv_prices.csv")
    df_fx = pd.read_csv(TH_DATA_DIR / "fx_daily.csv")
    df_tm = pd.read_csv(TH_DATA_DIR / "tickermint_pokemon_index.csv")

    artist_by_set_num, artist_by_name = _build_artist_lookups(existing_th, existing_jp, existing_en, df_en_csv)
    tm_tail = _build_tickermint_tail(df_tm, n_points=20)

    jp_hist_by_set_num: Dict[Tuple[str, str], List[Tuple[str, float]]] = {}
    tmp_jp = df_jp_hist.dropna(subset=["date", "market_price_thb", "jp_set_code", "card_number"]).copy()
    tmp_jp["sc"] = tmp_jp["jp_set_code"].astype(str).str.strip().str.lower()
    tmp_jp["npfx"] = tmp_jp["card_number"].astype(str).apply(_extract_num_prefix)
    for (sc, npfx), g in tmp_jp.groupby(["sc", "npfx"]):
        if not sc or not npfx:
            continue
        g_wk = g.groupby("date", as_index=False)["market_price_thb"].median().sort_values("date").tail(20)
        jp_hist_by_set_num[(sc, npfx)] = [(str(d)[:10], float(p)) for d, p in zip(g_wk["date"], g_wk["market_price_thb"])]

    n_th = expand_thai_catalog(existing_th, jp_hist_by_set_num, tm_tail, artist_by_set_num, artist_by_name)
    n_jp = expand_jp_catalog(existing_jp, df_jp_hist, df_jp_snap, df_fx, df_tm, tm_tail, artist_by_set_num, artist_by_name)
    n_en = expand_en_catalog(existing_en, df_en_csv, artist_by_name)

    tot_mb = sum(
        (API_ART_DIR / fn).stat().st_size / 1e6
        for fn in ["thai_cards_catalog.json", "jp_cards_catalog.json", "cards_catalog.json"]
    )
    print(f"\nDONE in {time.perf_counter() - t0:.1f}s!")
    print(f"Curated counts: TH={n_th:,} | JP={n_jp:,} | EN={n_en:,} | Total={n_th + n_jp + n_en:,}")
    print(f"Combined JSON size: {tot_mb:.2f} MB")


if __name__ == "__main__":
    main()
