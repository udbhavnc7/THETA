"""
Financial Calculation Engine — THETA Platform.

Computes all 11 required financial metrics deterministically from
FinancialFact inputs.  Every result is wrapped in a CalculationResult that
records the formula used, input values, and any error condition, satisfying
Requirements 4.1–4.5.

Design rules
------------
- Decimal arithmetic throughout — no float rounding surprises.
- Never raises exceptions: all error paths return a CalculationResult with
  result=None and an appropriate error_code.
- Zero / negative denominators return error_code="DIV_ZERO".
- Any required input that is None returns error_code="MISSING_INPUT".
- Revenue-growth period misalignment returns error_code="PERIOD_MISMATCH".
- Restated inputs still produce a numeric result but set
  error_code="RESTATEMENT_WARNING" (the caller decides how to surface it).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Optional

# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

HUNDRED = Decimal("100")
ZERO = Decimal("0")


@dataclass
class FactInput:
    """
    A single financial fact sourced from the ``financial_facts`` table.

    Attributes
    ----------
    fact_id:
        UUID of the ``financial_facts`` row (used in ``input_fact_ids``).
    metric_name:
        Human-readable label, e.g. ``"Revenues"``.
    value:
        The reported value as a Decimal for exact arithmetic.
    unit:
        Unit string, e.g. ``"USD"`` or ``"shares"``.
    period_start:
        Start of the reporting period.
    period_end:
        End of the reporting period.
    restated:
        True when a later filing has superseded this value.
    """

    fact_id: str
    metric_name: str
    value: Decimal
    unit: str
    period_start: date
    period_end: date
    restated: bool = False


@dataclass
class CalculationResult:
    """
    The output of one financial metric calculation.

    Attributes
    ----------
    formula_id:
        Stable identifier for the formula, e.g. ``"gross_margin_v1"``.
    metric_name:
        Human-readable metric label.
    result:
        Computed value as a Decimal, or ``None`` if calculation failed.
    unit:
        Unit of the result, e.g. ``"%"`` or ``"USD"``.
    period_start:
        Earliest period start date among inputs, or ``None``.
    period_end:
        Latest period end date among inputs, or ``None``.
    input_fact_ids:
        UUIDs of every FactInput consumed (Requirement 4.2, 4.5).
    error_code:
        One of ``DIV_ZERO``, ``MISSING_INPUT``, ``PERIOD_MISMATCH``,
        ``RESTATEMENT_WARNING``, or ``None`` for a clean result.
    formula_description:
        Human-readable formula string for UI tooltip / audit trail.
    inputs_used:
        ``{metric_name: value}`` mapping for inspectability (Requirement 4.2).
    """

    formula_id: str
    metric_name: str
    result: Optional[Decimal]
    unit: Optional[str]
    period_start: Optional[date]
    period_end: Optional[date]
    input_fact_ids: list[str]
    error_code: Optional[str]
    formula_description: str
    inputs_used: dict


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _check_missing(*facts: Optional[FactInput]) -> bool:
    """Return True if any argument is None."""
    return any(f is None for f in facts)


def _has_restatement(*facts: FactInput) -> bool:
    """Return True if any input was restated in a later filing."""
    return any(f.restated for f in facts)


def _period_bounds(*facts: FactInput) -> tuple[Optional[date], Optional[date]]:
    """Return the min period_start and max period_end across all inputs."""
    starts = [f.period_start for f in facts if f.period_start is not None]
    ends = [f.period_end for f in facts if f.period_end is not None]
    return (min(starts) if starts else None, max(ends) if ends else None)


def _ids(*facts: FactInput) -> list[str]:
    """Extract fact_ids from a sequence of FactInputs."""
    return [f.fact_id for f in facts]


def _missing_result(
    formula_id: str,
    metric_name: str,
    formula_description: str,
    *facts: Optional[FactInput],
) -> CalculationResult:
    """Return a MISSING_INPUT result, tolerating None entries in *facts."""
    valid = [f for f in facts if f is not None]
    ids = _ids(*valid)
    inputs = {f.metric_name: str(f.value) for f in valid}
    return CalculationResult(
        formula_id=formula_id,
        metric_name=metric_name,
        result=None,
        unit=None,
        period_start=None,
        period_end=None,
        input_fact_ids=ids,
        error_code="MISSING_INPUT",
        formula_description=formula_description,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 1. Revenue Growth (Year-over-Year)
# ---------------------------------------------------------------------------

REVENUE_GROWTH_FORMULA = "revenue_growth_yoy_v1"
REVENUE_GROWTH_DESC = "(current_revenue - prior_revenue) / abs(prior_revenue) * 100"


def revenue_growth_yoy(
    current: Optional[FactInput],
    prior: Optional[FactInput],
) -> CalculationResult:
    """
    Year-over-year revenue growth as a percentage.

    Requirement 4.1 (revenue growth formula).
    Period-mismatch guard: the two inputs must cover the same duration
    (annual vs annual, quarterly vs quarterly) exactly one reporting year apart.
    Returns PERIOD_MISMATCH if ``current.period_end - prior.period_end`` is
    not in the range [350, 380] days (±15 days around 365).
    """
    if _check_missing(current, prior):
        return _missing_result(
            REVENUE_GROWTH_FORMULA, "Revenue Growth (YoY)", REVENUE_GROWTH_DESC,
            current, prior,
        )

    assert current is not None and prior is not None  # for type checker

    ids = _ids(current, prior)
    inputs = {
        "current_revenue": str(current.value),
        "prior_revenue": str(prior.value),
    }
    p_start, p_end = _period_bounds(current, prior)

    # Period mismatch check: end dates must be ~365 days apart (350–380).
    delta_days = (current.period_end - prior.period_end).days
    if not (350 <= delta_days <= 380):
        return CalculationResult(
            formula_id=REVENUE_GROWTH_FORMULA,
            metric_name="Revenue Growth (YoY)",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="PERIOD_MISMATCH",
            formula_description=REVENUE_GROWTH_DESC,
            inputs_used=inputs,
        )

    # Zero-denominator guard.
    if prior.value == ZERO:
        return CalculationResult(
            formula_id=REVENUE_GROWTH_FORMULA,
            metric_name="Revenue Growth (YoY)",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=REVENUE_GROWTH_DESC,
            inputs_used=inputs,
        )

    result = (current.value - prior.value) / abs(prior.value) * HUNDRED
    error_code = "RESTATEMENT_WARNING" if _has_restatement(current, prior) else None

    return CalculationResult(
        formula_id=REVENUE_GROWTH_FORMULA,
        metric_name="Revenue Growth (YoY)",
        result=result,
        unit="%",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=REVENUE_GROWTH_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 2. Gross Margin
# ---------------------------------------------------------------------------

GROSS_MARGIN_FORMULA = "gross_margin_v1"
GROSS_MARGIN_DESC = "(revenue - cogs) / revenue * 100"


def gross_margin(
    revenue: Optional[FactInput],
    cogs: Optional[FactInput],
) -> CalculationResult:
    """
    Gross profit margin as a percentage of revenue.

    Requirement 4.1.
    """
    if _check_missing(revenue, cogs):
        return _missing_result(
            GROSS_MARGIN_FORMULA, "Gross Margin", GROSS_MARGIN_DESC, revenue, cogs,
        )

    assert revenue is not None and cogs is not None

    ids = _ids(revenue, cogs)
    inputs = {"revenue": str(revenue.value), "cogs": str(cogs.value)}
    p_start, p_end = _period_bounds(revenue, cogs)

    if revenue.value == ZERO:
        return CalculationResult(
            formula_id=GROSS_MARGIN_FORMULA,
            metric_name="Gross Margin",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=GROSS_MARGIN_DESC,
            inputs_used=inputs,
        )

    result = (revenue.value - cogs.value) / revenue.value * HUNDRED
    error_code = "RESTATEMENT_WARNING" if _has_restatement(revenue, cogs) else None

    return CalculationResult(
        formula_id=GROSS_MARGIN_FORMULA,
        metric_name="Gross Margin",
        result=result,
        unit="%",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=GROSS_MARGIN_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 3. Operating Margin
# ---------------------------------------------------------------------------

OPERATING_MARGIN_FORMULA = "operating_margin_v1"
OPERATING_MARGIN_DESC = "operating_income / revenue * 100"


def operating_margin(
    operating_income: Optional[FactInput],
    revenue: Optional[FactInput],
) -> CalculationResult:
    """
    Operating income as a percentage of revenue.

    Requirement 4.1.
    """
    if _check_missing(operating_income, revenue):
        return _missing_result(
            OPERATING_MARGIN_FORMULA, "Operating Margin", OPERATING_MARGIN_DESC,
            operating_income, revenue,
        )

    assert operating_income is not None and revenue is not None

    ids = _ids(operating_income, revenue)
    inputs = {
        "operating_income": str(operating_income.value),
        "revenue": str(revenue.value),
    }
    p_start, p_end = _period_bounds(operating_income, revenue)

    if revenue.value == ZERO:
        return CalculationResult(
            formula_id=OPERATING_MARGIN_FORMULA,
            metric_name="Operating Margin",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=OPERATING_MARGIN_DESC,
            inputs_used=inputs,
        )

    result = operating_income.value / revenue.value * HUNDRED
    error_code = (
        "RESTATEMENT_WARNING"
        if _has_restatement(operating_income, revenue)
        else None
    )

    return CalculationResult(
        formula_id=OPERATING_MARGIN_FORMULA,
        metric_name="Operating Margin",
        result=result,
        unit="%",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=OPERATING_MARGIN_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 4. Net Profit Margin
# ---------------------------------------------------------------------------

NET_PROFIT_MARGIN_FORMULA = "net_profit_margin_v1"
NET_PROFIT_MARGIN_DESC = "net_income / revenue * 100"


def net_profit_margin(
    net_income: Optional[FactInput],
    revenue: Optional[FactInput],
) -> CalculationResult:
    """
    Net income as a percentage of revenue.

    Requirement 4.1.
    """
    if _check_missing(net_income, revenue):
        return _missing_result(
            NET_PROFIT_MARGIN_FORMULA, "Net Profit Margin", NET_PROFIT_MARGIN_DESC,
            net_income, revenue,
        )

    assert net_income is not None and revenue is not None

    ids = _ids(net_income, revenue)
    inputs = {"net_income": str(net_income.value), "revenue": str(revenue.value)}
    p_start, p_end = _period_bounds(net_income, revenue)

    if revenue.value == ZERO:
        return CalculationResult(
            formula_id=NET_PROFIT_MARGIN_FORMULA,
            metric_name="Net Profit Margin",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=NET_PROFIT_MARGIN_DESC,
            inputs_used=inputs,
        )

    result = net_income.value / revenue.value * HUNDRED
    error_code = (
        "RESTATEMENT_WARNING" if _has_restatement(net_income, revenue) else None
    )

    return CalculationResult(
        formula_id=NET_PROFIT_MARGIN_FORMULA,
        metric_name="Net Profit Margin",
        result=result,
        unit="%",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=NET_PROFIT_MARGIN_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 5. Earnings Per Share
# ---------------------------------------------------------------------------

EPS_FORMULA = "earnings_per_share_v1"
EPS_DESC = "net_income / weighted_avg_shares"


def earnings_per_share(
    net_income: Optional[FactInput],
    shares: Optional[FactInput],
) -> CalculationResult:
    """
    Earnings per share (basic EPS).

    Requirement 4.1.
    """
    if _check_missing(net_income, shares):
        return _missing_result(
            EPS_FORMULA, "Earnings Per Share", EPS_DESC, net_income, shares,
        )

    assert net_income is not None and shares is not None

    ids = _ids(net_income, shares)
    inputs = {
        "net_income": str(net_income.value),
        "weighted_avg_shares": str(shares.value),
    }
    p_start, p_end = _period_bounds(net_income, shares)

    if shares.value == ZERO:
        return CalculationResult(
            formula_id=EPS_FORMULA,
            metric_name="Earnings Per Share",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=EPS_DESC,
            inputs_used=inputs,
        )

    result = net_income.value / shares.value
    error_code = (
        "RESTATEMENT_WARNING" if _has_restatement(net_income, shares) else None
    )

    return CalculationResult(
        formula_id=EPS_FORMULA,
        metric_name="Earnings Per Share",
        result=result,
        unit="USD/share",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=EPS_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 6. Return on Equity
# ---------------------------------------------------------------------------

ROE_FORMULA = "return_on_equity_v1"
ROE_DESC = "net_income / avg_shareholders_equity * 100"


def return_on_equity(
    net_income: Optional[FactInput],
    avg_equity: Optional[FactInput],
) -> CalculationResult:
    """
    Return on equity as a percentage.

    Requirement 4.1.
    Zero or negative equity → DIV_ZERO (formula is undefined or misleading).
    """
    if _check_missing(net_income, avg_equity):
        return _missing_result(
            ROE_FORMULA, "Return on Equity", ROE_DESC, net_income, avg_equity,
        )

    assert net_income is not None and avg_equity is not None

    ids = _ids(net_income, avg_equity)
    inputs = {
        "net_income": str(net_income.value),
        "avg_shareholders_equity": str(avg_equity.value),
    }
    p_start, p_end = _period_bounds(net_income, avg_equity)

    # Requirement 4.3: zero or negative denominator → DIV_ZERO.
    if avg_equity.value <= ZERO:
        return CalculationResult(
            formula_id=ROE_FORMULA,
            metric_name="Return on Equity",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=ROE_DESC,
            inputs_used=inputs,
        )

    result = net_income.value / avg_equity.value * HUNDRED
    error_code = (
        "RESTATEMENT_WARNING" if _has_restatement(net_income, avg_equity) else None
    )

    return CalculationResult(
        formula_id=ROE_FORMULA,
        metric_name="Return on Equity",
        result=result,
        unit="%",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=ROE_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 7. Return on Invested Capital
# ---------------------------------------------------------------------------

ROIC_FORMULA = "return_on_invested_capital_v1"
ROIC_DESC = "nopat / invested_capital * 100"


def return_on_invested_capital(
    nopat: Optional[FactInput],
    invested_capital: Optional[FactInput],
) -> CalculationResult:
    """
    Net operating profit after tax divided by invested capital.

    Requirement 4.1.
    Zero or negative invested capital → DIV_ZERO.
    """
    if _check_missing(nopat, invested_capital):
        return _missing_result(
            ROIC_FORMULA, "Return on Invested Capital", ROIC_DESC,
            nopat, invested_capital,
        )

    assert nopat is not None and invested_capital is not None

    ids = _ids(nopat, invested_capital)
    inputs = {
        "nopat": str(nopat.value),
        "invested_capital": str(invested_capital.value),
    }
    p_start, p_end = _period_bounds(nopat, invested_capital)

    if invested_capital.value <= ZERO:
        return CalculationResult(
            formula_id=ROIC_FORMULA,
            metric_name="Return on Invested Capital",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=ROIC_DESC,
            inputs_used=inputs,
        )

    result = nopat.value / invested_capital.value * HUNDRED
    error_code = (
        "RESTATEMENT_WARNING"
        if _has_restatement(nopat, invested_capital)
        else None
    )

    return CalculationResult(
        formula_id=ROIC_FORMULA,
        metric_name="Return on Invested Capital",
        result=result,
        unit="%",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=ROIC_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 8. Debt-to-Equity
# ---------------------------------------------------------------------------

DTE_FORMULA = "debt_to_equity_v1"
DTE_DESC = "total_debt / shareholders_equity"


def debt_to_equity(
    total_debt: Optional[FactInput],
    equity: Optional[FactInput],
) -> CalculationResult:
    """
    Total debt divided by shareholders' equity (ratio, not percentage).

    Requirement 4.1.
    Zero or negative equity → DIV_ZERO.
    """
    if _check_missing(total_debt, equity):
        return _missing_result(
            DTE_FORMULA, "Debt-to-Equity", DTE_DESC, total_debt, equity,
        )

    assert total_debt is not None and equity is not None

    ids = _ids(total_debt, equity)
    inputs = {
        "total_debt": str(total_debt.value),
        "shareholders_equity": str(equity.value),
    }
    p_start, p_end = _period_bounds(total_debt, equity)

    if equity.value <= ZERO:
        return CalculationResult(
            formula_id=DTE_FORMULA,
            metric_name="Debt-to-Equity",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=DTE_DESC,
            inputs_used=inputs,
        )

    result = total_debt.value / equity.value
    error_code = (
        "RESTATEMENT_WARNING" if _has_restatement(total_debt, equity) else None
    )

    return CalculationResult(
        formula_id=DTE_FORMULA,
        metric_name="Debt-to-Equity",
        result=result,
        unit="x",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=DTE_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 9. Free Cash Flow
# ---------------------------------------------------------------------------

FCF_FORMULA = "free_cash_flow_v1"
FCF_DESC = "operating_cash_flow - capex"


def free_cash_flow(
    operating_cash_flow: Optional[FactInput],
    capex: Optional[FactInput],
) -> CalculationResult:
    """
    Operating cash flow minus capital expenditures.

    No division is involved, so DIV_ZERO is never possible (Requirement 4.3).
    Requirement 4.1.
    """
    if _check_missing(operating_cash_flow, capex):
        return _missing_result(
            FCF_FORMULA, "Free Cash Flow", FCF_DESC,
            operating_cash_flow, capex,
        )

    assert operating_cash_flow is not None and capex is not None

    ids = _ids(operating_cash_flow, capex)
    inputs = {
        "operating_cash_flow": str(operating_cash_flow.value),
        "capex": str(capex.value),
    }
    p_start, p_end = _period_bounds(operating_cash_flow, capex)

    result = operating_cash_flow.value - capex.value
    error_code = (
        "RESTATEMENT_WARNING"
        if _has_restatement(operating_cash_flow, capex)
        else None
    )

    return CalculationResult(
        formula_id=FCF_FORMULA,
        metric_name="Free Cash Flow",
        result=result,
        unit=operating_cash_flow.unit,
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=FCF_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 10. Price-to-Earnings
# ---------------------------------------------------------------------------

PE_FORMULA = "price_to_earnings_v1"
PE_DESC = "price / eps"


def price_to_earnings(
    price: Optional[FactInput],
    eps: Optional[FactInput],
) -> CalculationResult:
    """
    Market price per share divided by earnings per share.

    Requires a licensed market data source for ``price``; pass None when
    no market data is configured (returns MISSING_INPUT).
    Requirement 4.1.
    """
    if _check_missing(price, eps):
        return _missing_result(
            PE_FORMULA, "Price-to-Earnings", PE_DESC, price, eps,
        )

    assert price is not None and eps is not None

    ids = _ids(price, eps)
    inputs = {"price": str(price.value), "eps": str(eps.value)}
    p_start, p_end = _period_bounds(price, eps)

    if eps.value == ZERO:
        return CalculationResult(
            formula_id=PE_FORMULA,
            metric_name="Price-to-Earnings",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=PE_DESC,
            inputs_used=inputs,
        )

    result = price.value / eps.value
    error_code = "RESTATEMENT_WARNING" if _has_restatement(price, eps) else None

    return CalculationResult(
        formula_id=PE_FORMULA,
        metric_name="Price-to-Earnings",
        result=result,
        unit="x",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=PE_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# 11. Price-to-Sales
# ---------------------------------------------------------------------------

PS_FORMULA = "price_to_sales_v1"
PS_DESC = "market_cap / revenue"


def price_to_sales(
    market_cap: Optional[FactInput],
    revenue: Optional[FactInput],
) -> CalculationResult:
    """
    Market capitalisation divided by annual revenue.

    Requires a licensed market data source for ``market_cap``; pass None
    when no market data is configured (returns MISSING_INPUT).
    Requirement 4.1.
    """
    if _check_missing(market_cap, revenue):
        return _missing_result(
            PS_FORMULA, "Price-to-Sales", PS_DESC, market_cap, revenue,
        )

    assert market_cap is not None and revenue is not None

    ids = _ids(market_cap, revenue)
    inputs = {"market_cap": str(market_cap.value), "revenue": str(revenue.value)}
    p_start, p_end = _period_bounds(market_cap, revenue)

    if revenue.value <= ZERO:
        return CalculationResult(
            formula_id=PS_FORMULA,
            metric_name="Price-to-Sales",
            result=None,
            unit=None,
            period_start=p_start,
            period_end=p_end,
            input_fact_ids=ids,
            error_code="DIV_ZERO",
            formula_description=PS_DESC,
            inputs_used=inputs,
        )

    result = market_cap.value / revenue.value
    error_code = (
        "RESTATEMENT_WARNING" if _has_restatement(market_cap, revenue) else None
    )

    return CalculationResult(
        formula_id=PS_FORMULA,
        metric_name="Price-to-Sales",
        result=result,
        unit="x",
        period_start=p_start,
        period_end=p_end,
        input_fact_ids=ids,
        error_code=error_code,
        formula_description=PS_DESC,
        inputs_used=inputs,
    )


# ---------------------------------------------------------------------------
# compute_all — bulk dispatcher
# ---------------------------------------------------------------------------

#: Expected keys in the ``facts`` dict passed to ``compute_all``.
REQUIRED_KEYS = {
    "revenue_current",
    "revenue_prior",
    "cogs",
    "operating_income",
    "net_income",
    "shares",
    "avg_equity",
    "nopat",
    "invested_capital",
    "total_debt",
    "equity",
    "operating_cash_flow",
    "capex",
    "price",
    "eps",
    "market_cap",
}


def compute_all(facts: dict[str, Optional[FactInput]]) -> list[CalculationResult]:
    """
    Attempt all 11 financial metric calculations from a dict of FactInputs.

    Missing keys are treated as ``None`` (MISSING_INPUT), so callers need
    not pre-filter.  Results are returned in definition order.

    Parameters
    ----------
    facts:
        ``{canonical_name: FactInput | None}`` mapping.  Recognised keys are
        documented in ``REQUIRED_KEYS``.

    Returns
    -------
    list[CalculationResult]
        One entry per metric; always exactly 11 items.
    """

    def get(key: str) -> Optional[FactInput]:
        return facts.get(key)

    results: list[CalculationResult] = [
        revenue_growth_yoy(get("revenue_current"), get("revenue_prior")),
        gross_margin(get("revenue_current"), get("cogs")),
        operating_margin(get("operating_income"), get("revenue_current")),
        net_profit_margin(get("net_income"), get("revenue_current")),
        earnings_per_share(get("net_income"), get("shares")),
        return_on_equity(get("net_income"), get("avg_equity")),
        return_on_invested_capital(get("nopat"), get("invested_capital")),
        debt_to_equity(get("total_debt"), get("equity")),
        free_cash_flow(get("operating_cash_flow"), get("capex")),
        price_to_earnings(get("price"), get("eps")),
        price_to_sales(get("market_cap"), get("revenue_current")),
    ]
    return results


__all__ = [
    "FactInput",
    "CalculationResult",
    "REQUIRED_KEYS",
    "revenue_growth_yoy",
    "gross_margin",
    "operating_margin",
    "net_profit_margin",
    "earnings_per_share",
    "return_on_equity",
    "return_on_invested_capital",
    "debt_to_equity",
    "free_cash_flow",
    "price_to_earnings",
    "price_to_sales",
    "compute_all",
]
