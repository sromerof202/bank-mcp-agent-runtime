"""Tests validating the exposed tool schemas and /tools endpoint."""
from fastapi.testclient import TestClient

from app.main import app
from app.tools import TOOL_SCHEMAS

REQUIRED_TOOLS = {
    "search_company",
    "get_company_facts",
    "get_recent_filings",
    "get_market_snapshot",
    "calculate_basic_metrics",
    "generate_research_memo",
    "validate_answer",
}


def test_all_required_tools_present() -> None:
    names = {t["name"] for t in TOOL_SCHEMAS}
    assert REQUIRED_TOOLS <= names


def test_every_schema_is_valid_json_schema() -> None:
    for tool in TOOL_SCHEMAS:
        assert set(tool) == {"name", "description", "input_schema"}
        schema = tool["input_schema"]
        assert schema["type"] == "object"
        assert "properties" in schema


def test_tools_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/tools")
    assert resp.status_code == 200
    body = resp.json()
    names = {t["name"] for t in body["tools"]}
    assert REQUIRED_TOOLS <= names


def test_health_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert "ollama_model" in resp.json()
