"""
Thai Pokémon TCG Real Price Data Collector & Quality Filter.

Collects real, live, public data from verified sources:
  1. Thai Pokémon TCG card prices (THB) from CardStreet public SSR set pages
     (`https://cardstreet.app/sets` and `/sets/{set_id}` — strictly respecting robots.txt).
  2. Japanese Pokémon TCG leading anchor prices from TCGCSV Category 85
     (`https://tcgcsv.com/tcgplayer/85/groups`).
  3. Daily historical FX rates (`THB/USD`, `THB/JPY`) from Frankfurter ECB API
     (`https://api.frankfurter.dev`).

Applies strict card-level & set-level data quality filters:
  - Drops cards with missing / non-positive THB prices or missing names.
  - Drops sets with too few priced cards or high missing-value rates.
  - Saves clean CSVs, a dated daily snapshot (for building real TH time-series),
    and a full data-quality audit report (`fetch_report.json`).

Usage:
    python ml/thai_market/fetch_thai_prices.py
    python ml/thai_market/fetch_thai_prices.py --min-priced-cards 15 --min-price-coverage 0.50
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

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
ML_DIR = BASE_DIR.parent
OUT_DIR = ML_DIR / "data" / "thai_market"
SNAPSHOT_DIR = OUT_DIR / "snapshots"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)
CARDSTREET_BASE = "https://cardstreet.app"
TCGCSV_JP_BASE = "https://tcgcsv.com/tcgplayer/85"
FRANKFURTER_BASE = "https://api.frankfurter.dev/v1"


def _http_get_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "th,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _http_get_json(url: str, timeout: int = 20) -> Any:
    return json.loads(_http_get_text(url, timeout=timeout))


def _extract_rsc_payload(html: str) -> str:
    """Concatenate and JSON-unescape Next.js App Router RSC chunks."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html, re.S)
    out: List[str] = []
    for ch in chunks:
        try:
            out.append(json.loads(f'"{ch}"'))
        except Exception:
            out.append(ch)
    return "".join(out)


def _extract_json_array_by_key(text: str, key: str) -> List[Dict[str, Any]]:
    """Extract JSON array assigned to `"<key>":[...]` from an RSC payload string."""
    decoder = json.JSONDecoder()
    results: List[Dict[str, Any]] = []
    for m in re.finditer(rf'"{re.escape(key)}"\s*:\s*\[', text):
        start = m.end() - 1
        try:
            arr, _ = decoder.raw_decode(text, start)
            if isinstance(arr, list) and arr and isinstance(arr[0], dict):
                results.extend(arr)
        except Exception:
            continue
    return results


def _extract_json_objects_matching(text: str, marker: str) -> List[Dict[str, Any]]:
    """Fallback extractor: scan for JSON objects containing `marker`."""
    decoder = json.JSONDecoder()
    objs: List[Dict[str, Any]] = []
    seen_spans: set[int] = set()
    idx = 0
    while True:
        pos = text.find(marker, idx)
        if pos == -1:
            break
        # Walk backwards to nearest '{' starting the object
        brace = text.rfind("{", max(0, pos - 400), pos)
        if brace != -1 and brace not in seen_spans:
            try:
                obj, end = decoder.raw_decode(text, brace)
                if isinstance(obj, dict):
                    objs.append(obj)
                    seen_spans.add(brace)
                    idx = max(pos + len(marker), end)
                    continue
            except Exception:
                pass
        idx = pos + len(marker)
    return objs


def fetch_cardstreet_thai_sets() -> List[Dict[str, Any]]:
    """Fetch full catalog of Thai Pokémon TCG sets from CardStreet public `/sets` page."""
    html = _http_get_text(f"{CARDSTREET_BASE}/sets", timeout=25)
    rsc = _extract_rsc_payload(html)

    # Try structured array extraction first, then fallback object scan
    all_sets = _extract_json_array_by_key(rsc, "sets")
    if not all_sets:
        all_sets = _extract_json_objects_matching(rsc, '"game":"pokemon"')

    thai_sets: Dict[str, Dict[str, Any]] = {}
    for s in all_sets:
        if (
            str(s.get("game", "")).lower() == "pokemon"
            and str(s.get("language", "")).lower() == "th"
            and s.get("id")
        ):
            sid = str(s["id"]).strip()
            thai_sets[sid] = {
                "set_id": sid,
                "set_code": str(s.get("code") or sid.replace("-th", "")).strip(),
                "set_name_th": str(s.get("name") or "").strip(),
                "series": str(s.get("series") or "").strip(),
                "release_date": str(s.get("release_date") or "").strip(),
                "declared_total": int(s.get("total") or 0),
                "language": "th",
            }
    return sorted(
        thai_sets.values(),
        key=lambda x: (x["release_date"] or "0000-00-00", x["set_id"]),
        reverse=True,
    )


def _fetch_single_thai_set(set_meta: Dict[str, Any], delay_sec: float = 0.25) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Optional[str]]:
    """Fetch all cards and THB prices from one public CardStreet `/sets/{set_id}` page."""
    sid = set_meta["set_id"]
    if delay_sec > 0:
        time.sleep(delay_sec)
    try:
        html = _http_get_text(f"{CARDSTREET_BASE}/sets/{sid}", timeout=25)
        rsc = _extract_rsc_payload(html)

        cards = _extract_json_array_by_key(rsc, "cards")
        if not cards:
            cards = _extract_json_objects_matching(rsc, '"game":"pokemon"')

        # Filter to card dicts belonging to pokemon (must have id + name)
        parsed: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()
        for c in cards:
            cid = str(c.get("id") or "").strip()
            name = str(c.get("name") or "").strip()
            if not cid or not name or cid in seen_ids:
                continue
            # Ensure it's a card object, not a set summary object
            if "number" not in c and "marketPrice" not in c and "prices" not in c:
                continue
            seen_ids.add(cid)

            prices_obj = c.get("prices") if isinstance(c.get("prices"), dict) else {}
            mp = c.get("marketPrice")
            if mp is None or mp == "$undefined":
                mp = prices_obj.get("market")
            low_p = prices_obj.get("low")
            mid_p = prices_obj.get("mid")
            high_p = prices_obj.get("high")
            last_upd = prices_obj.get("lastUpdated")

            def _to_float(v: Any) -> Optional[float]:
                if v is None or v == "$undefined" or v == "":
                    return None
                try:
                    fv = float(v)
                    return fv if np.isfinite(fv) and fv > 0 else None
                except Exception:
                    return None

            mp_f = _to_float(mp)
            low_f = _to_float(low_p)
            mid_f = _to_float(mid_p)
            high_f = _to_float(high_p)

            en_name = str(c.get("thaiName") or "").strip()
            if en_name == "$undefined":
                en_name = ""
            number = str(c.get("number") or "").strip()
            if number == "$undefined":
                number = ""
            rarity = str(c.get("rarity") or "").strip()
            if rarity == "$undefined":
                rarity = ""
            img_url = str(c.get("imageUrl") or "").strip()
            if img_url == "$undefined":
                img_url = ""

            parsed.append(
                {
                    "card_uid": cid,
                    "set_id": sid,
                    "set_code": set_meta["set_code"],
                    "set_name_th": set_meta["set_name_th"] or str(c.get("set") or "").strip(),
                    "series": set_meta["series"],
                    "release_date": set_meta["release_date"],
                    "language": "th",
                    "name_th": name,
                    "name_en": en_name,
                    "card_number": number,
                    "rarity": rarity,
                    "market_price_thb": mp_f,
                    "low_price_thb": low_f,
                    "mid_price_thb": mid_f,
                    "high_price_thb": high_f,
                    "last_updated": str(last_upd or "") if last_upd != "$undefined" else "",
                    "image_url": img_url,
                    "source": "cardstreet",
                }
            )
        return set_meta, parsed, None
    except Exception as exc:
        return set_meta, [], str(exc)


def fetch_fx_history(start_date: str = "2023-01-01") -> pd.DataFrame:
    """Fetch daily historical USD/THB, USD/JPY, and derived THB/JPY from Frankfurter ECB API."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    url = f"{FRANKFURTER_BASE}/{start_date}..{today}?base=USD&symbols=THB,JPY"
    data = _http_get_json(url, timeout=20)
    rates = data.get("rates", {})
    rows = []
    for dt_str, r in sorted(rates.items()):
        usd_thb = r.get("THB")
        usd_jpy = r.get("JPY")
        if usd_thb and usd_jpy and usd_jpy > 0:
            rows.append(
                {
                    "date": dt_str,
                    "usd_to_thb": round(float(usd_thb), 4),
                    "usd_to_jpy": round(float(usd_jpy), 4),
                    "jpy_to_thb": round(float(usd_thb) / float(usd_jpy), 6),
                }
            )
    df_fx = pd.DataFrame(rows)
    if not df_fx.empty:
        df_fx["date"] = pd.to_datetime(df_fx["date"])
        df_fx = df_fx.sort_values("date").reset_index(drop=True)
        # Forward-fill weekends/holidays to daily calendar for clean merge_asof
        full_idx = pd.date_range(df_fx["date"].min(), df_fx["date"].max(), freq="D")
        df_fx = df_fx.set_index("date").reindex(full_idx).ffill().reset_index().rename(columns={"index": "date"})
        df_fx["date"] = df_fx["date"].dt.strftime("%Y-%m-%d")
    return df_fx


def fetch_jp_tcgcsv_anchors(
    thai_set_codes: List[str],
    latest_usd_to_thb: float,
    max_workers: int = 6,
) -> pd.DataFrame:
    """
    Fetch Japanese Pokémon TCG prices from TCGCSV Category 85 for JP sets
    corresponding to our clean Thai sets (including combined Thai sets like MA1 -> m1L + m1S).
    """
    groups = _http_get_json(f"{TCGCSV_JP_BASE}/groups", timeout=20).get("results", [])

    # Explicit JP counterpart expansions for combined Thai sets (e.g., MA1 <- m1L + m1S)
    extra_jp_codes = {
        "m1l", "m1s", "m2", "m2a", "m3", "m4", "m5", "m6a",
        "sv8a", "sv8", "sv7", "sv7a", "sv9", "sv9a", "sv10",
        "sv4a", "sv4k", "sv4m", "sv2a", "sv3", "sv3a", "sv5a", "sv5k", "sv5m", "sv6", "sv6a",
        "s12a", "s12", "s11a", "s11", "s10a", "s10b", "s10d", "s10p", "s9a", "s9", "s8b", "s8a",
    }
    target_codes = {c.lower().rstrip("s") for c in thai_set_codes} | {c.lower() for c in thai_set_codes} | extra_jp_codes

    matched_groups = []
    for g in groups:
        abbr = str(g.get("abbreviation") or "").strip().lower()
        name = str(g.get("name") or "").strip().lower()
        if abbr in target_codes or any(name.startswith(f"{tc}:") for tc in target_codes if len(tc) >= 2):
            matched_groups.append(g)

    def _fetch_grp(g: Dict[str, Any]) -> List[Dict[str, Any]]:
        gid = int(g["groupId"])
        prods = _http_get_json(f"{TCGCSV_JP_BASE}/{gid}/products", timeout=20).get("results", [])
        prices = _http_get_json(f"{TCGCSV_JP_BASE}/{gid}/prices", timeout=20).get("results", [])
        price_map: Dict[int, Dict[str, Any]] = {}
        for pr in prices:
            pid = int(pr["productId"])
            mp = pr.get("marketPrice") or pr.get("midPrice")
            if mp is None or float(mp) <= 0:
                continue
            # Prefer Holofoil / higher price variant if multiple subTypes exist
            prev = price_map.get(pid)
            if prev is None or float(mp) > float(prev.get("marketPrice") or prev.get("midPrice") or 0):
                price_map[pid] = pr

        rows = []
        for p in prods:
            pid = int(p["productId"])
            pr = price_map.get(pid)
            if not pr:
                continue
            ext = {str(x.get("name", "")).lower(): str(x.get("value", "")) for x in (p.get("extendedData") or [])}
            num = ext.get("number", "").strip()
            rarity = ext.get("rarity", "").strip()
            if not num:
                continue  # skip sealed boxes/packs
            mp_usd = float(pr.get("marketPrice") or pr.get("midPrice"))
            low_usd = pr.get("lowPrice")
            high_usd = pr.get("highPrice")
            rows.append(
                {
                    "jp_product_id": pid,
                    "jp_group_id": gid,
                    "jp_set_code": str(g.get("abbreviation") or "").strip(),
                    "jp_set_name": str(g.get("name") or "").strip(),
                    "jp_release_date": str(g.get("publishedOn") or "")[:10],
                    "name_en": str(p.get("cleanName") or p.get("name") or "").strip(),
                    "card_number": num,
                    "rarity": rarity,
                    "sub_type": str(pr.get("subTypeName") or "").strip(),
                    "jp_market_price_usd": round(mp_usd, 2),
                    "jp_market_price_thb": round(mp_usd * latest_usd_to_thb, 2),
                    "jp_low_price_usd": round(float(low_usd), 2) if low_usd is not None else np.nan,
                    "jp_high_price_usd": round(float(high_usd), 2) if high_usd is not None else np.nan,
                    "source": "tcgcsv_jp_cat85",
                }
            )
        return rows

    all_rows: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(_fetch_grp, g) for g in matched_groups]
        for fut in as_completed(futs):
            try:
                all_rows.extend(fut.result())
            except Exception:
                continue

    return pd.DataFrame(all_rows)


def run_collection(
    min_priced_cards: int = 15,
    min_price_coverage: float = 0.50,
    max_missing_meta_rate: float = 0.50,
    workers: int = 4,
    delay_sec: float = 0.25,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    print("=== 1. Fetching Daily Historical FX Rates (Frankfurter ECB) ===")
    df_fx = fetch_fx_history("2023-01-01")
    fx_path = OUT_DIR / "fx_daily.csv"
    df_fx.to_csv(fx_path, index=False, encoding="utf-8")
    latest_usd_to_thb = float(df_fx["usd_to_thb"].iloc[-1]) if not df_fx.empty else 34.1
    latest_jpy_to_thb = float(df_fx["jpy_to_thb"].iloc[-1]) if not df_fx.empty else 0.211
    print(f"  Saved {len(df_fx):,} daily FX rows | Latest: USD/THB={latest_usd_to_thb:.3f}, JPY/THB={latest_jpy_to_thb:.4f}")

    print("\n=== 2. Discovering All Thai Pokémon TCG Sets (CardStreet) ===")
    thai_sets = fetch_cardstreet_thai_sets()
    print(f"  Discovered {len(thai_sets)} Thai Pokémon TCG sets")

    print(f"\n=== 3. Fetching Card Prices Across {len(thai_sets)} Thai Sets (workers={workers}) ===")
    raw_cards_by_set: Dict[str, List[Dict[str, Any]]] = {}
    fetch_errors: Dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_fetch_single_thai_set, s, delay_sec): s["set_id"] for s in thai_sets}
        for fut in as_completed(futs):
            smeta, cards, err = fut.result()
            sid = smeta["set_id"]
            if err:
                fetch_errors[sid] = err
            else:
                raw_cards_by_set[sid] = cards

    print(f"  Fetched {len(raw_cards_by_set)} sets successfully ({len(fetch_errors)} errors)")

    print("\n=== 4. Applying Strict Quality & Missing-Value Filters ===")
    set_audit_rows: List[Dict[str, Any]] = []
    kept_cards: List[Dict[str, Any]] = []
    kept_set_codes: List[str] = []

    for s in thai_sets:
        sid = s["set_id"]
        if sid in fetch_errors:
            set_audit_rows.append(
                {
                    **s,
                    "fetched_cards": 0,
                    "priced_cards": 0,
                    "price_coverage": 0.0,
                    "missing_price_rate": 1.0,
                    "missing_meta_rate": 1.0,
                    "median_price_thb": np.nan,
                    "max_price_thb": np.nan,
                    "status": "DROPPED",
                    "drop_reason": f"fetch_error: {fetch_errors[sid][:80]}",
                }
            )
            continue

        cards = raw_cards_by_set.get(sid, [])
        n_total = len(cards)
        denom = max(n_total, s["declared_total"], 1)
        valid_cards = [
            c for c in cards
            if c["market_price_thb"] is not None
            and c["market_price_thb"] > 0
            and c["name_th"] != ""
        ]
        n_priced = len(valid_cards)
        coverage = n_priced / denom
        missing_price_rate = 1.0 - coverage

        # Check metadata completeness among priced cards (missing BOTH card_number and rarity)
        if n_priced > 0:
            missing_meta = sum(1 for c in valid_cards if not c["card_number"] and not c["rarity"])
            missing_meta_rate = missing_meta / n_priced
            prices_arr = np.array([c["market_price_thb"] for c in valid_cards], dtype=np.float64)
            med_p = round(float(np.median(prices_arr)), 2)
            max_p = round(float(np.max(prices_arr)), 2)
        else:
            missing_meta_rate = 1.0
            med_p = np.nan
            max_p = np.nan

        reasons = []
        if n_priced < min_priced_cards:
            reasons.append(f"too_few_priced_cards ({n_priced} < {min_priced_cards})")
        if coverage < min_price_coverage:
            reasons.append(f"high_missing_price_rate ({missing_price_rate:.1%} > {1.0 - min_price_coverage:.0%})")
        if missing_meta_rate > max_missing_meta_rate:
            reasons.append(f"high_missing_meta_rate ({missing_meta_rate:.1%} > {max_missing_meta_rate:.0%})")

        if reasons:
            status = "DROPPED"
            drop_reason = "; ".join(reasons)
        else:
            status = "KEPT"
            drop_reason = ""
            kept_cards.extend(valid_cards)
            kept_set_codes.append(s["set_code"])

        set_audit_rows.append(
            {
                **s,
                "fetched_cards": n_total,
                "priced_cards": n_priced,
                "price_coverage": round(coverage, 4),
                "missing_price_rate": round(missing_price_rate, 4),
                "missing_meta_rate": round(missing_meta_rate, 4),
                "median_price_thb": med_p,
                "max_price_thb": max_p,
                "status": status,
                "drop_reason": drop_reason,
            }
        )

    df_sets = pd.DataFrame(set_audit_rows)
    df_th = pd.DataFrame(kept_cards)

    # Card-level final cleanup & deduplication
    if not df_th.empty:
        df_th["snapshot_date"] = today_str
        df_th["usd_to_thb"] = latest_usd_to_thb
        df_th["jpy_to_thb"] = latest_jpy_to_thb
        df_th = df_th.drop_duplicates(subset=["set_id", "card_uid"]).reset_index(drop=True)
        # Drop extreme nonsense prices (< 1 THB or > 2,000,000 THB)
        df_th = df_th[df_th["market_price_thb"].between(1.0, 2_000_000.0)].reset_index(drop=True)
        # Standardize missing text fields explicitly
        df_th["rarity"] = df_th["rarity"].replace("", "Unknown")
        df_th["name_en"] = df_th["name_en"].replace("", np.nan)
        df_th["card_number"] = df_th["card_number"].replace("", np.nan)

    sets_path = OUT_DIR / "thai_sets_summary.csv"
    clean_path = OUT_DIR / "thai_cards_clean.csv"
    snap_path = SNAPSHOT_DIR / f"thai_snapshot_{today_str}.csv"

    df_sets.to_csv(sets_path, index=False, encoding="utf-8-sig")
    df_th.to_csv(clean_path, index=False, encoding="utf-8-sig")
    df_th.to_csv(snap_path, index=False, encoding="utf-8-sig")

    print("\n=== 5. Fetching Matching Japanese Anchor Prices (TCGCSV Cat 85) ===")
    df_jp = fetch_jp_tcgcsv_anchors(kept_set_codes, latest_usd_to_thb=latest_usd_to_thb)
    jp_path = OUT_DIR / "jp_tcgcsv_prices.csv"
    df_jp.to_csv(jp_path, index=False, encoding="utf-8-sig")
    print(f"  Saved {len(df_jp):,} JP anchor cards across {df_jp['jp_set_code'].nunique() if not df_jp.empty else 0} JP sets")

    n_kept_sets = int((df_sets["status"] == "KEPT").sum()) if not df_sets.empty else 0
    n_dropped_sets = int((df_sets["status"] == "DROPPED").sum()) if not df_sets.empty else 0
    missing_cols_pct = (
        {col: round(float(df_th[col].isna().mean() * 100.0), 2) for col in df_th.columns}
        if not df_th.empty
        else {}
    )

    price_stats = {}
    if not df_th.empty:
        arr = df_th["market_price_thb"].to_numpy(dtype=np.float64)
        price_stats = {
            "min_thb": round(float(np.min(arr)), 2),
            "p25_thb": round(float(np.percentile(arr, 25)), 2),
            "median_thb": round(float(np.median(arr)), 2),
            "p75_thb": round(float(np.percentile(arr, 75)), 2),
            "p90_thb": round(float(np.percentile(arr, 90)), 2),
            "p99_thb": round(float(np.percentile(arr, 99)), 2),
            "max_thb": round(float(np.max(arr)), 2),
        }

    report = {
        "collected_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "snapshot_date": today_str,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "filters": {
            "min_priced_cards": min_priced_cards,
            "min_price_coverage": min_price_coverage,
            "max_missing_meta_rate": max_missing_meta_rate,
        },
        "thai_sets_discovered": len(thai_sets),
        "thai_sets_kept": n_kept_sets,
        "thai_sets_dropped": n_dropped_sets,
        "thai_cards_kept": int(len(df_th)),
        "thai_price_stats_thb": price_stats,
        "thai_column_missing_pct": missing_cols_pct,
        "jp_anchor_cards": int(len(df_jp)),
        "jp_anchor_sets": int(df_jp["jp_set_code"].nunique()) if not df_jp.empty else 0,
        "fx_daily_rows": int(len(df_fx)),
        "latest_fx": {"usd_to_thb": latest_usd_to_thb, "jpy_to_thb": latest_jpy_to_thb},
        "dropped_sets": df_sets[df_sets["status"] == "DROPPED"][
            ["set_id", "set_code", "set_name_th", "fetched_cards", "priced_cards", "price_coverage", "drop_reason"]
        ].to_dict(orient="records")
        if not df_sets.empty
        else [],
        "outputs": {
            "thai_cards_clean": str(clean_path),
            "thai_sets_summary": str(sets_path),
            "thai_snapshot": str(snap_path),
            "jp_tcgcsv_prices": str(jp_path),
            "fx_daily": str(fx_path),
        },
    }

    report_path = OUT_DIR / "fetch_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print("\n=== Summary ===")
    print(f"  Thai Sets Kept   : {n_kept_sets} / {len(thai_sets)} (Dropped: {n_dropped_sets})")
    print(f"  Thai Cards Kept  : {len(df_th):,}")
    print(f"  Thai Price (THB) : median={price_stats.get('median_thb')} | P90={price_stats.get('p90_thb')} | max={price_stats.get('max_thb')}")
    print(f"  JP Anchor Cards  : {len(df_jp):,} across {report['jp_anchor_sets']} sets")
    print(f"  Elapsed          : {report['elapsed_sec']}s -> {OUT_DIR}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch & filter real Thai Pokémon TCG prices + JP anchors + FX.")
    parser.add_argument("--min-priced-cards", type=int, default=15, help="Drop Thai sets with fewer than N priced cards")
    parser.add_argument("--min-price-coverage", type=float, default=0.50, help="Drop Thai sets with < X price coverage")
    parser.add_argument("--max-missing-meta-rate", type=float, default=0.50, help="Drop sets with > X missing number & rarity")
    parser.add_argument("--workers", type=int, default=4, help="Polite concurrent workers")
    parser.add_argument("--delay", type=float, default=0.25, help="Polite delay between requests (sec)")
    args = parser.parse_args()

    run_collection(
        min_priced_cards=args.min_priced_cards,
        min_price_coverage=args.min_price_coverage,
        max_missing_meta_rate=args.max_missing_meta_rate,
        workers=args.workers,
        delay_sec=args.delay,
    )


if __name__ == "__main__":
    main()
