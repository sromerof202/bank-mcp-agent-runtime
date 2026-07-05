"""Pydantic schemas shared across the API and agent layers."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Request / response models
# --------------------------------------------------------------------------- #
class ChatRequest(BaseModel):
    question: str = Field(..., min_length=3, description="User research question.")
    stream: bool = Field(False, description="Ignored by /chat; use /chat/stream.")


class ChatResponse(BaseModel):
    trace_id: str
    answer: str
    validation: "ValidationResult"


class HealthResponse(BaseModel):
    status: str
    ollama_model: str
    ollama_available: bool


class ToolSchema(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class ToolsResponse(BaseModel):
    tools: list[ToolSchema]


# --------------------------------------------------------------------------- #
# Tool I/O models
# --------------------------------------------------------------------------- #
class CompanyRef(BaseModel):
    company_name: Optional[str] = None
    ticker: Optional[str] = None
    cik: Optional[str] = None
    exchange: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class CompanyFacts(BaseModel):
    ticker_or_cik: str
    entity_name: Optional[str] = None
    # concept -> list of {"fy": int, "value": float, "unit": str, "end": str}
    facts: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class Filing(BaseModel):
    form: str
    filing_date: str
    accession_number: str
    primary_document: Optional[str] = None
    url: Optional[str] = None


class RecentFilings(BaseModel):
    ticker_or_cik: str
    entity_name: Optional[str] = None
    filings: list[Filing] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class MarketSnapshot(BaseModel):
    ticker: str
    price: Optional[float] = None
    currency: Optional[str] = None
    week52_low: Optional[float] = None
    week52_high: Optional[float] = None
    as_of: Optional[str] = None
    source: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class BasicMetrics(BaseModel):
    ticker: Optional[str] = None
    revenue_trend: Optional[str] = None
    latest_revenue: Optional[float] = None
    asset_liability_ratio: Optional[float] = None
    net_margin: Optional[float] = None
    observations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ResearchMemo(BaseModel):
    summary: str
    key_observations: list[str] = Field(default_factory=list)
    source_data_used: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    disclaimer: str = (
        "This is not investment advice. Data is sourced from public APIs and "
        "may be incomplete, delayed or inaccurate."
    )

    def to_markdown(self) -> str:
        lines = ["## Research Memo", "", "### Summary", self.summary, ""]
        if self.key_observations:
            lines += ["### Key Observations"]
            lines += [f"- {o}" for o in self.key_observations] + [""]
        if self.source_data_used:
            lines += ["### Source Data Used"]
            lines += [f"- {s}" for s in self.source_data_used] + [""]
        if self.limitations:
            lines += ["### Limitations"]
            lines += [f"- {l}" for l in self.limitations] + [""]
        lines += ["### Disclaimer", self.disclaimer]
        return "\n".join(lines)


class ValidationResult(BaseModel):
    passed: bool
    mentions_sources: bool
    mentions_limitations: bool
    has_disclaimer: bool
    avoids_unsupported_claims: bool
    issues: list[str] = Field(default_factory=list)


ChatResponse.model_rebuild()
