"""Tests for the pure metric computation tool."""
from app.schemas import CompanyFacts, MarketSnapshot
from app.tools.metric_tools import calculate_basic_metrics


def _facts() -> CompanyFacts:
    return CompanyFacts(
        ticker_or_cik="AAPL",
        entity_name="Apple Inc.",
        facts={
            "Revenues": [
                {"fy": 2021, "value": 365_000_000_000, "unit": "USD", "end": "2021-09-25"},
                {"fy": 2022, "value": 394_000_000_000, "unit": "USD", "end": "2022-09-24"},
            ],
            "Assets": [{"fy": 2022, "value": 352_000_000_000, "unit": "USD", "end": "x"}],
            "Liabilities": [
                {"fy": 2022, "value": 302_000_000_000, "unit": "USD", "end": "x"}
            ],
            "NetIncomeLoss": [
                {"fy": 2022, "value": 99_000_000_000, "unit": "USD", "end": "x"}
            ],
        },
    )


def test_revenue_trend_and_ratios() -> None:
    m = calculate_basic_metrics(_facts())
    assert m.revenue_trend is not None
    assert "up" in m.revenue_trend
    assert m.asset_liability_ratio == round(352 / 302, 2)
    assert m.net_margin == round(99_000_000_000 / 394_000_000_000 * 100, 2)
    assert m.latest_revenue == 394_000_000_000


def test_missing_data_produces_warnings() -> None:
    empty = CompanyFacts(ticker_or_cik="XYZ")
    m = calculate_basic_metrics(empty)
    assert m.revenue_trend is None
    assert m.warnings  # should warn about missing data
    assert m.asset_liability_ratio is None


def test_market_snapshot_adds_observation() -> None:
    snap = MarketSnapshot(ticker="AAPL", price=200.0, currency="USD", as_of="2024-01-01", source="stooq")
    m = calculate_basic_metrics(_facts(), snap)
    assert any("price" in o.lower() for o in m.observations)
