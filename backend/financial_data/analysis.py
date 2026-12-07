"""Deterministic company analysis built from reported SEC facts.

The company page should explain a business without inventing a narrative.  This
module turns the selected annual facts into:

* a multi-year fundamentals series with margins and cash-flow metrics;
* a concise, fully deterministic research brief with explicit coverage gaps.

Every sentence in the brief is derived from a reported number.  When a number
is absent, the brief says so instead of guessing.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Iterable, Optional

from financial_data.fact_selection import (
    annual_flow_series,
    instant_series,
)

#: Flow concepts shown in the annual fundamentals table.
_FLOW_CONCEPTS = (
    "revenue",
    "gross_profit",
    "cogs",
    "operating_income",
    "net_income",
    "eps",
    "operating_cash_flow",
    "capex",
)

#: Instant concepts shown in the annual fundamentals table.
_INSTANT_CONCEPTS = ("equity", "long_term_debt", "short_term_debt", "cash")


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _decimal(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (TypeError, ValueError):
        return None


def format_money(value: Optional[Decimal | float | int], unit: str = "USD") -> str:
    if value is None:
        return "—"
    amount = float(value)
    sign = "-" if amount < 0 else ""
    amount = abs(amount)
    if unit and unit not in {"USD", "usd"}:
        return f"{sign}{amount:,.0f} {unit}"
    if amount >= 1_000_000_000_000:
        return f"{sign}${amount / 1_000_000_000_000:.2f}T"
    if amount >= 1_000_000_000:
        return f"{sign}${amount / 1_000_000_000:.2f}B"
    if amount >= 1_000_000:
        return f"{sign}${amount / 1_000_000:.2f}M"
    if amount >= 1_000:
        return f"{sign}${amount / 1_000:.1f}K"
    return f"{sign}${amount:,.2f}"


def format_percent(value: Optional[Decimal | float | int], digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}%"


def format_ratio(value: Optional[Decimal | float | int], digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}×"


# ---------------------------------------------------------------------------
# Series construction
# ---------------------------------------------------------------------------

def _fact_value(fact: Any) -> Optional[Decimal]:
    return _decimal(getattr(fact, "value", None))


def _value_map(series: list[Any]) -> dict[date, Any]:
    """Map period end -> fact.  Series are already deduplicated and newest-first."""
    result: dict[date, Any] = {}
    for fact in series:
        end = getattr(fact, "period_end", None)
        if isinstance(end, date) and end not in result:
            result[end] = fact
    return result


def _nearest_instant(
    mapping: dict[date, Any],
    period_end: date,
    *,
    max_gap_days: int = 45,
) -> Optional[Any]:
    """Find the balance-sheet fact closest to a flow period end."""
    best: Optional[Any] = None
    best_gap: Optional[int] = None
    for end, fact in mapping.items():
        gap = abs((end - period_end).days)
        if gap > max_gap_days:
            continue
        if best_gap is None or gap < best_gap:
            best = fact
            best_gap = gap
    return best


def _safe_div(numerator: Optional[Decimal], denominator: Optional[Decimal]) -> Optional[Decimal]:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _safe_pct(numerator: Optional[Decimal], denominator: Optional[Decimal]) -> Optional[Decimal]:
    """Return a margin in percentage points (e.g. 0.42 -> 42.0)."""
    value = _safe_div(numerator, denominator)
    if value is None:
        return None
    return value * Decimal("100")


def build_annual_series(facts: Iterable[Any], *, limit: int = 8) -> list[dict[str, Any]]:
    """Return annual fundamentals oldest-first.

    Flow facts are matched by period end; balance-sheet facts are matched to the
    closest instant within 45 days (52/53-week fiscal calendars can shift the
    exact date by a few days).
    """
    facts = list(facts)
    flows = {concept: _value_map(annual_flow_series(facts, concept)) for concept in _FLOW_CONCEPTS}
    instants = {
        concept: _value_map(instant_series(facts, concept)) for concept in _INSTANT_CONCEPTS
    }

    period_ends = set(flows["revenue"])
    if not period_ends:
        # Some filers use industry-specific revenue tags we do not map yet.
        # Fall back to other annual flow concepts so the page is still useful.
        for concept in ("net_income", "operating_income", "operating_cash_flow"):
            period_ends.update(flows[concept])

    rows: list[dict[str, Any]] = []
    for period_end in sorted(period_ends):
        values: dict[str, Optional[Decimal]] = {}
        value_units: dict[str, str] = {}
        for concept in _FLOW_CONCEPTS:
            fact = flows[concept].get(period_end)
            values[concept] = _fact_value(fact)
            value_units[concept] = str(getattr(fact, "unit", "") or "") if fact else ""
        for concept in _INSTANT_CONCEPTS:
            fact = _nearest_instant(instants[concept], period_end)
            values[concept] = _fact_value(fact)
            value_units[concept] = str(getattr(fact, "unit", "") or "") if fact else ""

        revenue = values["revenue"]
        gross_profit = values["gross_profit"]
        if gross_profit is None and revenue is not None and values["cogs"] is not None:
            gross_profit = revenue - values["cogs"]

        operating_income = values["operating_income"]
        net_income = values["net_income"]
        operating_cash_flow = values["operating_cash_flow"]
        capex = values["capex"]
        equity = values["equity"]
        total_debt = None
        if values["long_term_debt"] is not None or values["short_term_debt"] is not None:
            total_debt = (values["long_term_debt"] or Decimal("0")) + (
                values["short_term_debt"] or Decimal("0")
            )

        free_cash_flow = None
        if operating_cash_flow is not None and capex is not None:
            free_cash_flow = operating_cash_flow - capex

        rows.append(
            {
                "period_end": period_end.isoformat(),
                "fiscal_year": period_end.year,
                "revenue": values["revenue"],
                "gross_profit": gross_profit,
                "cogs": values["cogs"],
                "operating_income": operating_income,
                "net_income": net_income,
                "eps": values["eps"],
                "operating_cash_flow": operating_cash_flow,
                "capex": capex,
                "free_cash_flow": free_cash_flow,
                "equity": equity,
                "total_debt": total_debt,
                "cash": values["cash"],
                "gross_margin": _safe_pct(gross_profit, revenue),
                "operating_margin": _safe_pct(operating_income, revenue),
                "net_margin": _safe_pct(net_income, revenue),
                "fcf_margin": _safe_pct(free_cash_flow, revenue),
                "debt_to_equity": _safe_div(total_debt, equity),
                "revenue_growth": None,
                "unit": value_units.get("revenue") or "USD",
            }
        )

    # Year-over-year revenue growth from the previous row.
    for index in range(1, len(rows)):
        current = rows[index]
        prior = rows[index - 1]
        current_revenue = _decimal(current["revenue"])
        prior_revenue = _decimal(prior["revenue"])
        if current_revenue is None or prior_revenue in (None, Decimal("0")):
            continue
        delta_days = (
            date.fromisoformat(current["period_end"]) - date.fromisoformat(prior["period_end"])
        ).days
        if 300 <= delta_days <= 430:
            current["revenue_growth"] = (
                (current_revenue - prior_revenue) / abs(prior_revenue) * Decimal("100")
            )

    return rows[-limit:]


# ---------------------------------------------------------------------------
# Brief
# ---------------------------------------------------------------------------

def _change_bps(
    latest: Optional[Decimal], prior: Optional[Decimal]
) -> Optional[Decimal]:
    if latest is None or prior is None:
        return None
    return (latest - prior) * Decimal("100")


def _observation(
    label: str,
    display: str,
    *,
    detail: str,
    direction: str = "neutral",
    value: Optional[float] = None,
    evidence: Optional[str] = None,
) -> dict[str, Any]:
    return {
        "label": label,
        "display": display,
        "detail": detail,
        "direction": direction,
        "value": float(value) if value is not None else None,
        "evidence": evidence,
    }


def build_company_brief(
    *,
    company_name: str,
    ticker: Optional[str],
    series: list[dict[str, Any]],
    ratio_results: list[dict[str, Any]],
    fact_count: int,
    filing_count: int,
) -> dict[str, Any]:
    """Build a deterministic plain-language summary of the latest annual data."""
    if not series:
        return {
            "headline": (
                f"THETA has no annual financial facts for {company_name} yet. "
                "Run ingestion or wait for the SEC pipeline to finish."
            ),
            "observations": [],
            "watchpoints": [
                "No annual revenue series is available, so no growth or margin "
                "conclusions can be drawn.",
            ],
            "coverage": {
                "annual_periods": 0,
                "latest_period_end": None,
                "facts": fact_count,
                "filings": filing_count,
            },
            "unavailable_ratios": _unavailable_ratios(ratio_results),
            "disclaimer": (
                "Deterministic summary of reported SEC facts. Not investment advice."
            ),
        }

    latest = series[-1]
    prior = series[-2] if len(series) > 1 else None
    revenue = _decimal(latest["revenue"])
    growth = _decimal(latest["revenue_growth"])
    gross_margin = _decimal(latest["gross_margin"])
    prior_gross_margin = _decimal(prior["gross_margin"]) if prior else None
    operating_margin = _decimal(latest["operating_margin"])
    prior_operating_margin = _decimal(prior["operating_margin"]) if prior else None
    net_margin = _decimal(latest["net_margin"])
    fcf = _decimal(latest["free_cash_flow"])
    debt_to_equity = _decimal(latest["debt_to_equity"])
    eps = _decimal(latest["eps"])
    period_label = f"FY{latest['fiscal_year']}"

    observations: list[dict[str, Any]] = []
    watchpoints: list[str] = []

    if revenue is not None:
        growth_text = (
            f"{format_percent(growth)} year over year"
            if growth is not None
            else "prior-year revenue not available"
        )
        observations.append(
            _observation(
                "Scale and growth",
                f"{format_money(revenue, latest.get('unit') or 'USD')} revenue",
                detail=f"{period_label} revenue, {growth_text}.",
                direction=(
                    "positive"
                    if growth is not None and growth > 0
                    else "negative"
                    if growth is not None and growth < 0
                    else "neutral"
                ),
                value=float(revenue),
                evidence=f"Period ending {latest['period_end']}",
            )
        )
        if growth is not None and growth < 0:
            watchpoints.append(
                f"Revenue declined {format_percent(abs(growth))} year over year in {period_label}."
            )

    if gross_margin is not None:
        change = _change_bps(gross_margin, prior_gross_margin)
        change_text = (
            f"{change:+.0f} bps vs prior year" if change is not None else "no prior comparison"
        )
        observations.append(
            _observation(
                "Gross profitability",
                format_percent(gross_margin),
                detail=f"Gross margin, {change_text}.",
                direction=(
                    "positive"
                    if change is not None and change > 0
                    else "negative"
                    if change is not None and change < 0
                    else "neutral"
                ),
                value=float(gross_margin),
            )
        )
        if change is not None and change < -100:
            watchpoints.append(
                f"Gross margin contracted {abs(change):.0f} bps in {period_label}."
            )

    if operating_margin is not None:
        change = _change_bps(operating_margin, prior_operating_margin)
        change_text = (
            f"{change:+.0f} bps vs prior year" if change is not None else "no prior comparison"
        )
        observations.append(
            _observation(
                "Operating leverage",
                format_percent(operating_margin),
                detail=f"Operating margin, {change_text}.",
                direction=(
                    "positive"
                    if change is not None and change > 0
                    else "negative"
                    if change is not None and change < 0
                    else "neutral"
                ),
                value=float(operating_margin),
            )
        )
        if change is not None and change < -100:
            watchpoints.append(
                f"Operating margin contracted {abs(change):.0f} bps in {period_label}."
            )

    if net_margin is not None:
        observations.append(
            _observation(
                "Bottom line",
                format_percent(net_margin),
                detail=f"Net margin on {period_label} revenue.",
                direction="positive" if net_margin > 0 else "negative",
                value=float(net_margin),
            )
        )
        if net_margin < 0:
            watchpoints.append(f"Net margin was negative ({format_percent(net_margin)}).")

    if fcf is not None:
        observations.append(
            _observation(
                "Cash generation",
                format_money(fcf, latest.get("unit") or "USD"),
                detail=(
                    f"Free cash flow (operating cash flow minus capex), "
                    f"{format_percent(_decimal(latest['fcf_margin']))} of revenue."
                    if latest["fcf_margin"] is not None
                    else "Free cash flow (operating cash flow minus capex)."
                ),
                direction="positive" if fcf > 0 else "negative",
                value=float(fcf),
            )
        )
        if fcf < 0:
            watchpoints.append("Free cash flow was negative in the latest annual period.")

    if debt_to_equity is not None:
        observations.append(
            _observation(
                "Balance sheet",
                format_ratio(debt_to_equity),
                detail="Total debt divided by shareholders' equity.",
                direction="negative" if debt_to_equity > 2 else "neutral",
                value=float(debt_to_equity),
            )
        )
        if debt_to_equity > 2:
            watchpoints.append(
                f"Debt-to-equity is elevated at {format_ratio(debt_to_equity)}."
            )

    if eps is not None:
        observations.append(
            _observation(
                "Per-share earnings",
                f"${float(eps):.2f}",
                detail=f"Diluted earnings per share in {period_label}.",
                direction="positive" if eps > 0 else "negative",
                value=float(eps),
            )
        )

    if not observations:
        watchpoints.append(
            "Annual facts exist but none of the key concepts could be matched; "
            "the filer may use industry-specific XBRL tags."
        )

    headline_bits = []
    if revenue is not None:
        headline_bits.append(f"{period_label} revenue of {format_money(revenue, latest.get('unit') or 'USD')}")
    if growth is not None:
        headline_bits.append(f"{format_percent(growth)} year-over-year growth")
    if operating_margin is not None:
        headline_bits.append(f"{format_percent(operating_margin)} operating margin")
    if fcf is not None:
        headline_bits.append(f"{format_money(fcf, latest.get('unit') or 'USD')} free cash flow")
    headline = (
        f"{company_name}"
        + (f" ({ticker})" if ticker else "")
        + " — "
        + "; ".join(headline_bits[:3])
        + "."
        if headline_bits
        else f"{company_name}: annual facts were found, but key concepts are incomplete."
    )

    if len(series) < 2:
        watchpoints.append(
            "Only one annual period is available, so trend conclusions are limited."
        )

    return {
        "headline": headline,
        "observations": observations,
        "watchpoints": watchpoints,
        "coverage": {
            "annual_periods": len(series),
            "latest_period_end": latest["period_end"],
            "facts": fact_count,
            "filings": filing_count,
        },
        "unavailable_ratios": _unavailable_ratios(ratio_results),
        "disclaimer": (
            "Deterministic summary of reported SEC facts. Not investment advice. "
            "Missing values are left missing rather than estimated."
        ),
    }


def _unavailable_ratios(ratio_results: list[dict[str, Any]]) -> list[dict[str, str]]:
    unavailable: list[dict[str, str]] = []
    for ratio in ratio_results:
        if ratio.get("result") is not None:
            continue
        formula_id = str(ratio.get("formula_id") or "")
        reason = "Insufficient reported SEC facts."
        if formula_id in {"price_to_earnings_v1", "price_to_sales_v1"}:
            reason = "No licensed market-price feed is connected."
        unavailable.append(
            {
                "formula_id": formula_id,
                "metric_name": str(ratio.get("metric_name") or formula_id),
                "reason": reason,
            }
        )
    return unavailable


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------

def serialise_series(series: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert Decimal/date values to JSON-safe primitives."""
    result: list[dict[str, Any]] = []
    for row in series:
        converted: dict[str, Any] = {}
        for key, value in row.items():
            if isinstance(value, Decimal):
                converted[key] = float(value)
            elif isinstance(value, date):
                converted[key] = value.isoformat()
            else:
                converted[key] = value
        result.append(converted)
    return result


__all__ = [
    "build_annual_series",
    "build_company_brief",
    "serialise_series",
    "format_money",
    "format_percent",
    "format_ratio",
]
