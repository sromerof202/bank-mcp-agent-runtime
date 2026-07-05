"""Async client for the public SEC EDGAR APIs.

Endpoints used:
  * company_tickers.json  -> ticker <-> CIK mapping
  * data.sec.gov/api/xbrl/companyfacts/CIK##########.json -> XBRL facts
  * data.sec.gov/submissions/CIK##########.json -> filing history
"""
from __future__ import annotations

from typing import Any, Optional

import httpx

from ..settings import get_settings

_TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"

# Cached in-process so we hit SEC once per worker.
_ticker_cache: Optional[list[dict[str, Any]]] = None


def _headers() -> dict[str, str]:
    return {"User-Agent": get_settings().sec_user_agent, "Accept": "application/json"}


async def _get_json(url: str) -> Any:
    async with httpx.AsyncClient(timeout=get_settings().http_timeout_s) as client:
        r = await client.get(url, headers=_headers())
        r.raise_for_status()
        return r.json()


def normalize_cik(cik: str | int) -> str:
    return str(cik).lstrip("Cc").lstrip("Ii").lstrip("Kk").strip().zfill(10)


async def _load_ticker_map() -> list[dict[str, Any]]:
    global _ticker_cache
    if _ticker_cache is None:
        raw = await _get_json(_TICKER_MAP_URL)
        # raw is a dict keyed by row index.
        _ticker_cache = list(raw.values())
    return _ticker_cache


async def resolve_company(name_or_ticker: str) -> Optional[dict[str, Any]]:
    """Resolve a name or ticker to {cik, ticker, title}."""
    rows = await _load_ticker_map()
    q = name_or_ticker.strip().lower()

    # Exact ticker match first (deterministic).
    for row in rows:
        if str(row.get("ticker", "")).lower() == q:
            return _row_to_ref(row)
    # Exact title match.
    for row in rows:
        if str(row.get("title", "")).lower() == q:
            return _row_to_ref(row)
    # Substring on company title.
    for row in rows:
        if q in str(row.get("title", "")).lower():
            return _row_to_ref(row)
    return None


def _row_to_ref(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "cik": normalize_cik(row["cik_str"]),
        "ticker": row.get("ticker"),
        "title": row.get("title"),
    }


async def fetch_company_facts(cik: str) -> dict[str, Any]:
    return await _get_json(_FACTS_URL.format(cik=normalize_cik(cik)))


async def fetch_submissions(cik: str) -> dict[str, Any]:
    return await _get_json(_SUBMISSIONS_URL.format(cik=normalize_cik(cik)))


def filing_url(cik: str, accession: str, primary_doc: Optional[str]) -> str:
    acc_nodash = accession.replace("-", "")
    cik_int = int(normalize_cik(cik))
    base = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}"
    return f"{base}/{primary_doc}" if primary_doc else f"{base}/"
