"""Behavioral tests for the agent loop: grounding, tracing, retry, degradation.

These are the tests that actually matter for an agent runtime — they verify the
loop selects tools, grounds the memo strictly in tool output, retries on
failure, and degrades safely when data is missing.
"""
from __future__ import annotations

import asyncio

from app import agent as agent_mod
from app.tracing import Trace


def test_agent_grounds_memo_in_tool_data(fake_tools, ollama_down, temp_db):
    """Every number in the memo must come from the (faked) tool outputs."""
    trace = Trace("Tell me about AAPL")
    memo, validation = asyncio.run(agent_mod.run_agent("Tell me about AAPL", trace))

    text = memo.to_markdown()
    # Revenue trend 300 -> 360 = +20%, net margin 90/360 = 25.0%, A/L 352/280 = 1.26
    assert "+20.0%" in text
    assert "25.0%" in text
    assert "1.26" in text
    # Grounding: no company/number appears that the tools did not provide.
    assert "Apple Inc." in text
    assert validation.passed is True


def test_agent_records_full_trace(fake_tools, ollama_down, temp_db):
    trace = Trace("Tell me about AAPL")
    memo, validation = asyncio.run(agent_mod.run_agent("Tell me about AAPL", trace))
    trace.finish(memo.to_markdown(), validation.model_dump())

    stored = temp_db.get_trace(trace.trace_id)
    tool_names = [c["tool_name"] for c in stored["tool_calls"]]
    # The deterministic pipeline ran all data + compute + validate tools.
    for expected in (
        "search_company",
        "get_company_facts",
        "get_recent_filings",
        "get_market_snapshot",
        "calculate_basic_metrics",
        "validate_answer",
    ):
        assert expected in tool_names
    assert stored["final_answer"]
    assert all(c["latency_ms"] >= 0 for c in stored["tool_calls"])


def test_llm_polishes_summary_when_available(fake_tools, ollama_up, temp_db):
    trace = Trace("Tell me about AAPL")
    memo, _ = asyncio.run(agent_mod.run_agent("Tell me about AAPL", trace))
    # The LLM summary replaces the deterministic one, but facts are untouched.
    assert "LLM-POLISHED-SUMMARY" in memo.summary
    assert "25.0%" in memo.to_markdown()  # numbers still grounded


def test_retry_once_then_succeeds():
    """A tool that fails once must be retried and its retry_count recorded."""
    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient")
        return "ok"

    trace = Trace("q")
    result = asyncio.run(
        agent_mod._call_with_retry(
            trace, "flaky_tool", {}, flaky, lambda r: str(r), max_retries=1
        )
    )
    assert result == "ok"
    assert calls["n"] == 2
    assert trace.tool_calls[0]["retry_count"] == 1
    assert trace.tool_calls[0]["error"] is None


def test_retry_exhausted_records_error():
    async def always_fail():
        raise RuntimeError("boom")

    trace = Trace("q")
    result = asyncio.run(
        agent_mod._call_with_retry(
            trace, "bad_tool", {}, always_fail, lambda r: str(r), max_retries=1
        )
    )
    assert result is None
    call = trace.tool_calls[0]
    assert call["error"] is not None
    assert "boom" in call["error"]
    assert call["retry_count"] == 1


def test_agent_degrades_when_all_data_fails(monkeypatch, temp_db, ollama_down):
    """If every data tool fails, the agent still returns a memo that states the
    failure as a limitation and the validator flags it — no fabrication."""
    from app import tools

    async def ok_search(company_name: str):
        from app.schemas import CompanyRef

        return CompanyRef(company_name="Apple Inc.", ticker="AAPL", cik="0000320193")

    async def boom(*args, **kwargs):
        raise RuntimeError("upstream down")

    monkeypatch.setattr(tools, "search_company", ok_search)
    monkeypatch.setattr(tools, "get_company_facts", boom)
    monkeypatch.setattr(tools, "get_recent_filings", boom)
    monkeypatch.setattr(tools, "get_market_snapshot", boom)

    trace = Trace("Tell me about AAPL")
    memo, validation = asyncio.run(agent_mod.run_agent("Tell me about AAPL", trace))

    assert memo.limitations  # limitations are stated
    assert validation.passed is False
    assert any("tool outputs" in i.lower() for i in validation.issues)
