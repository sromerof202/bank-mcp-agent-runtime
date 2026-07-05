"""Tests for SQLite trace logging."""
import os
import tempfile

import pytest


@pytest.fixture()
def temp_db(monkeypatch):
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    monkeypatch.setenv("TRACE_DB_PATH", path)
    # Reset cached settings so the new env var is picked up.
    from app import settings as settings_mod

    settings_mod.get_settings.cache_clear()
    from app import tracing

    tracing.init_db()
    yield tracing
    os.remove(path)


def test_trace_roundtrip(temp_db) -> None:
    tracing = temp_db
    trace = tracing.Trace("Compare MSFT and AAPL")

    with tracing.timed_tool(trace, "search_company", {"company_name": "MSFT"}) as ctx:
        ctx["summary"] = "MSFT / CIK 0000789019"
        ctx["retry_count"] = 1

    validation = {"passed": True, "issues": []}
    trace.finish("final memo text", validation)

    stored = tracing.get_trace(trace.trace_id)
    assert stored is not None
    assert stored["question"] == "Compare MSFT and AAPL"
    assert stored["selected_tools"] == ["search_company"]
    assert stored["final_answer"] == "final memo text"
    assert stored["validation"]["passed"] is True
    assert stored["tool_calls"][0]["retry_count"] == 1
    assert stored["tool_calls"][0]["latency_ms"] >= 0


def test_missing_trace_returns_none(temp_db) -> None:
    assert temp_db.get_trace("does-not-exist") is None
