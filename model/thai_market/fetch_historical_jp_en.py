"""
Historical JP + EN Pokémon TCG Weekly Price Collector (2025-2026, 2 Full Years)
+ Macro Market Index (TickerMint) + PSA 10 Gem-Rate Report (CardHunt).

Sources (100% free, public, no API key):
  1. TCGCSV Historical Daily Archives (`https://tcgcsv.com/archive/tcgplayer/prices-YYYY-MM-DD.ppmd.7z`)
     - Category 85: Japanese Pokémon TCG (all 57 matched JP sets from `jp_tcgcsv_prices.csv`)
     - Category 3 : English Pokémon TCG (top 35 modern SV/Mega + iconic SWSH/Base sets)
  2. Hugging Face `tickermint/pokemon-tcg-card-price-index-history` (`index_daily.csv`)
  3. Hugging Face `cardhunt/pokemon-cards-worth-grading` (`pokemon_grading_report_2026-11-01.csv`)

Usage:
    python model/thai_market/fetch_historical_jp_en.py
    python model/thai_market/fetch_historical_jp_en.py --start 2025-01-06 --freq 7
"""

from __future__ import annotations

import argparse
import io
import json
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import numpy as np
import pandas as pd
import py7zr

BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR.parent
OUT_DIR = MODEL_DIR / "data" / "thai_market"

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
TCGCSV_ARCHIVE_URL = "https://tcgcsv.com/archive/tcgplayer/prices-{date}.ppmd.7z"
TCGCSV_EN_GROUPS_URL = "https://tcgcsv.com/tcgplayer/3/groups"
TICKERMINT_URL = "https://huggingface.co/datasets/tickermint/pokemon-tcg-card-price-index-history/resolve/main/index_daily.csv"
CARDHUNT_URL = "https://huggingface.co/datasets/cardhunt/pokemon-cards-worth-grading/resolve/main/pokemon_grading_report_2026-11-01.csv"


def _http_get_bytes(url: str, timeout: int = 35) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_macro_and_grading() -> Tuple[pd.DataFrame, pd.DataFrame]:
    # 1. TickerMint Pokémon 100 Daily Index
    raw_tm = _http_get_bytes(TICKERMINT_URL, timeout=20).decode("utf-8")
    df_tm = pd.read_csv(io.StringIO(raw_tm))
    df_tm = df_tm[df_tm["game"].astype(str).str.lower() == "pokemon"].copy()
    df_tm["date"] = pd.to_datetime(df_tm["date"], errors="coerce")
    df_tm["level"] = pd.to_numeric(df_tm["level"], errors="coerce")
    df_tm = df_tm.dropna(subset=["date", "level"]).sort_values("date").reset_index(drop=True)
    df_tm["date"] = df_tm["date"].dt.strftime("%Y-%m-%d")
    df_tm.to_csv(OUT_DIR / "tickermint_pokemon_index.csv", index=False)

    # 2. CardHunt PSA 10 Grading Report
    raw_ch = _http_get_bytes(CARDHUNT_URL, timeout=20).decode("utf-8")
    df_ch = pd.read_csv(io.StringIO(raw_ch))
    df_ch.to_csv(OUT_DIR / "cardhunt_grading_report.csv", index=False)
    return df_tm, df_ch


def select_target_en_groups(max_groups: int = 35) -> Tuple[Set[str], Dict[int, Dict[str, Any]]]:
    """Select the newest SV/Mega EN sets + iconic SWSH/Classic sets from TCGCSV Cat 3."""
    data = json.loads(_http_get_bytes(TCGCSV_EN_GROUPS_URL, timeout=20).decode("utf-8"))
    groups = data.get("results", [])

    # Sort newest first and pick modern SV/ME sets + key classics
    iconic_keywords = ("base set", "evolving skies", "crown zenith", "151", "prismatic", "surging sparks", "paldean fates", "obsidian flames", "mega")
    selected: Dict[int, Dict[str, Any]] = {}

    for g in groups:
        nm = str(g.get("name", "")).lower()
        abbr = str(g.get("abbreviation", "")).lower()
        if any(k in nm for k in iconic_keywords) or abbr.startswith(("sv", "me")):
            selected[int(g["groupId"])] = g

    # Sort by publishedOn desc and cap to max_groups
    ordered = sorted(
        selected.values(),
        key=lambda g: str(g.get("publishedOn") or ""),
        reverse=True,
    )[:max_groups]
    g_map = {int(g["groupId"]): g for g in ordered}
    return {str(gid) for gid in g_map.keys()}, g_map


def _process_single_archive(
    date_str: str,
    jp_group_ids: Set[str],
    en_group_ids: Set[str],
    jp_valid_pids: Set[int],
) -> Tuple[str, List[Tuple], List[Tuple], str]:
    """
    Download one daily `.ppmd.7z` archive, selectively extract ONLY our target
    JP (Cat 85) and EN (Cat 3) `prices` JSON files into a temp dir, and return
    compact row tuples.
    """
    url = TCGCSV_ARCHIVE_URL.format(date=date_str)
    try:
        raw = _http_get_bytes(url, timeout=40)
    except Exception as exc:
        return date_str, [], [], f"download_err: {exc}"

    jp_rows: List[Tuple] = []
    en_rows: List[Tuple] = []

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            with py7zr.SevenZipFile(io.BytesIO(raw), mode="r") as z:
                targets = []
                for name in z.getnames():
                    parts = name.replace("\\", "/").split("/")
                    if len(parts) == 4 and parts[3] == "prices":
                        cat, gid = parts[1], parts[2]
                        if (cat == "85" and gid in jp_group_ids) or (cat == "3" and gid in en_group_ids):
                            targets.append(name)
                if targets:
                    z.extract(path=tmpdir, targets=targets)

            tmp_root = Path(tmpdir)
            for rel in targets:
                parts = rel.replace("\\", "/").split("/")
                cat, gid_int = parts[1], int(parts[2])
                fpath = tmp_root / rel
                if not fpath.exists():
                    continue
                try:
                    payload = json.loads(fpath.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    continue
                results = payload.get("results", []) if isinstance(payload, dict) else []
                # Deduplicate per productId (keep highest marketPrice variant)
                best_by_pid: Dict[int, Tuple[float, float, float, str]] = {}
                for pr in results:
                    pid = int(pr.get("productId", 0))
                    if cat == "85" and jp_valid_pids and pid not in jp_valid_pids:
                        continue
                    mp = pr.get("marketPrice") or pr.get("midPrice")
                    if mp is None:
                        continue
                    mp_f = float(mp)
                    if not np.isfinite(mp_f) or mp_f <= 0:
                        continue
                    low_f = float(pr["lowPrice"]) if pr.get("lowPrice") is not None else np.nan
                    high_f = float(pr["highPrice"]) if pr.get("highPrice") is not None else np.nan
                    sub = str(pr.get("subTypeName") or "")
                    prev = best_by_pid.get(pid)
                    if prev is None or mp_f > prev[0]:
                        best_by_pid[pid] = (mp_f, low_f, high_f, sub)

                if cat == "85":
                    for pid, (mp_f, low_f, high_f, sub) in best_by_pid.items():
                        jp_rows.append((date_str, gid_int, pid, sub, round(mp_f, 2), round(low_f, 2) if np.isfinite(low_f) else np.nan, round(high_f, 2) if np.isfinite(high_f) else np.nan))
                else:
                    for pid, (mp_f, low_f, high_f, sub) in best_by_pid.items():
                        en_rows.append((date_str, gid_int, pid, sub, round(mp_f, 2), round(low_f, 2) if np.isfinite(low_f) else np.nan, round(high_f, 2) if np.isfinite(high_f) else np.nan))
        return date_str, jp_rows, en_rows, ""
    except Exception as exc:
        return date_str, [], [], f"extract_err: {exc}"


def run_fetch(start_date: str = "2025-01-06", end_date: str = "2026-12-21", step_days: int = 7, workers: int = 4) -> dict:
    t0 = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print("=== 1. Fetching TickerMint Pokémon 100 Index & CardHunt PSA Grading Report ===")
    df_tm, df_ch = fetch_macro_and_grading()
    print(f"  TickerMint Index: {len(df_tm):,} daily rows ({df_tm['date'].min()} -> {df_tm['date'].max()})")
    print(f"  CardHunt Grading: {len(df_ch):,} cards")

    # Load our matched JP group IDs and product IDs from jp_tcgcsv_prices.csv
    df_jp_cat = pd.read_csv(OUT_DIR / "jp_tcgcsv_prices.csv")
    jp_group_ids = {str(int(x)) for x in df_jp_cat["jp_group_id"].dropna().unique()}
    jp_valid_pids = {int(x) for x in df_jp_cat["jp_product_id"].dropna().unique()}

    en_group_ids, en_group_meta = select_target_en_groups(max_groups=35)
    print(f"\n=== 2. Target Sets: JP={len(jp_group_ids)} sets ({len(jp_valid_pids):,} products) | EN={len(en_group_ids)} sets ===")

    # Generate weekly dates
    d0 = datetime.strptime(start_date, "%Y-%m-%d")
    d1 = datetime.strptime(end_date, "%Y-%m-%d")
    dates: List[str] = []
    cur = d0
    while cur <= d1:
        dates.append(cur.strftime("%Y-%m-%d"))
        cur += timedelta(days=step_days)
    print(f"  Downloading {len(dates)} weekly TCGCSV archives ({dates[0]} -> {dates[-1]}) with workers={workers}...")

    all_jp: List[Tuple] = []
    all_en: List[Tuple] = []
    ok_dates = 0
    errors: List[Dict[str, str]] = []

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_process_single_archive, dt, jp_group_ids, en_group_ids, jp_valid_pids) for dt in dates]
        for fut in as_completed(futs):
            dt, j_rows, e_rows, err = fut.result()
            if err:
                errors.append({"date": dt, "error": err[:120]})
            else:
                ok_dates += 1
                all_jp.extend(j_rows)
                all_en.extend(e_rows)

    print(f"  Extracted {ok_dates}/{len(dates)} archives ({len(errors)} errors) | Raw rows -> JP={len(all_jp):,}, EN={len(all_en):,}")

    # Load FX for THB conversion
    df_fx = pd.read_csv(OUT_DIR / "fx_daily.csv")
    fx_map = dict(zip(df_fx["date"], df_fx["usd_to_thb"]))
    default_fx = float(df_fx["usd_to_thb"].iloc[-1])

    cols = ["date", "group_id", "product_id", "sub_type", "market_price_usd", "low_price_usd", "high_price_usd"]

    # Build & filter JP weekly history (drop cards with < 8 observed weeks)
    df_jp_hist = pd.DataFrame(all_jp, columns=cols)
    if not df_jp_hist.empty:
        df_jp_hist["usd_to_thb"] = df_jp_hist["date"].map(fx_map).fillna(default_fx)
        df_jp_hist["market_price_thb"] = (df_jp_hist["market_price_usd"] * df_jp_hist["usd_to_thb"]).round(2)
        # Attach JP set code, rarity, name_en
        jp_meta = df_jp_cat[["jp_product_id", "jp_set_code", "name_en", "card_number", "rarity", "jp_release_date"]].drop_duplicates("jp_product_id")
        df_jp_hist = df_jp_hist.merge(jp_meta, left_on="product_id", right_on="jp_product_id", how="left").drop(columns=["jp_product_id"])
        # Quality filter: keep products with >= 8 weeks of real history
        counts = df_jp_hist.groupby("product_id")["date"].transform("count")
        df_jp_hist = df_jp_hist[counts >= 8].sort_values(["product_id", "date"]).reset_index(drop=True)

    # Build & filter EN weekly history (drop cards with < 8 observed weeks or < $0.50 median)
    df_en_hist = pd.DataFrame(all_en, columns=cols)
    if not df_en_hist.empty:
        df_en_hist["usd_to_thb"] = df_en_hist["date"].map(fx_map).fillna(default_fx)
        df_en_hist["market_price_thb"] = (df_en_hist["market_price_usd"] * df_en_hist["usd_to_thb"]).round(2)
        en_set_map = {gid: str(g.get("abbreviation") or g.get("name") or gid) for gid, g in en_group_meta.items()}
        en_rel_map = {gid: str(g.get("publishedOn") or "")[:10] for gid, g in en_group_meta.items()}
        df_en_hist["en_set_code"] = df_en_hist["group_id"].map(en_set_map)
        df_en_hist["en_release_date"] = df_en_hist["group_id"].map(en_rel_map)
        counts_e = df_en_hist.groupby("product_id")["date"].transform("count")
        med_e = df_en_hist.groupby("product_id")["market_price_usd"].transform("median")
        df_en_hist = df_en_hist[(counts_e >= 8) & (med_e >= 0.50)].sort_values(["product_id", "date"]).reset_index(drop=True)

    jp_out = OUT_DIR / "jp_weekly_history_2025_2026.csv.gz"
    en_out = OUT_DIR / "en_weekly_history_2025_2026.csv.gz"
    df_jp_hist.to_csv(jp_out, index=False, compression="gzip")
    df_en_hist.to_csv(en_out, index=False, compression="gzip")

    report = {
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "archives_requested": len(dates),
        "archives_succeeded": ok_dates,
        "archives_failed": len(errors),
        "jp_weekly_rows": int(len(df_jp_hist)),
        "jp_unique_cards": int(df_jp_hist["product_id"].nunique()) if not df_jp_hist.empty else 0,
        "jp_sets": int(df_jp_hist["jp_set_code"].nunique()) if not df_jp_hist.empty else 0,
        "jp_date_range": f"{df_jp_hist['date'].min()} -> {df_jp_hist['date'].max()}" if not df_jp_hist.empty else "",
        "en_weekly_rows": int(len(df_en_hist)),
        "en_unique_cards": int(df_en_hist["product_id"].nunique()) if not df_en_hist.empty else 0,
        "en_sets": int(df_en_hist["en_set_code"].nunique()) if not df_en_hist.empty else 0,
        "en_date_range": f"{df_en_hist['date'].min()} -> {df_en_hist['date'].max()}" if not df_en_hist.empty else "",
        "tickermint_rows": int(len(df_tm)),
        "cardhunt_rows": int(len(df_ch)),
        "errors_sample": errors[:5],
    }
    with open(OUT_DIR / "historical_fetch_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print("\n=== Historical Fetch Summary ===")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch 2-year weekly real JP & EN TCGCSV archives + Macro/Grading datasets.")
    parser.add_argument("--start", default="2025-01-06")
    parser.add_argument("--end", default="2026-12-21")
    parser.add_argument("--step-days", type=int, default=7)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run_fetch(start_date=args.start, end_date=args.end, step_days=args.step_days, workers=args.workers)


if __name__ == "__main__":
    main()
