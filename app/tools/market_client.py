"""Market price data via the public Yahoo Finance chart API.

Yahoo's chart endpoint is keyless and returns latest price plus a 52-week
range in its ``meta`` block. Stooq is kept as a CSV fallback. Neither requires
a manually downloaded dataset. All failures degrade to a warning, never a
fabricated price.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from ..settings import get_settings

_YAHOO_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1y&interval=1d"
)
_STOOQ_URL = "https://stooq.com/q/d/l/?s={sym}&i=d"
_UA = {"User-Agent": "Mozilla/5.0 (compatible; linqalpha-style-mcp-agent/0.1)"}


async def _yahoo(ticker: str) -> Optional[dict[str, Any]]:
    url = _YAHOO_URL.format(sym=ticker.strip().upper())
    async with httpx.AsyncClient(timeout=get_settings().http_timeout_s) as client:
        r = await client.get(url, headers=_UA)
        r.raise_for_status()
        result = (r.json().get("chart", {}).get("result") or [None])[0]
    if not result:
        return None
    meta = result.get("meta", {})
    price = meta.get("regularMarketPrice")
    if price is None:
        return None
    ts = meta.get("regularMarketTime")
    as_of = (
        datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else None
    )
    return {
        "ticker": ticker,
        "price": float(price),
        "currency": meta.get("currency"),
        "week52_low": meta.get("fiftyTwoWeekLow"),
        "week52_high": meta.get("fiftyTwoWeekHigh"),
        "as_of": as_of,
        "source": "yahoo-finance",
        "warnings": [],
    }


async def _stooq(ticker: str) -> Optional[dict[str, Any]]:
    t = ticker.strip().lower()
    sym = t if "." in t else f"{t}.us"
    async with httpx.AsyncClient(timeout=get_settings().http_timeout_s) as client:
        r = await client.get(_STOOQ_URL.format(sym=sym), headers=_UA)
        r.raise_for_status()
        rows = list(csv.DictReader(io.StringIO(r.text)))
    if not rows or "Close" not in rows[0]:
        return None
    closes = [float(x["Close"]) for x in rows if _is_float(x.get("Close"))]
    last = rows[-1]
    if not _is_float(last.get("Close")):
        return None
    return {
        "ticker": ticker,
        "price": float(last["Close"]),
        "currency": "USD",
        "week52_low": min(closes) if closes else None,
        "week52_high": max(closes) if closes else None,
        "as_of": last.get("Date"),
        "source": "stooq",
        "warnings": [],
    }


def _is_float(value: Any) -> bool:
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


async def fetch_market_snapshot(ticker: str) -> dict[str, Any]:
    """Return latest price and 52-week range, trying Yahoo then Stooq."""
    for provider in (_yahoo, _stooq):
        try:
            data = await provider(ticker)
            if data:
                return data
        except httpx.HTTPError:
            continue
    return {
        "ticker": ticker,
        "warnings": ["No market data available from Yahoo Finance or Stooq."],
    }
