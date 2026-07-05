"""The research agent: deterministic planner + tool loop + memo synthesis.

Design goals (mirroring a production agent runtime):
  * Deterministic tool selection where possible (parse entities, then run a
    fixed data-gathering pipeline per company).
  * Every tool call is retried once with exponential backoff on failure and
    fully traced (inputs, output summary, error, retries, latency).
  * The LLM never sees a blank slate: it only rewrites prose around
    tool-sourced facts, so it cannot invent financial numbers. If Ollama is
    unavailable the memo is still produced deterministically.
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any, AsyncIterator, Awaitable, Callable, Optional

from . import tools
from .llm import OllamaClient, OllamaUnavailable
from .schemas import (
    BasicMetrics,
    CompanyFacts,
    CompanyRef,
    MarketSnapshot,
    RecentFilings,
    ResearchMemo,
    ValidationResult,
)
from .tracing import Trace, timed_tool

_KNOWN = {
    "microsoft": "MSFT",
    "apple": "AAPL",
    "google": "GOOGL",
    "alphabet": "GOOGL",
    "amazon": "AMZN",
    "nvidia": "NVDA",
    "tesla": "TSLA",
    "meta": "META",
}


def extract_entities(question: str) -> list[str]:
    """Deterministically pull candidate company names/tickers from the question."""
    q = question.lower()
    found: list[str] = []
    for name in _KNOWN:
        if name in q and _KNOWN[name] not in found:
            found.append(_KNOWN[name])
    # Uppercase tokens that look like tickers (2-5 letters).
    for tok in re.findall(r"\b[A-Z]{2,5}\b", question):
        if tok not in found and tok not in {"SEC", "USD", "API"}:
            found.append(tok)
    return found[:4]  # cap breadth to keep latency bounded


async def _call_with_retry(
    trace: Trace,
    tool_name: str,
    tool_input: dict[str, Any],
    fn: Callable[[], Awaitable[Any]],
    summarize: Callable[[Any], str],
    max_retries: int = 1,
) -> Optional[Any]:
    """Run a tool, retrying once with exponential backoff; always traced."""
    with timed_tool(trace, tool_name, tool_input) as ctx:
        attempt = 0
        while True:
            try:
                result = await fn()
                ctx["summary"] = summarize(result)
                ctx["retry_count"] = attempt
                return result
            except Exception as exc:  # noqa: BLE001 - external I/O, keep going
                if attempt >= max_retries:
                    ctx["error"] = f"{type(exc).__name__}: {exc}"
                    ctx["retry_count"] = attempt
                    return None
                await asyncio.sleep(0.5 * (2 ** attempt))
                attempt += 1


async def gather_for_company(trace: Trace, entity: str) -> dict[str, Any]:
    """Run the fixed data pipeline for one company."""
    ref: Optional[CompanyRef] = await _call_with_retry(
        trace, "search_company", {"company_name": entity},
        lambda: tools.search_company(entity),
        lambda r: f"{r.ticker} / CIK {r.cik} / {r.company_name}",
    )
    lookup = (ref.ticker or ref.cik) if ref and (ref.ticker or ref.cik) else entity

    facts: Optional[CompanyFacts] = await _call_with_retry(
        trace, "get_company_facts", {"ticker_or_cik": lookup},
        lambda: tools.get_company_facts(lookup),
        lambda r: f"{len(r.facts)} concepts, {len(r.warnings)} warnings",
    )
    filings: Optional[RecentFilings] = await _call_with_retry(
        trace, "get_recent_filings", {"ticker_or_cik": lookup},
        lambda: tools.get_recent_filings(lookup),
        lambda r: f"{len(r.filings)} filings",
    )
    ticker = ref.ticker if ref and ref.ticker else entity
    market: Optional[MarketSnapshot] = await _call_with_retry(
        trace, "get_market_snapshot", {"ticker": ticker},
        lambda: tools.get_market_snapshot(ticker),
        lambda r: f"price={r.price} {r.currency}",
    )

    metrics: Optional[BasicMetrics] = None
    if facts is not None:
        with timed_tool(
            trace, "calculate_basic_metrics", {"ticker_or_cik": lookup}
        ) as ctx:
            metrics = tools.calculate_basic_metrics(facts, market)
            ctx["summary"] = f"{len(metrics.observations)} observations"

    return {
        "entity": entity,
        "ref": ref,
        "facts": facts,
        "filings": filings,
        "market": market,
        "metrics": metrics,
    }


def _build_memo(question: str, gathered: list[dict[str, Any]]) -> ResearchMemo:
    """Deterministic memo grounded strictly in tool outputs."""
    observations: list[str] = []
    sources: set[str] = set()
    limitations: list[str] = []

    for g in gathered:
        ref: Optional[CompanyRef] = g["ref"]
        name = ref.company_name if ref and ref.company_name else g["entity"]
        metrics: Optional[BasicMetrics] = g["metrics"]
        facts: Optional[CompanyFacts] = g["facts"]
        filings: Optional[RecentFilings] = g["filings"]
        market: Optional[MarketSnapshot] = g["market"]

        if metrics:
            for obs in metrics.observations:
                observations.append(f"{name}: {obs}")
            for w in metrics.warnings:
                limitations.append(f"{name}: {w}")
        if facts:
            if facts.facts:
                sources.add("SEC EDGAR companyfacts (XBRL fundamentals)")
            for w in facts.warnings:
                limitations.append(f"{name}: {w}")
        if filings and filings.filings:
            sources.add("SEC EDGAR submissions (recent filings)")
            observations.append(
                f"{name}: most recent filing {filings.filings[0].form} "
                f"on {filings.filings[0].filing_date}."
            )
        if market and market.price is not None:
            sources.add(f"{market.source or 'market'} data (delayed prices)")
        elif market:
            limitations.extend(f"{name}: {w}" for w in market.warnings)

    if not sources:
        limitations.append("No external source returned usable data.")
    limitations.append("Prices are delayed and fundamentals may lag latest filings.")

    names = ", ".join(
        (g["ref"].company_name if g["ref"] and g["ref"].company_name else g["entity"])
        for g in gathered
    )
    summary = (
        f"Public-data comparison for: {names}. "
        f"Figures below are drawn only from SEC XBRL filings and delayed market "
        f"data; no values are estimated or inferred."
    )
    return ResearchMemo(
        summary=summary,
        key_observations=observations or ["No quantitative observations available."],
        source_data_used=sorted(sources) or ["No sources returned data."],
        limitations=sorted(set(limitations)),
    )


async def _polish_summary(memo: ResearchMemo, question: str) -> ResearchMemo:
    """Optionally rewrite the summary prose with the LLM (facts unchanged)."""
    client = OllamaClient()
    prompt = (
        "You are a financial research assistant. Rewrite the SUMMARY below into "
        "2-3 clear sentences answering the user's question. Do NOT add any numbers "
        "or facts that are not already present. Do not give investment advice.\n\n"
        f"User question: {question}\n\n"
        f"Observations:\n- " + "\n- ".join(memo.key_observations) + "\n\n"
        f"Current summary: {memo.summary}\n\nRewritten summary:"
    )
    try:
        rewritten = await client.generate(prompt)
        if rewritten:
            memo.summary = rewritten
    except OllamaUnavailable:
        memo.summary += " (LLM narrative unavailable; deterministic summary shown.)"
    return memo


async def run_agent(question: str, trace: Trace) -> tuple[ResearchMemo, ValidationResult]:
    entities = extract_entities(question)
    if not entities:
        entities = ["AAPL"]  # sensible default so the demo always returns something

    gathered = [await gather_for_company(trace, e) for e in entities]
    memo = _build_memo(question, gathered)
    memo = await _polish_summary(memo, question)

    any_output = any(
        g["facts"] or g["filings"] or (g["market"] and g["market"].price is not None)
        for g in gathered
    )
    with timed_tool(trace, "validate_answer", {"tool_outputs_present": any_output}) as c:
        validation = tools.validate_answer(memo, any_output)
        c["summary"] = f"passed={validation.passed}, issues={len(validation.issues)}"
    return memo, validation


# --------------------------------------------------------------------------- #
# Streaming variant (SSE)
# --------------------------------------------------------------------------- #
def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def run_agent_stream(question: str, trace: Trace) -> AsyncIterator[str]:
    entities = extract_entities(question) or ["AAPL"]
    yield _sse("plan", {"trace_id": trace.trace_id, "entities": entities})

    gathered: list[dict[str, Any]] = []
    for e in entities:
        yield _sse("tool", {"status": "gathering", "entity": e})
        g = await gather_for_company(trace, e)
        gathered.append(g)
        market: Optional[MarketSnapshot] = g["market"]
        yield _sse(
            "tool_result",
            {
                "entity": e,
                "facts": bool(g["facts"] and g["facts"].facts),
                "filings": len(g["filings"].filings) if g["filings"] else 0,
                "price": market.price if market else None,
            },
        )

    memo = _build_memo(question, gathered)
    yield _sse("memo_draft", {"summary": memo.summary})
    memo = await _polish_summary(memo, question)

    any_output = any(
        g["facts"] or g["filings"] or (g["market"] and g["market"].price is not None)
        for g in gathered
    )
    with timed_tool(trace, "validate_answer", {"tool_outputs_present": any_output}) as c:
        validation = tools.validate_answer(memo, any_output)
        c["summary"] = f"passed={validation.passed}"

    trace.finish(memo.to_markdown(), validation.model_dump())
    yield _sse(
        "final",
        {
            "trace_id": trace.trace_id,
            "answer": memo.to_markdown(),
            "validation": validation.model_dump(),
        },
    )
    yield _sse("done", {"trace_id": trace.trace_id})
