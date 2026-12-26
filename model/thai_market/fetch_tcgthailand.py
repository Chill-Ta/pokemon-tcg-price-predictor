"""
Polite public SSR collector for Thai Pokémon TCG listings on TCG Thailand
(https://www.tcgthailand.com/product?category_ids=26ad5178-3814-4505-a3f8-2cd0add6193d).

Respects robots.txt strictly: accesses ONLY indexable public `/product` pages
(never `/api`), parses embedded Nuxt SSR `__NUXT_DATA__`, and saves:
  - model/data/thai_market/tcgthailand_thai_cards.csv
  - model/data/thai_market/tcgthailand_fetch_report.json

Usage:
    python model/thai_market/fetch_tcgthailand.py
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import math
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd
import requests
from requests.adapters import HTTPAdapter

REPO_DIR = Path(__file__).resolve().parent.parent.parent
OUT_DIR = REPO_DIR / "model" / "data" / "thai_market"
OUT_CSV = OUT_DIR / "tcgthailand_thai_cards.csv"
OUT_REPORT = OUT_DIR / "tcgthailand_fetch_report.json"

THAI_POKEMON_CATEGORY_ID = "26ad5178-3814-4505-a3f8-2cd0add6193d"
BASE_URL = "https://www.tcgthailand.com/product"

session = requests.Session()
adapter = HTTPAdapter(pool_connections=12, pool_maxsize=12)
session.mount("https://", adapter)
session.headers.update(
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept-Language": "th-TH,th;q=0.9,en;q=0.8",
    }
)


def _deref(arr: List[Any], idx: Any) -> Any:
    if isinstance(idx, int) and 0 <= idx < len(arr):
        return arr[idx]
    return idx


def _deref_list(arr: List[Any], idx: Any) -> List[Any]:
    v = _deref(arr, idx)
    if not isinstance(v, list):
        return []
    return [_deref(arr, x) for x in v]


def _normalize_set_code(raw: str) -> str:
    s = str(raw or "").strip()
    # Strip trailing " T" / "-T" Thai suffix used by TCG Thailand (e.g. "SV8a T" -> "SV8a", "MA6 T" -> "MA6")
    s = re.sub(r"[\s\-]+T$", "", s, flags=re.I).strip()
    return s


def _fetch_page(page: int) -> Tuple[int, int, List[Dict[str, Any]]]:
    url = f"{BASE_URL}?category_ids={THAI_POKEMON_CATEGORY_ID}&page={page}"
    last_err = None
    for attempt in range(4):
        try:
            r = session.get(url, timeout=18)
            if r.status_code != 200:
                time.sleep(2.0 * (attempt + 1))
                continue
            m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
            if not m:
                time.sleep(2.0 * (attempt + 1))
                continue
            arr = json.loads(m.group(1))
            found_rows: List[Dict[str, Any]] = []
            found_total = 0
            for d in arr:
                if isinstance(d, dict) and "kind" in d and "products" in d and "total" in d:
                    total_v = _deref(arr, d["total"])
                    p_indices = _deref(arr, d["products"])
                    if not isinstance(p_indices, list) or not p_indices:
                        continue
                    found_total = int(total_v or 0)
                    for pi in p_indices:
                        pd_obj = _deref(arr, pi)
                        if not isinstance(pd_obj, dict):
                            continue
                        img_list = _deref_list(arr, pd_obj.get("image_urls"))
                        stock_infos = _deref_list(arr, pd_obj.get("stock_infos"))
                        set_raw = str(_deref(arr, pd_obj.get("set_code")) or "").strip()
                        min_p_raw = _deref(arr, pd_obj.get("min_price"))
                        max_p_raw = _deref(arr, pd_obj.get("max_price"))
                        try:
                            min_p = float(min_p_raw) if min_p_raw not in (None, "") else 0.0
                        except Exception:
                            min_p = 0.0
                        try:
                            max_p = float(max_p_raw) if max_p_raw not in (None, "") else 0.0
                        except Exception:
                            max_p = 0.0
                        found_rows.append(
                            {
                                "tcgth_id": str(_deref(arr, pd_obj.get("id")) or ""),
                                "name_th": str(_deref(arr, pd_obj.get("name")) or "").strip(),
                                "alt_name": str(_deref(arr, pd_obj.get("alternative_name")) or "").strip(),
                                "set_code_raw": set_raw,
                                "set_code": _normalize_set_code(set_raw),
                                "card_number": str(_deref(arr, pd_obj.get("product_code")) or "").strip(),
                                "rarity": str(_deref(arr, pd_obj.get("rarity")) or "").strip(),
                                "condition": str(_deref(arr, pd_obj.get("condition")) or "").strip(),
                                "printing": str(_deref(arr, pd_obj.get("printing")) or "").strip(),
                                "min_price_thb": min_p,
                                "max_price_thb": max_p,
                                "stock_quantity": int(_deref(arr, pd_obj.get("stock_quantity")) or 0),
                                "shop_count": len(stock_infos),
                                "number_of_liked": int(_deref(arr, pd_obj.get("number_of_liked")) or 0),
                                "total_sell": int(_deref(arr, pd_obj.get("total_sell")) or 0),
                                "total_desired": int(_deref(arr, pd_obj.get("total_desired")) or 0),
                                "image_url": str(img_list[0]) if img_list else "",
                                "sell_date": str(_deref(arr, pd_obj.get("sell_date")) or "")[:10],
                            }
                        )
                    break
            if found_rows:
                return page, found_total, found_rows
            # Empty SSR payload usually indicates burst throttling -> polite backoff and retry
            time.sleep(3.5 * (attempt + 1))
        except Exception as e:
            last_err = e
            time.sleep(2.5 * (attempt + 1))
    print(f"  WARN page {page} empty/failed after retries: {last_err}", flush=True)
    return page, 0, []


def main() -> None:
    t0 = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Fetching page 1 from tcgthailand.com (Thai Pokémon category, polite sequential mode)...", flush=True)
    _, total, p1_rows = _fetch_page(1)
    if total <= 0 or not p1_rows:
        raise RuntimeError("Failed to fetch page 1 from tcgthailand.com")

    per_page = len(p1_rows)
    total_pages = math.ceil(total / per_page)
    print(f"Total listings: {total:,} ({per_page}/page -> {total_pages} pages)", flush=True)

    all_rows: List[Dict[str, Any]] = list(p1_rows)
    failed_pages: List[int] = []

    for pg in range(2, total_pages + 1):
        time.sleep(0.55)
        _, _, rows = _fetch_page(pg)
        if rows:
            all_rows.extend(rows)
        else:
            failed_pages.append(pg)
        if pg % 25 == 0 or pg == total_pages:
            in_stk = sum(1 for r in all_rows if r["min_price_thb"] > 0)
            print(
                f"  progress: {pg}/{total_pages} pages | rows={len(all_rows):,} | active_price={in_stk:,} | failed={len(failed_pages)} ({time.perf_counter()-t0:.1f}s)",
                flush=True,
            )

    df = pd.DataFrame(all_rows).drop_duplicates(subset=["tcgth_id"]).reset_index(drop=True)
    df["snapshot_date"] = dt.date.today().isoformat()
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    in_stock = int((df["min_price_thb"] > 0).sum())
    has_img = int((df["image_url"].astype(str).str.startswith("http")).sum())
    report = {
        "snapshot_date": dt.date.today().isoformat(),
        "source": "https://www.tcgthailand.com/product?category_ids=26ad5178-3814-4505-a3f8-2cd0add6193d",
        "total_pages": total_pages,
        "failed_pages": failed_pages,
        "total_cards": len(df),
        "cards_with_active_price": in_stock,
        "cards_with_image": has_img,
        "unique_sets": int(df["set_code"].nunique()),
        "total_stock_units": int(df["stock_quantity"].sum()),
        "cards_with_likes": int((df["number_of_liked"] > 0).sum()),
        "cards_with_desired": int((df["total_desired"] > 0).sum()),
        "elapsed_sec": round(time.perf_counter() - t0, 1),
    }
    OUT_REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDONE in {report['elapsed_sec']}s -> {OUT_CSV}")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
