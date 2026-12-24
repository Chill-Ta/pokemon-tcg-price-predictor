"""
Seed all 15,000 Pokémon TCG cards (5,000 TH + 5,000 JP + 5,000 EN) and catalog
metadata from `api/artifacts/*.json` into Supabase PostgreSQL via PostgREST
batch upserts (no Postgres driver required — uses `requests`).

Usage (PowerShell):
    $env:SUPABASE_URL = "https://lhqnufveiwhnmkfcnquc.supabase.co"
    $env:SUPABASE_SERVICE_ROLE_KEY = "<your_secret_or_service_role_key>"
    python model/seed_supabase.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import requests

REPO_DIR = Path(__file__).resolve().parent.parent
ART_DIR = REPO_DIR / "api" / "artifacts"
BATCH_SIZE = 250


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def _upsert_batches(
    session: requests.Session,
    base_url: str,
    table: str,
    on_conflict: str,
    rows: List[Dict[str, Any]],
) -> None:
    url = f"{base_url}/rest/v1/{table}?on_conflict={on_conflict}"
    total = len(rows)
    for start in range(0, total, BATCH_SIZE):
        batch = rows[start : start + BATCH_SIZE]
        resp = session.post(url, json=batch, timeout=60)
        if resp.status_code not in (200, 201, 204):
            raise RuntimeError(f"Upsert failed on {table} [{start}:{start+len(batch)}]: HTTP {resp.status_code} {resp.text[:400]}")
        done = min(start + BATCH_SIZE, total)
        if done % 1000 == 0 or done == total:
            print(f"  {table}: {done:,}/{total:,} rows upserted", flush=True)


def main() -> None:
    _load_env_file(REPO_DIR / ".env")
    _load_env_file(REPO_DIR / "api" / ".env")

    supabase_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.getenv("SUPABASE_SECRET_KEY", "").strip()
    )
    if not supabase_url or not service_key:
        print(
            "ERROR: Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY.\n"
            "Set them in PowerShell or in .env before running:\n"
            '  $env:SUPABASE_URL = "https://lhqnufveiwhnmkfcnquc.supabase.co"\n'
            '  $env:SUPABASE_SERVICE_ROLE_KEY = "<your_service_role_or_secret_key>"\n'
            "  python model/seed_supabase.py"
        )
        sys.exit(1)

    t0 = time.perf_counter()
    session = requests.Session()
    session.headers.update(
        {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        }
    )

    # 1. Thai cards
    th_raw = json.load(open(ART_DIR / "thai_cards_catalog.json", encoding="utf-8"))
    th_rows = []
    th_sets, th_rars = set(), set()
    for c in th_raw:
        sc = str(c.get("set_code", ""))
        rar = str(c.get("rarity", ""))
        if sc:
            th_sets.add(sc)
        if rar:
            th_rars.add(rar)
        summary = {k: v for k, v in c.items() if k != "history"}
        hay = f"{c.get('name_th','')} {c.get('name_en','')} {sc} {c.get('set_name_th','')} {c.get('card_number','')} {rar}".lower()
        th_rows.append(
            {
                "card_uid": str(c["card_uid"]),
                "set_code": sc,
                "set_name_th": str(c.get("set_name_th", "")),
                "series": str(c.get("series", "")),
                "release_date": str(c.get("release_date", "")),
                "name_th": str(c.get("name_th", "")),
                "name_en": str(c.get("name_en", "")),
                "card_number": str(c.get("card_number", "")),
                "rarity": rar,
                "artist": str(c.get("artist", "Unknown") or "Unknown"),
                "image_url": str(c.get("image_url", "")),
                "price_thb": float(c.get("price_thb", 0) or 0),
                "summary": summary,
                "history": c.get("history") or [],
                "search_text": hay,
            }
        )
    print(f"[1/4] Seeding Thai cards ({len(th_rows):,})...", flush=True)
    _upsert_batches(session, supabase_url, "cards_th", "card_uid", th_rows)

    # 2. Japanese cards
    jp_raw = json.load(open(ART_DIR / "jp_cards_catalog.json", encoding="utf-8"))
    jp_rows = []
    jp_sets, jp_rars = set(), set()
    for c in jp_raw:
        sc = str(c.get("jp_set_code", ""))
        rar = str(c.get("rarity", ""))
        if sc:
            jp_sets.add(sc)
        if rar:
            jp_rars.add(rar)
        summary = {k: v for k, v in c.items() if k != "history"}
        hay = f"{c.get('name_en','')} {sc} {c.get('card_number','')} {rar}".lower()
        jp_rows.append(
            {
                "product_id": int(c["product_id"]),
                "jp_set_code": sc,
                "release_date": str(c.get("release_date", "")),
                "name_en": str(c.get("name_en", "")),
                "card_number": str(c.get("card_number", "")),
                "rarity": rar,
                "artist": str(c.get("artist", "Unknown") or "Unknown"),
                "image_url": str(c.get("image_url", "")),
                "price_thb": float(c.get("price_thb", 0) or 0),
                "price_usd": float(c.get("price_usd", 0) or 0),
                "summary": summary,
                "history": c.get("history") or [],
                "search_text": hay,
            }
        )
    print(f"[2/4] Seeding Japanese cards ({len(jp_rows):,})...", flush=True)
    _upsert_batches(session, supabase_url, "cards_jp", "product_id", jp_rows)

    # 3. English cards
    en_raw = json.load(open(ART_DIR / "cards_catalog.json", encoding="utf-8"))
    en_rows = []
    en_sets, en_rars = set(), set()
    en_set_codes: Dict[str, str] = {}
    for c in en_raw:
        col = str(c.get("collection", ""))
        rar = str(c.get("rarity", ""))
        if col:
            en_sets.add(col)
            if col not in en_set_codes:
                cid = str(c.get("card_id", ""))
                pfx = cid.split("-")[0] if "-" in cid else cid
                if pfx:
                    en_set_codes[col] = pfx.upper()
        if rar:
            en_rars.add(rar)
        summary = {k: v for k, v in c.items() if k not in ("history", "features")}
        hay = f"{c.get('name','')} {col} {c.get('series','')} {rar} {c.get('card_id','')}".lower()
        en_rows.append(
            {
                "card_variant_id": str(c["card_variant_id"]),
                "card_id": str(c.get("card_id", "")),
                "collection": col,
                "series": str(c.get("series", "")),
                "release_date": str(c.get("release_date", "")),
                "name": str(c.get("name", "")),
                "rarity": rar,
                "artist": str(c.get("artist", "Unknown") or "Unknown"),
                "images_url": str(c.get("images_url", "")),
                "latest_price_usd": float(c.get("latest_price_usd", 0) or 0),
                "summary": summary,
                "features": c.get("features") or {},
                "history": c.get("history") or [],
                "search_text": hay,
            }
        )
    print(f"[3/4] Seeding English cards ({len(en_rows):,})...", flush=True)
    _upsert_batches(session, supabase_url, "cards_en", "card_variant_id", en_rows)

    # 4. Catalog Metadata
    meta_rows = [
        {"market": "th", "total_cards": len(th_rows), "sets": sorted(th_sets), "rarities": sorted(th_rars), "extra": {}},
        {"market": "jp", "total_cards": len(jp_rows), "sets": sorted(jp_sets), "rarities": sorted(jp_rars), "extra": {}},
        {"market": "en", "total_cards": len(en_rows), "sets": sorted(en_sets), "rarities": sorted(en_rars), "extra": {"set_codes": en_set_codes}},
    ]
    print("[4/4] Seeding catalog_meta...", flush=True)
    _upsert_batches(session, supabase_url, "catalog_meta", "market", meta_rows)

    print(f"\nDONE! Seeded {len(th_rows) + len(jp_rows) + len(en_rows):,} cards into Supabase in {time.perf_counter() - t0:.1f}s.")


if __name__ == "__main__":
    main()
