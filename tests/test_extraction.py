"""Tests for SEC XBRL fact extraction — the logic most likely to silently
produce wrong numbers (mixing quarterly/annual, picking a small segment)."""
from __future__ import annotations

from app.tools.company_tools import _extract_facts


def _raw() -> dict:
    return {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            # Full fiscal year 2024 -> should be selected.
                            {"fp": "FY", "fy": 2024, "start": "2023-10-01",
                             "end": "2024-09-30", "val": 400},
                            # A single quarter mislabeled FY -> must be excluded.
                            {"fp": "FY", "fy": 2024, "start": "2024-07-01",
                             "end": "2024-09-30", "val": 100},
                            # A small business segment, annual -> max() must win.
                            {"fp": "FY", "fy": 2024, "start": "2023-10-01",
                             "end": "2024-09-30", "val": 50},
                            # Prior fiscal year.
                            {"fp": "FY", "fy": 2023, "start": "2022-10-01",
                             "end": "2023-09-30", "val": 380},
                            # A quarterly period (Q3) -> excluded.
                            {"fp": "Q3", "fy": 2024, "start": "2024-04-01",
                             "end": "2024-06-30", "val": 90},
                        ]
                    }
                },
                "NetIncomeLoss": {
                    "units": {
                        "USD": [
                            {"fp": "FY", "fy": 2024, "start": "2023-10-01",
                             "end": "2024-09-30", "val": 100},
                        ]
                    }
                },
                "Assets": {
                    "units": {"USD": [
                        {"fp": "FY", "fy": 2024, "end": "2024-09-30", "val": 1000}
                    ]}
                },
                "Liabilities": {
                    "units": {"USD": [
                        {"fp": "FY", "fy": 2024, "end": "2024-09-30", "val": 500}
                    ]}
                },
            }
        }
    }


def test_excludes_quarters_and_picks_consolidated_annual():
    facts = _extract_facts(_raw())
    revs = facts["Revenues"]
    years = {p["fy"] for p in revs}
    assert years == {2023, 2024}  # only annual periods retained
    v2024 = next(p["value"] for p in revs if p["fy"] == 2024)
    assert v2024 == 400  # consolidated (max), not the 50 segment or 100 quarter


def test_stock_concepts_use_point_in_time():
    facts = _extract_facts(_raw())
    # Assets/Liabilities have only an "end" date (no duration) and must still load.
    assert facts["Assets"][-1]["value"] == 1000
    assert facts["Liabilities"][-1]["value"] == 500


def test_missing_concept_is_absent_not_invented():
    raw = {"facts": {"us-gaap": {}}}
    facts = _extract_facts(raw)
    assert facts == {}  # nothing fabricated when SEC has no data
