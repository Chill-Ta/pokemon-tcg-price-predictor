"""
Canonical Set Mapping (JP <-> TH <-> EN), Release Lag Registry,
and EN-Mapping Anomaly Detection for Thai Pokémon TCG.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# Mapping Thai set codes -> JP counterpart set code(s)
# Includes combined Thai expansions (e.g. MA1 combines JP m1L + m1S; SV7s combines SV7 + SV7a).
TH_TO_JP_SET_MAP: Dict[str, List[str]] = {
    "ma1": ["m1l", "m1s"],
    "ma2": ["m2"],
    "ma3": ["m2a"],
    "ma4": ["m3", "m4"],
    "ma5": ["m5"],
    "ma6": ["m6a"],
    "ma7": ["m7"],
    "sv11s": ["sv11b", "sv11w"],
    "sv10s": ["sv10"],
    "sv9s": ["sv9", "sv9a"],
    "sv8a": ["sv8a"],
    "sv8s": ["sv8"],
    "sv7s": ["sv7", "sv7a"],
    "sv6": ["sv6", "sv6a"],
    "sv5a": ["sv5a"],
    "sv5s": ["sv5k", "sv5m"],
    "sv4a": ["sv4a"],
    "sv4s": ["sv4k", "sv4m"],
    "sv3a": ["sv3a"],
    "sv3": ["sv3"],
    "sv2a": ["sv2a"],
    "sv2p": ["sv2p"],
    "sv2d": ["sv2d"],
    "sv1a": ["sv1a"],
    "sv1s": ["sv1s"],
    "sv1v": ["sv1v"],
    "s12a": ["s12a"],
    "s12": ["s12"],
    "s11a": ["s11a"],
    "s11": ["s11"],
    "s10b": ["s10b"],
    "s10a": ["s10a"],
    "s10d": ["s10d"],
    "s10p": ["s10p"],
    "s9a": ["s9a"],
    "s9": ["s9"],
    "s8b": ["s8b"],
    "s8": ["s8"],
    "s7d": ["s7d"],
    "s7r": ["s7r"],
    "s6a": ["s6a"],
    "s6h": ["s6h"],
    "s6k": ["s6k"],
    "s5a": ["s5a"],
    "s5i": ["s5i"],
    "s5r": ["s5r"],
    # Sun & Moon Thai combined sets (AS1a-AS6b, Tag Team GX era)
    "as1a": ["sm1s", "sm1m", "sm1+", "sm2k", "sm2l", "sm2+"],
    "as1b": ["sm1s", "sm1m", "sm1+", "sm2k", "sm2l", "sm2+"],
    "as2a": ["sm3h", "sm3n", "sm3+", "sm4s", "sm4a", "sm4+"],
    "as2b": ["sm3h", "sm3n", "sm3+", "sm4s", "sm4a", "sm4+"],
    "as3a": ["sm5s", "sm5m", "sm5+", "sm6", "sm6a", "sm6b"],
    "as3b": ["sm5s", "sm5m", "sm5+", "sm6", "sm6a", "sm6b"],
    "as4a": ["sm7", "sm7a", "sm7b", "sm8", "sm8a", "sm8b"],
    "as4b": ["sm7", "sm7a", "sm7b", "sm8", "sm8a", "sm8b"],
    "as5a": ["sm9", "sm9a", "sm9b", "sm10", "sm10a", "sm10b"],
    "as5b": ["sm9", "sm9a", "sm9b", "sm10", "sm10a", "sm10b"],
    "as6a": ["sm11", "sm11a", "sm11b", "sm12", "sm12a"],
    "as6b": ["sm11", "sm11a", "sm11b", "sm12", "sm12a"],
}

# Empirically observed realistic Thai-to-JP parity ratios by rarity (from clean non-EN-biased comps)
THAI_RARITY_JP_PARITY_PRIOR: Dict[str, float] = {
    "SAR": 0.62,
    "HR": 0.72,
    "CSR": 0.75,
    "CHR": 0.75,
    "UR": 0.56,
    "SR": 0.53,
    "AR": 0.52,
    "MUR": 0.60,
    "RRR": 0.50,
    "RR": 0.45,
    "ACE": 0.50,
    "R": 0.40,
    "U": 0.35,
    "C": 0.35,
}

# Standardize rarity labels across EN (TCGplayer), JP (TCGCSV), and TH (CardStreet)
RARITY_NORMALIZATION: Dict[str, str] = {
    "special art rare": "SAR",
    "special illustration rare": "SAR",
    "sar": "SAR",
    "art rare": "AR",
    "illustration rare": "AR",
    "ar": "AR",
    "super rare": "SR",
    "ultra rare": "UR",
    "rare ultra": "SR",
    "sr": "SR",
    "ur": "UR",
    "hyper rare": "HR",
    "rare rainbow": "HR",
    "rare secret": "HR",
    "hr": "HR",
    "character super rare": "CSR",
    "csr": "CSR",
    "character rare": "CHR",
    "trainer gallery rare holo": "CHR",
    "chr": "CHR",
    "double rare": "RR",
    "rare holo v": "RR",
    "rare holo ex": "RR",
    "rare holo gx": "RR",
    "rr": "RR",
    "triple rare": "RRR",
    "rare holo vmax": "RRR",
    "rare holo vstar": "RRR",
    "rrr": "RRR",
    "ace spec rare": "ACE",
    "rare ace": "ACE",
    "ace": "ACE",
    "rare holo": "R",
    "rare": "R",
    "r": "R",
    "uncommon": "U",
    "u": "U",
    "common": "C",
    "c": "C",
    "promo": "PROMO",
}


def normalize_rarity(val: object) -> str:
    s = str(val or "").strip()
    if not s:
        return "OTHER"
    return RARITY_NORMALIZATION.get(s.lower(), s.upper() if len(s) <= 5 else "OTHER")


def normalize_card_num(val: object) -> str:
    s = str(val or "").split("/")[0].strip().lower()
    s = re.sub(r"[^a-z0-9]", "", s)
    return str(int(s)) if s.isdigit() else s


def normalize_name_key(val: object) -> str:
    s = str(val or "").lower().strip()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def build_canonical_card_id(set_code: str, card_num: str, name_en: str = "") -> str:
    """
    Create a cross-language canonical card identifier so TH, JP, and EN versions
    of the same card can be grouped (essential for cross-language leak-proof splits!).
    """
    sk = str(set_code or "").lower().strip()
    jp_targets = TH_TO_JP_SET_MAP.get(sk, [sk])
    base_set = jp_targets[0]
    nk = normalize_card_num(card_num)
    nm = normalize_name_key(name_en)
    if len(jp_targets) == 1 and nk:
        return f"{base_set}#{nk}"
    if nm:
        return f"{base_set}::{nm}"
    return f"{sk}#{nk or 'unk'}"


def attach_jp_anchors_and_lags(
    df_th: pd.DataFrame,
    df_jp: pd.DataFrame,
    en_bias_ratio_threshold: float = 1.20,
) -> pd.DataFrame:
    """
    Match Thai cards to their Japanese TCGCSV Category 85 counterparts,
    compute JP->TH release lags, empirical TH/JP parity ratios, and flag
    cards with suspected EN-mapping bias (e.g., CardStreet TH ARs mapped to EN IRs).
    """
    out = df_th.copy()
    out["rarity_std"] = out["rarity"].apply(normalize_rarity)
    out["set_key"] = out["set_code"].astype(str).str.lower().str.strip()
    out["num_key"] = out["card_number"].apply(normalize_card_num)
    out["en_key"] = out["name_en"].apply(normalize_name_key)
    out["release_dt"] = pd.to_datetime(out["release_date"], errors="coerce")

    jp = df_jp.copy()
    jp["jp_set_key"] = jp["jp_set_code"].astype(str).str.lower().str.strip()
    jp["num_key"] = jp["card_number"].apply(normalize_card_num)
    jp["en_key"] = jp["name_en"].apply(normalize_name_key)
    jp["jp_release_dt"] = pd.to_datetime(jp["jp_release_date"], errors="coerce")
    jp["jp_rel_spread"] = (
        (jp["jp_high_price_usd"] - jp["jp_low_price_usd"])
        / jp["jp_market_price_usd"].clip(lower=0.05)
    ).clip(0.0, 5.0)

    jp_by_num = (
        jp.groupby(["jp_set_key", "num_key"])
        .agg(
            jp_price_thb=("jp_market_price_thb", "max"),
            jp_spread=("jp_rel_spread", "median"),
            jp_release_dt=("jp_release_dt", "first"),
            jp_set_code=("jp_set_code", "first"),
        )
        .reset_index()
    )
    jp_by_name = (
        jp[jp["en_key"] != ""]
        .groupby(["jp_set_key", "en_key"])
        .agg(
            jp_price_thb=("jp_market_price_thb", "max"),
            jp_spread=("jp_rel_spread", "median"),
            jp_release_dt=("jp_release_dt", "first"),
            jp_set_code=("jp_set_code", "first"),
        )
        .reset_index()
    )

    num_map = {
        (r["jp_set_key"], r["num_key"]): (
            float(r["jp_price_thb"]),
            float(r["jp_spread"]) if pd.notna(r["jp_spread"]) else np.nan,
            r["jp_release_dt"],
            str(r["jp_set_code"]),
        )
        for _, r in jp_by_num.iterrows()
    }
    name_map = {
        (r["jp_set_key"], r["en_key"]): (
            float(r["jp_price_thb"]),
            float(r["jp_spread"]) if pd.notna(r["jp_spread"]) else np.nan,
            r["jp_release_dt"],
            str(r["jp_set_code"]),
        )
        for _, r in jp_by_name.iterrows()
    }

    jp_prices: List[float] = []
    jp_spreads: List[float] = []
    jp_codes: List[Optional[str]] = []
    lags: List[float] = []
    canonical_ids: List[str] = []

    for _, r in out.iterrows():
        sk = r["set_key"]
        jp_candidates = TH_TO_JP_SET_MAP.get(sk, [sk])
        hit: Optional[Tuple[float, float, pd.Timestamp, str]] = None
        for jsk in jp_candidates:
            if len(jp_candidates) == 1 and (jsk, r["num_key"]) in num_map:
                hit = num_map[(jsk, r["num_key"])]
                break
            if r["en_key"] and (jsk, r["en_key"]) in name_map:
                hit = name_map[(jsk, r["en_key"])]
                break
        if hit is not None:
            jp_p, jp_sp, jp_dt, jp_c = hit
            jp_prices.append(jp_p)
            jp_spreads.append(jp_sp)
            jp_codes.append(jp_c)
            if pd.notna(r["release_dt"]) and pd.notna(jp_dt):
                lags.append(float(np.clip((r["release_dt"] - jp_dt).days, -30, 365)))
            else:
                lags.append(np.nan)
        else:
            jp_prices.append(np.nan)
            jp_spreads.append(np.nan)
            jp_codes.append(None)
            lags.append(np.nan)

        canonical_ids.append(build_canonical_card_id(sk, r["num_key"], r["en_key"]))

    out["canonical_card_id"] = canonical_ids
    out["jp_set_code_matched"] = jp_codes
    out["jp_price_thb"] = jp_prices
    out["jp_rel_spread"] = jp_spreads
    out["release_lag_days_jp_to_th"] = lags
    out["th_to_jp_ratio"] = out["market_price_thb"] / out["jp_price_thb"]

    # Flag suspected EN-mapping bias (from our EDA: TH/JP > 1.20 on non-bulk cards)
    out["is_en_mapped_anomaly"] = (
        out["jp_price_thb"].notna()
        & (out["jp_price_thb"] >= 80.0)
        & (out["th_to_jp_ratio"] > en_bias_ratio_threshold)
    ).astype(int)

    # Calibrated Thai reference price (correcting EN-mapped anomalies using rarity parity prior)
    prior_ratio = out["rarity_std"].map(THAI_RARITY_JP_PARITY_PRIOR).fillna(0.50)
    out["calibrated_price_thb"] = np.where(
        out["is_en_mapped_anomaly"] == 1,
        np.round(out["jp_price_thb"] * prior_ratio, 2),
        out["market_price_thb"],
    )
    return out
