"""
Enrich JP Anchor Catalog & EN 2025-2026 Product Metadata from TCGCSV (free JSON API):
  1. Fetches missing Japanese Sun & Moon sets (SM1..SM12a, Tag Team GX era matching Thai AS1a..AS6b)
     and latest Mega sets (M3..M7, SV11B/SV11W) from TCGCSV Cat 85 and merges into
     `model/data/thai_market/jp_tcgcsv_prices.csv`.
  2. Fetches product metadata (card name, rarity, number) for all 20 EN sets in
     `en_weekly_history_2025_2026.csv.gz` from TCGCSV Cat 3 -> `en_2025_2026_products.csv`.
"""

from __future__ import annotations

import json
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data" / "thai_market"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def _get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def enrich_jp_sm_and_mega() -> int:
    fx = pd.read_csv(DATA_DIR / "fx_daily.csv")
    usd_to_thb = float(fx["usd_to_thb"].iloc[-1])

    jp_path = DATA_DIR / "jp_tcgcsv_prices.csv"
    df_existing = pd.read_csv(jp_path)
    existing_gids = set(df_existing["jp_group_id"].dropna().astype(int).unique())

    groups = _get_json("https://tcgcsv.com/tcgplayer/85/groups").get("results", [])
    # Target SM era (SM1..SM12a), modern Mega (M3..M7), and SV11B/SV11W
    target_groups = []
    for g in groups:
        gid = int(g["groupId"])
        if gid in existing_gids:
            continue
        abbr = str(g.get("abbreviation") or "").strip().lower()
        name = str(g.get("name") or "").strip().lower()
        if (
            re.match(r"^sm\d+[a-z\+]?$", abbr)
            or re.match(r"^m[1-9][a-z]?$", abbr)
            or abbr in {"sv11b", "sv11w", "sv11", "sv8a", "s8a"}
            or "tag team" in name
            or "tag bolt" in name
        ):
            target_groups.append(g)

    print(f"Found {len(target_groups)} additional JP SM/Mega groups to fetch from TCGCSV Cat 85...")

    def _fetch_one(g: Dict[str, Any]) -> List[Dict[str, Any]]:
        gid = int(g["groupId"])
        time.sleep(0.15)
        prods = _get_json(f"https://tcgcsv.com/tcgplayer/85/{gid}/products").get("results", [])
        prices = _get_json(f"https://tcgcsv.com/tcgplayer/85/{gid}/prices").get("results", [])
        pmap: Dict[int, Dict[str, Any]] = {}
        for pr in prices:
            pid = int(pr["productId"])
            mp = pr.get("marketPrice") or pr.get("midPrice")
            if mp is None or float(mp) <= 0:
                continue
            prev = pmap.get(pid)
            if prev is None or float(mp) > float(prev.get("marketPrice") or prev.get("midPrice") or 0):
                pmap[pid] = pr
        rows = []
        for p in prods:
            pid = int(p["productId"])
            pr = pmap.get(pid)
            if not pr:
                continue
            ext = {str(x.get("name", "")).lower(): str(x.get("value", "")) for x in (p.get("extendedData") or [])}
            num = ext.get("number", "").strip()
            if not num:
                continue
            mp_usd = float(pr.get("marketPrice") or pr.get("midPrice"))
            rows.append(
                {
                    "jp_product_id": pid,
                    "jp_group_id": gid,
                    "jp_set_code": str(g.get("abbreviation") or "").strip(),
                    "jp_set_name": str(g.get("name") or "").strip(),
                    "jp_release_date": str(g.get("publishedOn") or "")[:10],
                    "name_en": str(p.get("cleanName") or p.get("name") or "").strip(),
                    "card_number": num,
                    "rarity": ext.get("rarity", "").strip(),
                    "sub_type": str(pr.get("subTypeName") or "").strip(),
                    "jp_market_price_usd": round(mp_usd, 2),
                    "jp_market_price_thb": round(mp_usd * usd_to_thb, 2),
                    "jp_low_price_usd": round(float(pr["lowPrice"]), 2) if pr.get("lowPrice") is not None else np.nan,
                    "jp_high_price_usd": round(float(pr["highPrice"]), 2) if pr.get("highPrice") is not None else np.nan,
                    "source": "tcgcsv_jp_cat85",
                }
            )
        return rows

    new_rows: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(_fetch_one, g) for g in target_groups]
        for fut in as_completed(futs):
            try:
                new_rows.extend(fut.result())
            except Exception:
                continue

    if new_rows:
        df_all = pd.concat([df_existing, pd.DataFrame(new_rows)], ignore_index=True)
        df_all = df_all.drop_duplicates(subset=["jp_product_id"]).reset_index(drop=True)
        df_all.to_csv(jp_path, index=False, encoding="utf-8-sig")
        print(f"  JP Anchor Catalog expanded: {len(df_existing):,} -> {len(df_all):,} cards across {df_all['jp_set_code'].nunique()} sets")
        return len(new_rows)
    return 0


def fetch_en_2025_2026_product_metadata() -> int:
    en_hist = pd.read_csv(DATA_DIR / "en_weekly_history_2025_2026.csv.gz", usecols=["group_id", "product_id"])
    gids = sorted(en_hist["group_id"].dropna().astype(int).unique().tolist())
    valid_pids = set(en_hist["product_id"].dropna().astype(int).unique().tolist())
    print(f"Fetching EN product metadata for {len(gids)} groups ({len(valid_pids):,} products)...")

    def _fetch_en_grp(gid: int) -> List[Dict[str, Any]]:
        time.sleep(0.15)
        prods = _get_json(f"https://tcgcsv.com/tcgplayer/3/{gid}/products").get("results", [])
        rows = []
        for p in prods:
            pid = int(p["productId"])
            if pid not in valid_pids:
                continue
            ext = {str(x.get("name", "")).lower(): str(x.get("value", "")) for x in (p.get("extendedData") or [])}
            rows.append(
                {
                    "product_id": pid,
                    "group_id": gid,
                    "name_en": str(p.get("cleanName") or p.get("name") or "").strip(),
                    "card_number": ext.get("number", "").strip(),
                    "rarity": ext.get("rarity", "").strip(),
                }
            )
        return rows

    rows_all: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(_fetch_en_grp, gid) for gid in gids]
        for fut in as_completed(futs):
            try:
                rows_all.extend(fut.result())
            except Exception:
                continue

    df_out = pd.DataFrame(rows_all).drop_duplicates(subset=["product_id"]).reset_index(drop=True)
    out_path = DATA_DIR / "en_2025_2026_products.csv"
    df_out.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"  Saved {len(df_out):,} EN 2025-2026 product metadata rows -> {out_path}")
    return len(df_out)


if __name__ == "__main__":
    enrich_jp_sm_and_mega()
    fetch_en_2025_2026_product_metadata()
