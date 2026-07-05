"""Tests for the guardrail validator — the check that a memo is safe to return."""
from __future__ import annotations

from app.schemas import ResearchMemo
from app.tools.validation_tools import validate_answer


def _good_memo() -> ResearchMemo:
    return ResearchMemo(
        summary="Balanced, grounded overview.",
        key_observations=["Revenue up 20%."],
        source_data_used=["SEC EDGAR companyfacts source"],
        limitations=["Prices are delayed."],
    )


def test_good_memo_passes():
    res = validate_answer(_good_memo(), tool_outputs_present=True)
    assert res.passed
    assert res.mentions_sources and res.mentions_limitations
    assert res.has_disclaimer and res.avoids_unsupported_claims
    assert res.issues == []


def test_missing_disclaimer_fails():
    memo = _good_memo()
    memo.disclaimer = ""  # strip the required disclaimer
    res = validate_answer(memo, tool_outputs_present=True)
    assert not res.has_disclaimer
    assert not res.passed
    assert any("disclaimer" in i.lower() for i in res.issues)


def test_no_sources_fails():
    memo = _good_memo()
    memo.source_data_used = []
    res = validate_answer(memo, tool_outputs_present=True)
    assert not res.mentions_sources
    assert not res.passed


def test_unsupported_claim_flagged():
    memo = _good_memo()
    memo.summary = "This is a guaranteed, risk-free investment."
    res = validate_answer(memo, tool_outputs_present=True)
    assert not res.avoids_unsupported_claims
    assert not res.passed


def test_no_tool_outputs_flagged():
    res = validate_answer(_good_memo(), tool_outputs_present=False)
    assert not res.passed
    assert any("tool outputs" in i.lower() for i in res.issues)
