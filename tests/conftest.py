"""Shared fixtures: deterministic fakes for tools, Ollama and the trace DB.

These let the behavioral tests exercise the real agent loop, tracing, retry and
validation logic without any network or LLM dependency.
"""
from __future__ import annotations

import pytest

from app import agent as agent_mod
from app import tools
from app.llm import OllamaUnavailable
from app.schemas import (
    CompanyFacts,
    CompanyRef,
    Filing,
    MarketSnapshot,
    RecentFilings,
)


def _annual(fy: int, val: float) -> dict:
    return {"fy": fy, "value": val, "unit": "USD", "end": f"{fy}-09-30"}


def make_facts() -> CompanyFacts:
    """Two revenue years so a trend is computable; margin = 90/360 = 25%."""
    return CompanyFacts(
        ticker_or_cik="AAPL",
        entity_name="Apple Inc.",
        facts={
            "Revenues": [_annual(2023, 300.0), _annual(2024, 360.0)],
            "Assets": [_annual(2024, 352.0)],
            "Liabilities": [_annual(2024, 280.0)],
            "NetIncomeLoss": [_annual(2024, 90.0)],
        },
    )


@pytest.fixture
def fake_tools(monkeypatch):
    """Patch the network-backed tools with in-memory fakes."""

    async def search(company_name: str) -> CompanyRef:
        return CompanyRef(company_name="Apple Inc.", ticker="AAPL", cik="0000320193")

    async def facts(ticker_or_cik: str) -> CompanyFacts:
        return make_facts()

    async def filings(ticker_or_cik: str, limit: int = 5) -> RecentFilings:
        return RecentFilings(
            ticker_or_cik=ticker_or_cik,
            entity_name="Apple Inc.",
            filings=[
                Filing(
                    form="10-K",
                    filing_date="2024-11-01",
                    accession_number="0000320193-24-000001",
                    primary_document="aapl.htm",
                    url="https://sec.gov/aapl.htm",
                )
            ],
        )

    async def market(ticker: str) -> MarketSnapshot:
        return MarketSnapshot(
            ticker=ticker,
            price=200.0,
            currency="USD",
            week52_low=150.0,
            week52_high=250.0,
            as_of="2024-11-01",
            source="yahoo-finance",
        )

    monkeypatch.setattr(tools, "search_company", search)
    monkeypatch.setattr(tools, "get_company_facts", facts)
    monkeypatch.setattr(tools, "get_recent_filings", filings)
    monkeypatch.setattr(tools, "get_market_snapshot", market)
    return monkeypatch


@pytest.fixture
def ollama_up(monkeypatch):
    """Fake a working Ollama that rewrites the summary."""

    class _Fake:
        async def generate(self, prompt: str, system: str | None = None) -> str:
            return "LLM-POLISHED-SUMMARY covering the requested companies."

        async def available(self) -> bool:
            return True

    monkeypatch.setattr(agent_mod, "OllamaClient", _Fake)


@pytest.fixture
def ollama_down(monkeypatch):
    """Fake Ollama being unreachable."""

    class _Fake:
        async def generate(self, prompt: str, system: str | None = None) -> str:
            raise OllamaUnavailable("down")

    monkeypatch.setattr(agent_mod, "OllamaClient", _Fake)


@pytest.fixture
def temp_db(monkeypatch, tmp_path):
    """Point the trace DB at a temp file and initialise it."""
    monkeypatch.setenv("TRACE_DB_PATH", str(tmp_path / "traces.db"))
    from app import settings as settings_mod

    settings_mod.get_settings.cache_clear()
    from app import tracing

    tracing.init_db()
    yield tracing
    settings_mod.get_settings.cache_clear()
