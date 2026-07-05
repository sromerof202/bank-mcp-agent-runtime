"""MCP-style tool registry.

Exposes tool metadata (name, description, JSON input schema) for GET /tools
and re-exports the callables used by the agent.
"""
from __future__ import annotations

from typing import Any

from .company_tools import (
    get_company_facts,
    get_market_snapshot,
    get_recent_filings,
    search_company,
)
from .metric_tools import calculate_basic_metrics
from .validation_tools import validate_answer

__all__ = [
    "search_company",
    "get_company_facts",
    "get_recent_filings",
    "get_market_snapshot",
    "calculate_basic_metrics",
    "validate_answer",
    "TOOL_SCHEMAS",
]


def _str_prop(desc: str) -> dict[str, Any]:
    return {"type": "string", "description": desc}


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "search_company",
        "description": "Resolve a company name to ticker, CIK and exchange via SEC.",
        "input_schema": {
            "type": "object",
            "properties": {"company_name": _str_prop("Company name or ticker.")},
            "required": ["company_name"],
        },
    },
    {
        "name": "get_company_facts",
        "description": "Fetch structured XBRL fundamentals from the SEC companyfacts API.",
        "input_schema": {
            "type": "object",
            "properties": {"ticker_or_cik": _str_prop("Ticker or CIK.")},
            "required": ["ticker_or_cik"],
        },
    },
    {
        "name": "get_recent_filings",
        "description": "Fetch recent 10-K/10-Q/8-K filing metadata from SEC submissions.",
        "input_schema": {
            "type": "object",
            "properties": {"ticker_or_cik": _str_prop("Ticker or CIK.")},
            "required": ["ticker_or_cik"],
        },
    },
    {
        "name": "get_market_snapshot",
        "description": "Fetch latest price and 52-week range from Stooq.",
        "input_schema": {
            "type": "object",
            "properties": {"ticker": _str_prop("Stock ticker symbol.")},
            "required": ["ticker"],
        },
    },
    {
        "name": "calculate_basic_metrics",
        "description": "Compute revenue trend, asset/liability ratio and margins.",
        "input_schema": {
            "type": "object",
            "properties": {
                "company_facts": {"type": "object"},
                "market_snapshot": {"type": "object"},
            },
            "required": ["company_facts"],
        },
    },
    {
        "name": "generate_research_memo",
        "description": "Synthesize gathered data and metrics into a research memo.",
        "input_schema": {
            "type": "object",
            "properties": {"gathered_data": {"type": "object"}},
            "required": ["gathered_data"],
        },
    },
    {
        "name": "validate_answer",
        "description": "Check the memo for sources, limitations, disclaimer and claims.",
        "input_schema": {
            "type": "object",
            "properties": {
                "memo": {"type": "object"},
                "tool_outputs_present": {"type": "boolean"},
            },
            "required": ["memo"],
        },
    },
]
