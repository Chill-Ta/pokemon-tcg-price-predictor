"""
PriceCharting Historic Data Ingester (Multi-Year History + PSA 9 / PSA 10).

Reads one or more CSV files placed in `ml/data/pricecharting/` (e.g., Kaggle
"Pokemon Pricecharting Historic Data" or official PriceCharting CSV exports),
normalizes card names, sets, and grading tiers (Ungraded/Raw, PSA 9, PSA 10),
matches them against `api/artifacts/cards_catalog.json`, and writes
`api/artifacts/pricecharting_psa.json`.

Supported CSV formats (auto-detected):
  1. Wide-format snapshot or time-series CSV:
     - Name columns: name, card_name, product-name, product_name
     - Set columns: set, set_name, console-name, console_name, collection
     - Date column (optional, for multi-year history): date, timestamp, recorded_at
     - Raw/Ungraded: ungraded_price, ungraded, loose-price, loose_price, raw_price
     - PSA 9: psa_9_price, psa9_price, psa9, grade_9_price, grade9_price, graded-price
     - PSA 10: psa_10_price, psa10_price, psa10, grade_10_price, grade10_price, manual-only-price
  2. Long-format time-series CSV:
     - Same name/set/date columns + condition/price_type + price

Usage:
    python ml/ingest_pricecharting.py
    python ml/ingest_pricecharting.py --input-dir ml/data/pricecharting
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR.parent
REPO_DIR = MODEL_DIR.parent
DEFAULT_PC_DIR = MODEL_DIR / "data" / "pricecharting"
CATALOG_PATH = REPO_DIR / "api" / "artifacts" / "cards_catalog.json"
OUT_PATH = REPO_DIR / "api" / "artifacts" / "pricecharting_psa.json"


def _norm(text: str) -> str:
    s = str(text or "").lower().strip()
    s = s.replace("&", " and ")
    s = re.sub(r"^pokemon\s+", "", s)
    s = re.sub(r"#\s*[a-z0-9/]+", " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def _extract_num_from_text(text: str) -> str:
    m = re.search(r"#\s*0*([a-z0-9]+)", str(text or "").lower())
    if m:
        return m.group(1)
    return ""


def _extract_catalog_num(card_id: str) -> str:
    part = card_id.split("-", 1)[1] if "-" in card_id else card_id
    part = part.strip().lower()
    return str(int(part)) if part.isdigit() else part


def _parse_usd(series: pd.Series) -> pd.Series:
    cleaned = series.astype(str).str.replace(r"[$,\s]", "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce")


def _pick_col(df: pd.DataFrame, candidates: List[str]) -> Optional[str]:
    lower_map = {c.lower().strip(): c for c in df.columns}
    for cand in candidates:
        if cand in lower_map:
            return lower_map[cand]
    return None


def _compute_annual_drift(dates: List[str], prices: List[float]) -> Optional[float]:
    if len(prices) < 6:
        return None
    dts = pd.to_datetime(dates, errors="coerce")
    valid = [(d, p) for d, p in zip(dts, prices) if pd.notna(d) and p and p > 0]
    if len(valid) < 6:
        return None
    valid.sort(key=lambda x: x[0])
    span_years = (valid[-1][0] - valid[0][0]).days / 365.25
    if span_years < 0.25:
        return None
    log_ret = float(np.log(valid[-1][1] / valid[0][1]))
    ann = log_ret / span_years
    return round(float(np.clip(ann, -0.15, 0.25)), 4)


def ingest_pricecharting(
    input_dir: Path = DEFAULT_PC_DIR,
    catalog_path: Path = CATALOG_PATH,
    out_path: Path = OUT_PATH,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    input_dir.mkdir(parents=True, exist_ok=True)
    csv_files = sorted(
        p for p in input_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".csv", ".xlsx", ".xls"}
    )

    with open(catalog_path, "r", encoding="utf-8") as f:
        catalog: List[Dict[str, Any]] = json.load(f)

    if not csv_files:
        print(f"[PriceCharting] No CSV files found in {input_dir}")
        return {
            "status": "no_files",
            "inputDir": str(input_dir),
            "matchedCards": 0,
        }

    # Index catalog cards for fast matching
    # (norm_name, norm_set) -> list of card_variant_ids
    # (norm_name, num) -> list of card_variant_ids
    by_name_set: Dict[Tuple[str, str], List[str]] = {}
    by_name_num: Dict[Tuple[str, str], List[str]] = {}
    by_name: Dict[str, List[str]] = {}

    for c in catalog:
        cid = c["card_variant_id"]
        n_name = _norm(c["name"])
        n_set = _norm(c["collection"])
        c_num = _extract_catalog_num(c["card_id"])
        by_name_set.setdefault((n_name, n_set), []).append(cid)
        if c_num:
            by_name_num.setdefault((n_name, c_num), []).append(cid)
        by_name.setdefault(n_name, []).append(cid)

    # Aggregated per catalog card_variant_id:
    # records[cid][date_str] = {"ungraded": float|None, "psa9": float|None, "psa10": float|None}
    records: Dict[str, Dict[str, Dict[str, Optional[float]]]] = {}
    total_rows_read = 0

    for csv_path in csv_files:
        try:
            if csv_path.suffix.lower() in {".xlsx", ".xls"}:
                df = pd.read_excel(csv_path)
            else:
                df = pd.read_csv(csv_path, low_memory=False)
        except Exception as exc:
            print(f"[PriceCharting] Skipping {csv_path.name}: {exc}")
            continue
        if df.empty:
            continue
        total_rows_read += len(df)

        name_col = _pick_col(df, ["product-name", "product_name", "card_name", "name", "title"])
        set_col = _pick_col(df, ["console-name", "console_name", "set_name", "set", "collection", "expansion"])
        num_col = _pick_col(df, ["card_number", "number", "card_num"])
        date_col = _pick_col(df, ["date", "timestamp", "recorded_at", "snapshot_date", "month"])

        cond_col = _pick_col(df, ["condition", "price_type", "grade", "tier"])
        single_price_col = _pick_col(df, ["price", "price_usd", "usd"])

        raw_col = _pick_col(df, ["ungraded_price", "ungraded", "loose-price", "loose_price", "raw_price", "raw"])
        psa9_col = _pick_col(df, ["psa_9_price", "psa9_price", "psa9", "grade_9_price", "grade9_price", "grade-9-price", "graded-price"])
        psa10_col = _pick_col(df, ["psa_10_price", "psa10_price", "psa10", "grade_10_price", "grade10_price", "grade-10-price", "manual-only-price"])

        if not name_col:
            print(f"[PriceCharting] Skipping {csv_path.name}: missing card name column")
            continue

        is_long = bool(cond_col and single_price_col and not (psa9_col or psa10_col))

        dates_s = (
            pd.to_datetime(df[date_col], errors="coerce").dt.strftime("%Y-%m-%d").fillna("latest")
            if date_col
            else pd.Series(["latest"] * len(df))
        )

        if is_long:
            prices_s = _parse_usd(df[single_price_col])
            conds_s = df[cond_col].astype(str).str.lower().str.strip()
        else:
            raw_s = _parse_usd(df[raw_col]) if raw_col else pd.Series([np.nan] * len(df))
            p9_s = _parse_usd(df[psa9_col]) if psa9_col else pd.Series([np.nan] * len(df))
            p10_s = _parse_usd(df[psa10_col]) if psa10_col else pd.Series([np.nan] * len(df))

        for i in range(len(df)):
            raw_name = str(df[name_col].iloc[i])
            n_name = _norm(raw_name)
            if not n_name:
                continue
            n_set = _norm(df[set_col].iloc[i]) if set_col else ""
            c_num = (
                str(df[num_col].iloc[i]).split("/")[0].strip().lower().lstrip("0")
                if num_col and pd.notna(df[num_col].iloc[i])
                else _extract_num_from_text(raw_name)
            )

            matched_cids = by_name_set.get((n_name, n_set))
            if not matched_cids and c_num:
                matched_cids = by_name_num.get((n_name, c_num))
            if not matched_cids and n_name in by_name and len(by_name[n_name]) <= 3:
                matched_cids = by_name[n_name]
            if not matched_cids:
                continue

            dt_key = str(dates_s.iloc[i])

            if is_long:
                val = prices_s.iloc[i]
                if pd.isna(val) or val <= 0:
                    continue
                cond = conds_s.iloc[i]
                tier = None
                if "10" in cond:
                    tier = "psa10"
                elif "9" in cond and "9.5" not in cond:
                    tier = "psa9"
                elif any(k in cond for k in ("ungraded", "raw", "loose")):
                    tier = "ungraded"
                if not tier:
                    continue
                for cid in matched_cids:
                    slot = records.setdefault(cid, {}).setdefault(
                        dt_key, {"ungraded": None, "psa9": None, "psa10": None}
                    )
                    slot[tier] = round(float(val), 2)
            else:
                v_raw = float(raw_s.iloc[i]) if pd.notna(raw_s.iloc[i]) and raw_s.iloc[i] > 0 else None
                v_p9 = float(p9_s.iloc[i]) if pd.notna(p9_s.iloc[i]) and p9_s.iloc[i] > 0 else None
                v_p10 = float(p10_s.iloc[i]) if pd.notna(p10_s.iloc[i]) and p10_s.iloc[i] > 0 else None
                if v_raw is None and v_p9 is None and v_p10 is None:
                    continue
                for cid in matched_cids:
                    slot = records.setdefault(cid, {}).setdefault(
                        dt_key, {"ungraded": None, "psa9": None, "psa10": None}
                    )
                    if v_raw is not None:
                        slot["ungraded"] = round(v_raw, 2)
                    if v_p9 is not None:
                        slot["psa9"] = round(v_p9, 2)
                    if v_p10 is not None:
                        slot["psa10"] = round(v_p10, 2)

    cards_out: Dict[str, Any] = {}
    multiyear_count = 0

    for cid, date_map in records.items():
        dated_keys = sorted(k for k in date_map.keys() if k != "latest")
        ordered_keys = dated_keys + (["latest"] if "latest" in date_map else [])

        # Latest non-null values for each tier
        latest_raw = next((date_map[k]["ungraded"] for k in reversed(ordered_keys) if date_map[k]["ungraded"]), None)
        latest_p9 = next((date_map[k]["psa9"] for k in reversed(ordered_keys) if date_map[k]["psa9"]), None)
        latest_p10 = next((date_map[k]["psa10"] for k in reversed(ordered_keys) if date_map[k]["psa10"]), None)

        # Build multi-year history (cap to ~120 evenly-spaced points for compact JSON)
        hist_points = [
            {
                "date": k,
                "ungraded_usd": date_map[k]["ungraded"],
                "psa9_usd": date_map[k]["psa9"],
                "psa10_usd": date_map[k]["psa10"],
            }
            for k in dated_keys
        ]
        if len(hist_points) >= 12:
            multiyear_count += 1
        if len(hist_points) > 120:
            idxs = np.linspace(0, len(hist_points) - 1, 120, dtype=int)
            hist_points = [hist_points[int(idx)] for idx in idxs]

        raw_dates = [p["date"] for p in hist_points if p["ungraded_usd"]]
        raw_vals = [float(p["ungraded_usd"]) for p in hist_points if p["ungraded_usd"]]
        p9_dates = [p["date"] for p in hist_points if p["psa9_usd"]]
        p9_vals = [float(p["psa9_usd"]) for p in hist_points if p["psa9_usd"]]
        p10_dates = [p["date"] for p in hist_points if p["psa10_usd"]]
        p10_vals = [float(p["psa10_usd"]) for p in hist_points if p["psa10_usd"]]

        cards_out[cid] = {
            "ungradedPriceUsd": latest_raw,
            "psa9PriceUsd": latest_p9,
            "psa10PriceUsd": latest_p10,
            "psa9Multiplier": round(latest_p9 / latest_raw, 2) if (latest_raw and latest_p9) else None,
            "psa10Multiplier": round(latest_p10 / latest_raw, 2) if (latest_raw and latest_p10) else None,
            "annualDriftRaw": _compute_annual_drift(raw_dates, raw_vals),
            "annualDriftPsa9": _compute_annual_drift(p9_dates, p9_vals),
            "annualDriftPsa10": _compute_annual_drift(p10_dates, p10_vals),
            "historyPoints": len(hist_points),
            "historyMultiYear": hist_points,
        }

    payload = {
        "source": "PriceCharting Historic Data (Multi-Year + PSA 9 / PSA 10)",
        "ingestedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "filesProcessed": [p.name for p in csv_files],
        "totalRowsRead": total_rows_read,
        "matchedCards": len(cards_out),
        "multiYearCards": multiyear_count,
        "elapsedSec": round(time.perf_counter() - t0, 2),
        "cards": cards_out,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)

    print(
        f"[PriceCharting] Ingested {len(csv_files)} file(s), matched {len(cards_out)} catalog cards "
        f"({multiyear_count} with multi-year history) in {payload['elapsedSec']}s -> {out_path}"
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest PriceCharting Historic Data CSVs (Multi-Year + PSA 9/10).")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_PC_DIR)
    args = parser.parse_args()
    ingest_pricecharting(input_dir=args.input_dir)


if __name__ == "__main__":
    main()
