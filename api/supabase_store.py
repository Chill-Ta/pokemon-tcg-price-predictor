"""
Lightweight Supabase PostgREST client for FastAPI.
When `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` (or `SUPABASE_ANON_KEY`) are
configured, FastAPI queries `cards_th`, `cards_jp`, `cards_en`, and `catalog_meta`
directly from Supabase PostgreSQL without holding 15,000 cards in Python RAM.
Falls back cleanly to local JSON if Supabase is unconfigured or empty.
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


class SupabaseCatalogStore:
    def __init__(self) -> None:
        self.url: str = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
        self.api_key: str = (
            os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
            or os.getenv("SUPABASE_ANON_KEY", "").strip()
        )
        self.enabled: bool = bool(self.url and self.api_key)
        self._meta_cache: Dict[str, Dict[str, Any]] = {}

    def _get(self, table: str, params: Dict[str, str], timeout: float = 8.0) -> Optional[List[Dict[str, Any]]]:
        if not self.enabled:
            return None
        qs = urllib.parse.urlencode(params, safe=".,()*:")
        full_url = f"{self.url}/rest/v1/{table}?{qs}"
        req = urllib.request.Request(
            full_url,
            headers={
                "apikey": self.api_key,
                "Authorization": f"Bearer {self.api_key}",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status != 200:
                    return None
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

    def get_meta(self, market: str) -> Optional[Dict[str, Any]]:
        if not self.enabled:
            return None
        if market in self._meta_cache:
            return self._meta_cache[market]
        rows = self._get("catalog_meta", {"market": f"eq.{market}", "select": "market,total_cards,sets,rarities,extra"})
        if rows and len(rows) > 0 and int(rows[0].get("total_cards") or 0) > 0:
            self._meta_cache[market] = rows[0]
            return rows[0]
        return None

    def is_seeded(self, market: str) -> bool:
        return self.get_meta(market) is not None

    def search_thai(self, q: str, set_code: str, rarity: str, limit: int) -> Optional[Tuple[List[Dict[str, Any]], Dict[str, Any]]]:
        meta = self.get_meta("th")
        if not meta:
            return None
        params: Dict[str, str] = {
            "select": "summary",
            "order": "price_thb.desc",
            "limit": str(limit),
        }
        if set_code:
            params["set_code"] = f"ilike.{set_code}"
        if rarity:
            params["rarity"] = f"ilike.{rarity}"
        if q:
            safe_q = q.replace("*", "").replace(",", " ").strip().lower()
            if safe_q:
                params["search_text"] = f"ilike.*{safe_q}*"
        rows = self._get("cards_th", params)
        if rows is None:
            return None
        return [r["summary"] for r in rows], meta

    def get_thai_by_uid(self, card_uid: str) -> Optional[Dict[str, Any]]:
        if not self.is_seeded("th"):
            return None
        rows = self._get("cards_th", {"card_uid": f"eq.{card_uid}", "select": "summary,history", "limit": "1"})
        if not rows:
            return None
        card = dict(rows[0]["summary"])
        card["history"] = rows[0].get("history") or []
        return card

    def search_jp(self, q: str, set_code: str, rarity: str, limit: int) -> Optional[Tuple[List[Dict[str, Any]], Dict[str, Any]]]:
        meta = self.get_meta("jp")
        if not meta:
            return None
        params: Dict[str, str] = {
            "select": "summary",
            "order": "price_thb.desc",
            "limit": str(limit),
        }
        if set_code:
            params["jp_set_code"] = f"ilike.{set_code}"
        if rarity:
            params["rarity"] = f"ilike.{rarity}"
        if q:
            safe_q = q.replace("*", "").replace(",", " ").strip().lower()
            if safe_q:
                params["search_text"] = f"ilike.*{safe_q}*"
        rows = self._get("cards_jp", params)
        if rows is None:
            return None
        return [r["summary"] for r in rows], meta

    def get_jp_by_id(self, product_id: int) -> Optional[Dict[str, Any]]:
        if not self.is_seeded("jp"):
            return None
        rows = self._get("cards_jp", {"product_id": f"eq.{product_id}", "select": "summary,history", "limit": "1"})
        if not rows:
            return None
        card = dict(rows[0]["summary"])
        card["history"] = rows[0].get("history") or []
        return card

    def search_en(self, q: str, set_name: str, rarity: str, limit: int) -> Optional[Tuple[List[Dict[str, Any]], Dict[str, Any]]]:
        meta = self.get_meta("en")
        if not meta:
            return None
        params: Dict[str, str] = {
            "select": "summary,features",
            "order": "latest_price_usd.desc",
            "limit": str(limit),
        }
        if set_name:
            params["collection"] = f"ilike.{set_name}"
        if rarity:
            params["rarity"] = f"ilike.{rarity}"
        if q:
            safe_q = q.replace("*", "").replace(",", " ").strip().lower()
            if safe_q:
                params["search_text"] = f"ilike.*{safe_q}*"
        rows = self._get("cards_en", params)
        if rows is None:
            return None
        out = []
        for r in rows:
            c = dict(r["summary"])
            c["features"] = r.get("features") or {}
            out.append(c)
        return out, meta

    def get_en_by_id(self, card_variant_id: str) -> Optional[Dict[str, Any]]:
        if not self.is_seeded("en"):
            return None
        rows = self._get(
            "cards_en",
            {"card_variant_id": f"eq.{card_variant_id}", "select": "summary,features,history", "limit": "1"},
        )
        if not rows:
            return None
        card = dict(rows[0]["summary"])
        card["features"] = rows[0].get("features") or {}
        card["history"] = rows[0].get("history") or []
        return card
