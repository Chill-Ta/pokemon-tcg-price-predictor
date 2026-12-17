"""
TCGCSV Daily Live Price Fetcher for Pokémon TCG (Category ID = 3).
Fetches live market prices from https://tcgcsv.com/tcgplayer/3/groups,
matches them to cards in api/artifacts/cards_catalog.json, and writes
api/artifacts/tcgcsv_latest.json (plus appends daily snapshots to
ml/data/tcgcsv_snapshots/ for building a growing daily price history).

Usage:
    python ml/fetch_tcgcsv.py
    python ml/fetch_tcgcsv.py --max-groups 40
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parent
CATALOG_PATH = REPO_DIR / "api" / "artifacts" / "cards_catalog.json"
OUT_PATH = REPO_DIR / "api" / "artifacts" / "tcgcsv_latest.json"
SNAPSHOT_DIR = BASE_DIR / "data" / "tcgcsv_snapshots"

TCGCSV_BASE = "https://tcgcsv.com/tcgplayer/3"
USER_AGENT = "pokemon-tcg-price-predictor/1.2 (+https://github.com/local)"

# Common set name aliases between Pokemon TCG API (our catalog) and TCGplayer/TCGCSV
SET_ALIASES: Dict[str, str] = {
    "base": "base set",
    "151": "sv: scarlet & violet 151",
    "prismatic evolutions": "sv: prismatic evolutions",
    "crown zenith": "crown zenith",
    "crown zenith galarian gallery": "crown zenith: galarian gallery",
    "shining fates shiny vault": "shining fates: shiny vault",
    "hidden fates shiny vault": "hidden fates: shiny vault",
    "celebrations classic collection": "celebrations: classic collection",
    "brilliant stars trainer gallery": "swsh09: brilliant stars trainer gallery",
    "astral radiance trainer gallery": "swsh10: astral radiance trainer gallery",
    "lost origin trainer gallery": "swsh11: lost origin trainer gallery",
    "silver tempest trainer gallery": "swsh12: silver tempest trainer gallery",
    "scarlet & violet": "sv01: scarlet & violet base set",
    "sword & shield": "swsh01: sword & shield base set",
    "sun & moon": "sm base set",
    "xy": "xy base set",
    "black & white": "black and white",
    "diamond & pearl": "diamond and pearl",
    "heartgold & soulsilver": "heartgold soulsilver",
    "pop series 1": "pop series 1",
    "swsh black star promos": "swsh: sword & shield promo cards",
    "sm black star promos": "sm promos",
    "xy black star promos": "xy promos",
    "bw black star promos": "black and white promos",
    "wizards black star promos": "wotc promo",
}


def _http_get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _norm(text: str) -> str:
    s = text.lower().strip()
    s = s.replace("&", " and ")
    # Strip leading set codes like "sv01:", "swsh09:", "sm -", "xy -", "me01:"
    s = re.sub(r"^(sv\d+[a-z]?|swsh\d+[a-z]?|sm\d*|xy\d*|bw\d*|dp\d*|ex|sv|swsh)\s*[:\-]\s*", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def _extract_card_number(card_id: str) -> str:
    """Extract numeric/alphanumeric card number from catalog card_id like 'base1-4' -> '4'."""
    if "-" in card_id:
        num = card_id.split("-", 1)[1].strip().lower()
    else:
        num = card_id.strip().lower()
    # Strip leading zeros on pure digits
    if num.isdigit():
        return str(int(num))
    return num


def _extract_tcgcsv_number(product: Dict[str, Any]) -> str:
    for item in product.get("extendedData") or []:
        if str(item.get("name", "")).lower() == "number":
            raw = str(item.get("value", "")).split("/")[0].strip().lower()
            if raw.isdigit():
                return str(int(raw))
            return raw
    return ""


def _norm_variant(v: str) -> str:
    s = v.lower().strip()
    if "reverse" in s:
        return "reverse"
    if "1st" in s and "holo" in s:
        return "1st_holo"
    if "holo" in s:
        return "holo"
    if "normal" in s:
        return "normal"
    return s


def match_collections_to_groups(
    collections: List[str], groups: List[Dict[str, Any]]
) -> Dict[str, Dict[str, Any]]:
    by_exact: Dict[str, Dict[str, Any]] = {}
    by_norm: Dict[str, Dict[str, Any]] = {}
    for g in groups:
        name = str(g.get("name", ""))
        by_exact[name.lower().strip()] = g
        n = _norm(name)
        if n and n not in by_norm:
            by_norm[n] = g

    matched: Dict[str, Dict[str, Any]] = {}
    for col in collections:
        c_low = col.lower().strip()
        alias = SET_ALIASES.get(c_low, c_low)
        if alias in by_exact:
            matched[col] = by_exact[alias]
            continue
        n_alias = _norm(alias)
        if n_alias in by_norm:
            matched[col] = by_norm[n_alias]
            continue
        n_col = _norm(col)
        if n_col in by_norm:
            matched[col] = by_norm[n_col]
            continue
        # Substring fallback for exact set name inside TCGCSV group name
        best: Optional[Dict[str, Any]] = None
        for gn, g in by_norm.items():
            if len(n_col) >= 4 and (n_col == gn or gn.endswith(f" {n_col}") or gn.startswith(f"{n_col} ")):
                best = g
                break
        if best:
            matched[col] = best
    return matched


def _fetch_group_bundle(group_id: int) -> Tuple[int, List[Dict[str, Any]], List[Dict[str, Any]]]:
    prods = _http_get_json(f"{TCGCSV_BASE}/{group_id}/products").get("results", [])
    prices = _http_get_json(f"{TCGCSV_BASE}/{group_id}/prices").get("results", [])
    return group_id, prods, prices


def sync_tcgcsv_prices(
    catalog_path: Path = CATALOG_PATH,
    out_path: Path = OUT_PATH,
    max_groups: Optional[int] = None,
    max_workers: int = 8,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    with open(catalog_path, "r", encoding="utf-8") as f:
        catalog: List[Dict[str, Any]] = json.load(f)

    collections = sorted({c["collection"] for c in catalog})
    groups_resp = _http_get_json(f"{TCGCSV_BASE}/groups")
    groups: List[Dict[str, Any]] = groups_resp.get("results", [])

    col_to_group = match_collections_to_groups(collections, groups)
    unique_group_ids = sorted({int(g["groupId"]) for g in col_to_group.values()})
    if max_groups is not None:
        unique_group_ids = unique_group_ids[:max_groups]

    group_data: Dict[int, Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]] = {}
    errors = 0
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(_fetch_group_bundle, gid): gid for gid in unique_group_ids}
        for fut in as_completed(futs):
            gid = futs[fut]
            try:
                _, prods, prices = fut.result()
                group_data[gid] = (prods, prices)
            except Exception:
                errors += 1

    # Index products & prices per groupId
    # group_index[gid][(norm_name, number)] -> list of productIds
    # group_name_index[gid][norm_name] -> list of productIds
    price_by_pid: Dict[int, List[Dict[str, Any]]] = {}
    group_num_idx: Dict[int, Dict[Tuple[str, str], List[Dict[str, Any]]]] = {}
    group_name_idx: Dict[int, Dict[str, List[Dict[str, Any]]]] = {}

    for gid, (prods, prices) in group_data.items():
        for pr in prices:
            pid = int(pr["productId"])
            price_by_pid.setdefault(pid, []).append(pr)

        num_idx: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        name_idx: Dict[str, List[Dict[str, Any]]] = {}
        for p in prods:
            # Skip sealed products (no card number and has Booster/Box/Tin/Pack in name)
            cname = _norm(str(p.get("cleanName") or p.get("name") or ""))
            cnum = _extract_tcgcsv_number(p)
            if cnum:
                num_idx.setdefault((cname, cnum), []).append(p)
                # Also index by first token / base pokemon name + number (e.g. "charizard ex" vs "charizard")
                base_name = cname.split(" ")[0] if cname else ""
                if base_name:
                    num_idx.setdefault((base_name, cnum), []).append(p)
            name_idx.setdefault(cname, []).append(p)
        group_num_idx[gid] = num_idx
        group_name_idx[gid] = name_idx

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    card_updates: Dict[str, Dict[str, Any]] = {}
    for card in catalog:
        grp = col_to_group.get(card["collection"])
        if not grp:
            continue
        gid = int(grp["groupId"])
        if gid not in group_data:
            continue

        c_name = _norm(card["name"])
        c_num = _extract_card_number(card["card_id"])
        c_var = _norm_variant(card["variant"])

        candidates = group_num_idx[gid].get((c_name, c_num), [])
        if not candidates and c_name:
            candidates = group_num_idx[gid].get((c_name.split(" ")[0], c_num), [])
        if not candidates:
            candidates = group_name_idx[gid].get(c_name, [])

        best_price_rec: Optional[Dict[str, Any]] = None
        best_prod: Optional[Dict[str, Any]] = None

        for prod in candidates:
            pid = int(prod["productId"])
            p_list = price_by_pid.get(pid, [])
            if not p_list:
                continue
            # Prefer exact variant match
            for pr in p_list:
                mp = pr.get("marketPrice") or pr.get("midPrice")
                if mp is None or float(mp) <= 0:
                    continue
                if _norm_variant(str(pr.get("subTypeName", ""))) == c_var:
                    best_price_rec = pr
                    best_prod = prod
                    break
            if best_price_rec:
                break
            # Otherwise take first positive market price
            for pr in p_list:
                mp = pr.get("marketPrice") or pr.get("midPrice")
                if mp is not None and float(mp) > 0:
                    best_price_rec = pr
                    best_prod = prod
                    break
            if best_price_rec:
                break

        if best_price_rec and best_prod:
            mp = float(best_price_rec.get("marketPrice") or best_price_rec.get("midPrice"))
            low_p = best_price_rec.get("lowPrice")
            high_p = best_price_rec.get("highPrice")
            card_updates[card["card_variant_id"]] = {
                "productId": int(best_prod["productId"]),
                "groupId": gid,
                "groupName": grp["name"],
                "subTypeName": best_price_rec.get("subTypeName", card["variant"]),
                "marketPriceUsd": round(mp, 2),
                "lowPriceUsd": round(float(low_p), 2) if low_p is not None else None,
                "highPriceUsd": round(float(high_p), 2) if high_p is not None else None,
                "tcgplayerUrl": best_prod.get("url", ""),
                "date": today_str,
            }

    payload = {
        "source": "TCGCSV (TCGplayer Live Daily Feed)",
        "syncedAt": now_iso,
        "snapshotDate": today_str,
        "totalGroupsAvailable": len(groups),
        "matchedCollections": len(col_to_group),
        "fetchedGroups": len(group_data),
        "groupErrors": errors,
        "matchedCards": len(card_updates),
        "totalCatalogCards": len(catalog),
        "elapsedSec": round(time.perf_counter() - t0, 2),
        "prices": card_updates,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    # Also save a dated snapshot for daily historical accumulation
    snap_dir = out_path.parent.parent / "data" / "tcgcsv_snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    snap_file = snap_dir / f"tcgcsv_{today_str}.json"
    with open(snap_file, "w", encoding="utf-8") as f:
        json.dump(
            {
                "date": today_str,
                "syncedAt": now_iso,
                "matchedCards": len(card_updates),
                "prices": {k: v["marketPriceUsd"] for k, v in card_updates.items()},
            },
            f,
            ensure_ascii=False,
        )

    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync daily Pokémon TCG prices from TCGCSV.")
    parser.add_argument("--max-groups", type=int, default=None, help="Optional cap on number of sets to fetch")
    parser.add_argument("--workers", type=int, default=8, help="Concurrent HTTP workers")
    args = parser.parse_args()

    res = sync_tcgcsv_prices(max_groups=args.max_groups, max_workers=args.workers)
    print(
        f"[TCGCSV Sync] Synced {res['matchedCards']}/{res['totalCatalogCards']} catalog cards "
        f"across {res['fetchedGroups']} sets in {res['elapsedSec']}s -> {OUT_PATH}"
    )


if __name__ == "__main__":
    main()
