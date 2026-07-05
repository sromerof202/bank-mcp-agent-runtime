"""Pure computation tools over already-fetched facts and market data."""
from __future__ import annotations

from typing import Optional

from ..schemas import BasicMetrics, CompanyFacts, MarketSnapshot


def _latest(facts: CompanyFacts, key: str) -> Optional[float]:
    series = facts.facts.get(key)
    if not series:
        return None
    val = series[-1].get("value")
    return float(val) if isinstance(val, (int, float)) else None


def calculate_basic_metrics(
    facts: CompanyFacts, market: Optional[MarketSnapshot] = None
) -> BasicMetrics:
    warnings: list[str] = []
    observations: list[str] = []

    revenue_series = facts.facts.get("Revenues", [])
    revenue_trend: Optional[str] = None
    latest_revenue = _latest(facts, "Revenues")

    if len(revenue_series) >= 2:
        first = revenue_series[0]["value"]
        last = revenue_series[-1]["value"]
        if isinstance(first, (int, float)) and isinstance(last, (int, float)) and first:
            pct = (last - first) / abs(first) * 100
            direction = "up" if last > first else "down" if last < first else "flat"
            revenue_trend = (
                f"Revenue {direction} {pct:+.1f}% from FY{revenue_series[0]['fy']} "
                f"({first:,.0f}) to FY{revenue_series[-1]['fy']} ({last:,.0f})."
            )
            observations.append(revenue_trend)
    else:
        warnings.append("Not enough revenue periods to compute a trend.")

    assets = _latest(facts, "Assets")
    liabilities = _latest(facts, "Liabilities")
    ratio: Optional[float] = None
    if assets is not None and liabilities not in (None, 0):
        ratio = round(assets / liabilities, 2)
        observations.append(f"Assets/Liabilities ratio is {ratio}.")
    else:
        warnings.append("Assets and/or liabilities unavailable for ratio.")

    net_income = _latest(facts, "NetIncomeLoss")
    net_margin: Optional[float] = None
    if net_income is not None and latest_revenue not in (None, 0):
        net_margin = round(net_income / latest_revenue * 100, 2)
        observations.append(f"Net margin approx {net_margin}%.")
    else:
        warnings.append("Net income and/or revenue unavailable for margin.")

    if market and market.price is not None:
        observations.append(
            f"Latest price {market.price} {market.currency} "
            f"(as of {market.as_of}, source {market.source})."
        )

    return BasicMetrics(
        ticker=facts.ticker_or_cik,
        revenue_trend=revenue_trend,
        latest_revenue=latest_revenue,
        asset_liability_ratio=ratio,
        net_margin=net_margin,
        observations=observations,
        warnings=warnings,
    )
