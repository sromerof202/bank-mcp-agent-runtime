"""Deterministic validation of a generated research memo."""
from __future__ import annotations

from ..schemas import ResearchMemo, ValidationResult

_UNSUPPORTED_PHRASES = [
    "guaranteed",
    "will definitely",
    "you should buy",
    "you should sell",
    "sure thing",
    "risk-free",
]


def validate_answer(memo: ResearchMemo, tool_outputs_present: bool) -> ValidationResult:
    text = memo.to_markdown().lower()

    mentions_sources = bool(memo.source_data_used) and (
        "source" in text or "sec" in text or "stooq" in text
    )
    mentions_limitations = bool(memo.limitations) and "limitation" in text
    has_disclaimer = "not investment advice" in text
    avoids_unsupported = not any(p in text for p in _UNSUPPORTED_PHRASES)

    issues: list[str] = []
    if not mentions_sources:
        issues.append("Memo does not clearly cite data sources used.")
    if not mentions_limitations:
        issues.append("Memo does not state data limitations.")
    if not has_disclaimer:
        issues.append("Memo is missing the no-investment-advice disclaimer.")
    if not avoids_unsupported:
        issues.append("Memo contains unsupported/absolute claims.")
    if not tool_outputs_present:
        issues.append("No tool outputs were available to ground the memo.")

    return ValidationResult(
        passed=not issues,
        mentions_sources=mentions_sources,
        mentions_limitations=mentions_limitations,
        has_disclaimer=has_disclaimer,
        avoids_unsupported_claims=avoids_unsupported,
        issues=issues,
    )
