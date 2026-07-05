"""MCP-style company/market tools that wrap the SEC and market clients.

Each tool takes plain kwargs, returns a Pydantic model, and never invents
data: when a field is unavailable it is left None and a warning is added.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from ..schemas import (
    CompanyFacts,
    CompanyRef,
    Filing,
    MarketSnapshot,
    RecentFilings,
)
from . import market_client, sec_client

# XBRL us-gaap concepts we try to extract, mapped to friendly names.
# "flow" concepts are period totals (need ~annual duration); "stock" concepts
# are point-in-time balances (only an "end" date).
_CONCEPTS = {
    "Revenues": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"],
    "NetIncomeLoss": ["NetIncomeLoss"],
    "Assets": ["Assets"],
    "Liabilities": ["Liabilities"],
    "StockholdersEquity": ["StockholdersEquity"],
}
_FLOW_CONCEPTS = {"Revenues", "NetIncomeLoss"}


def _is_annual(item: dict[str, Any]) -> bool:
    """True if an XBRL fact covers a full fiscal year (~365 days)."""
    start, end = item.get("start"), item.get("end")
    if not start or not end:
        return False
    try:
        days = (date.fromisoformat(end) - date.fromisoformat(start)).days
    except ValueError:
        return False
    return 340 <= days <= 380


async def search_company(company_name: str) -> CompanyRef:
    ref = await sec_client.resolve_company(company_name)
    if ref is None:
        return CompanyRef(
            company_name=company_name,
            warnings=[f"No SEC match found for '{company_name}'."],
        )
    return CompanyRef(
        company_name=ref["title"],
        ticker=ref["ticker"],
        cik=ref["cik"],
        exchange=None,  # SEC ticker file does not include exchange.
        warnings=["Exchange not provided by SEC ticker mapping."],
    )


async def _resolve_cik(ticker_or_cik: str) -> tuple[str | None, str | None]:
    q = ticker_or_cik.strip()
    if q.isdigit() or q.lower().startswith("cik"):
        return sec_client.normalize_cik(q), None
    ref = await sec_client.resolve_company(q)
    if ref is None:
        return None, None
    return ref["cik"], ref["title"]


def _extract_facts(raw: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    us_gaap = raw.get("facts", {}).get("us-gaap", {})
    for friendly, candidates in _CONCEPTS.items():
        is_flow = friendly in _FLOW_CONCEPTS
        # Merge all candidate concepts, keeping the largest (consolidated) annual
        # value per fiscal year. This avoids picking a small business segment.
        by_fy: dict[int, dict[str, Any]] = {}
        for concept in candidates:
            node = us_gaap.get(concept)
            if not node:
                continue
            units = node.get("units", {})
            unit_key = next(iter(units), None)
            if unit_key is None:
                continue
            for item in units[unit_key]:
                if item.get("fp") != "FY" or item.get("fy") is None:
                    continue
                if is_flow and not _is_annual(item):
                    continue
                val = item.get("val")
                if not isinstance(val, (int, float)):
                    continue
                fy = item["fy"]
                if fy not in by_fy or val > by_fy[fy]["value"]:
                    by_fy[fy] = {
                        "fy": fy,
                        "value": val,
                        "unit": unit_key,
                        "end": item.get("end"),
                    }
        if by_fy:
            # Keep the most recent 4 fiscal years for a compact trend.
            out[friendly] = sorted(by_fy.values(), key=lambda p: p["fy"])[-4:]
    return out


async def get_company_facts(ticker_or_cik: str) -> CompanyFacts:
    cik, name = await _resolve_cik(ticker_or_cik)
    if cik is None:
        return CompanyFacts(
            ticker_or_cik=ticker_or_cik,
            warnings=[f"Could not resolve '{ticker_or_cik}' to a CIK."],
        )
    raw = await sec_client.fetch_company_facts(cik)
    facts = _extract_facts(raw)
    warnings: list[str] = []
    for friendly in _CONCEPTS:
        if friendly not in facts:
            warnings.append(f"No '{friendly}' data available from SEC XBRL.")
    return CompanyFacts(
        ticker_or_cik=ticker_or_cik,
        entity_name=raw.get("entityName") or name,
        facts=facts,
        warnings=warnings,
    )


async def get_recent_filings(ticker_or_cik: str, limit: int = 5) -> RecentFilings:
    cik, name = await _resolve_cik(ticker_or_cik)
    if cik is None:
        return RecentFilings(
            ticker_or_cik=ticker_or_cik,
            warnings=[f"Could not resolve '{ticker_or_cik}' to a CIK."],
        )
    raw = await sec_client.fetch_submissions(cik)
    recent = raw.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    dates = recent.get("filingDate", [])
    accessions = recent.get("accessionNumber", [])
    docs = recent.get("primaryDocument", [])

    wanted = {"10-K", "10-Q", "8-K"}
    filings: list[Filing] = []
    for i, form in enumerate(forms):
        if form not in wanted:
            continue
        acc = accessions[i] if i < len(accessions) else ""
        doc = docs[i] if i < len(docs) else None
        filings.append(
            Filing(
                form=form,
                filing_date=dates[i] if i < len(dates) else "",
                accession_number=acc,
                primary_document=doc,
                url=sec_client.filing_url(cik, acc, doc),
            )
        )
        if len(filings) >= limit:
            break

    return RecentFilings(
        ticker_or_cik=ticker_or_cik,
        entity_name=raw.get("name") or name,
        filings=filings,
        warnings=[] if filings else ["No 10-K/10-Q/8-K filings found."],
    )


async def get_market_snapshot(ticker: str) -> MarketSnapshot:
    data = await market_client.fetch_market_snapshot(ticker)
    return MarketSnapshot(**data)
