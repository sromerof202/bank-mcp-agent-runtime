"""End-to-end tests through the HTTP layer with tools + LLM faked.

Exercises the real FastAPI request path: /chat runs the agent, persists a
trace, and /traces/{id} returns the full record.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_chat_then_trace_roundtrip(fake_tools, ollama_up, temp_db):
    with TestClient(app) as client:
        resp = client.post("/chat", json={"question": "Tell me about AAPL"})
        assert resp.status_code == 200
        body = resp.json()

        # LLM summary used; fundamentals still grounded in tool data.
        assert "LLM-POLISHED-SUMMARY" in body["answer"]
        assert "25.0%" in body["answer"]
        assert body["validation"]["passed"] is True

        trace = client.get(f"/traces/{body['trace_id']}").json()
        assert trace["question"] == "Tell me about AAPL"
        assert "get_company_facts" in trace["selected_tools"]
        assert len(trace["tool_calls"]) >= 5


def test_unknown_trace_returns_404(temp_db):
    with TestClient(app) as client:
        assert client.get("/traces/nope").status_code == 404


def test_chat_stream_emits_sse_events(fake_tools, ollama_up, temp_db):
    with TestClient(app) as client:
        with client.stream(
            "POST", "/chat/stream", json={"question": "Tell me about AAPL"}
        ) as resp:
            assert resp.status_code == 200
            body = "".join(resp.iter_text())
    for event in ("event: plan", "event: tool_result", "event: final", "event: done"):
        assert event in body
