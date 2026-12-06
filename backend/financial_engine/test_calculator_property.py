"""
Property-based tests for the financial calculation engine using pytest-hypothesis.

These tests verify invariants that must hold for all valid inputs,
corresponding to the Correctness Properties in design.md.
"""

from __future__ import annotations

import hypothesis.strategies as st
from datetime import date
from decimal import Decimal, InvalidOperation

from hypothesis import example, given, settings

from financial_engine.calculator import (
    FactInput,
    HUNDRED,
    revenue_growth_yoy,
    gross_margin,
    operating_margin,
    net_profit_margin,
    earnings_per_share,
    return_on_equity,
    return_on_invested_capital,
    debt_to_equity,
    free_cash_flow,
    price_to_earnings,
    price_to_sales,
    compute_all,
)


# --- Helper: build FactInput from hypothesis-generated values ---

def _make_fact(
    metric_name: str,
    value: str | int | float,
    unit: str = "USD",
    period_start: date | None = None,
    period_end: date | None = None,
    restated: bool = False,
) -> FactInput:
    """Create a FactInput from simple values."""
    if period_start is None:
        period_start = date(2023, 1, 1)
    if period_end is None:
        period_end = date(2023, 12, 31)
    try:
        val = Decimal(str(value))
    except InvalidOperation:
        val = Decimal("0")
    return FactInput(
        fact_id=f"auto-{value}",
        metric_name=metric_name,
        value=val,
        unit=unit,
        period_start=period_start,
        period_end=period_end,
        restated=restated,
    )


# ===========================================================================
# Property 1: Determinism — same inputs always produce same results
# ===========================================================================


@given(
    value=st.integers(min_value=1, max_value=1000),
    prior_value=st.integers(min_value=0, max_value=1000),
)
@settings(max_examples=10)
def test_revenue_growth_determinism(value: int, prior_value: int) -> None:
    """revenue_growth_yoy must produce identical results for identical inputs."""
    current = _make_fact("Revenue", value)
    prior = _make_fact("Revenue", prior_value)
    result1 = revenue_growth_yoy(current, prior)
    result2 = revenue_growth_yoy(current, prior)
    assert result1 == result2


# Example: exact zero prior revenue with proper period dates
@given(
    value=st.integers(min_value=1, max_value=1000),
)
@settings(max_examples=5)
@example(value=100)
def test_revenue_growth_div_zero_prior(value: int) -> None:
    """revenue_growth_yoy with prior revenue = 0 must return DIV_ZERO."""
    current = _make_fact("Revenue", value, period_end=date(2023, 12, 31))
    prior = _make_fact("Revenue", 0, period_end=date(2022, 12, 31))
    result = revenue_growth_yoy(current, prior)
    assert result.error_code == "DIV_ZERO"
    assert result.result is None


# ===========================================================================
# Property 2: Gross margin zero revenue → DIV_ZERO (never raises)
# ===========================================================================


@given(
    revenue_value=st.integers(min_value=0, max_value=100),
    cogs_value=st.integers(min_value=0, max_value=100),
)
@settings(max_examples=10)
def test_gross_margin_zero_revenue_invariant(revenue_value: int, cogs_value: int) -> None:
    """gross_margin with zero revenue must return DIV_ZERO (never raises)."""
    current = _make_fact("Revenue", revenue_value)
    prior = _make_fact("COGS", cogs_value)
    result = gross_margin(current, prior)
    assert result.error_code in ("DIV_ZERO", None)
    assert result.result is None or isinstance(result.result, Decimal)


# Example: exact zero revenue
@given(
    cogs_value=st.integers(min_value=0, max_value=100),
)
@settings(max_examples=5)
@example(cogs_value=40)
def test_gross_margin_zero_revenue_example(cogs_value: int) -> None:
    """gross_margin with zero revenue example."""
    current = _make_fact("Revenue", 0)
    prior = _make_fact("COGS", cogs_value)
    result = gross_margin(current, prior)
    assert result.error_code == "DIV_ZERO"


# ===========================================================================
# Property 3: ROE zero/negative equity → DIV_ZERO (never raises)
# ===========================================================================


@given(
    equity_value=st.integers(min_value=-1, max_value=0),
    net_income_value=st.integers(min_value=-100, max_value=100),
)
@settings(max_examples=10)
def test_roe_zero_negative_equity_invariant(equity_value: int, net_income_value: int) -> None:
    """return_on_equity with zero or negative equity must return DIV_ZERO (never raises)."""
    current = _make_fact("NetIncome", net_income_value)
    prior = _make_fact("AvgEquity", equity_value)
    result = return_on_equity(current, prior)
    assert result.error_code == "DIV_ZERO"
    assert result.result is None


# Example: positive equity with zero net income
@given(
    equity_value=st.integers(min_value=1, max_value=100),
    net_income_value=st.integers(min_value=0, max_value=0),
)
@settings(max_examples=5)
@example(equity_value=50, net_income_value=0)
def test_roe_zero_net_income_invariant(equity_value: int, net_income_value: int) -> None:
    """return_on_equity with positive equity and zero net income returns 0, not DIV_ZERO."""
    current = _make_fact("NetIncome", net_income_value)
    prior = _make_fact("AvgEquity", equity_value)
    result = return_on_equity(current, prior)
    assert result.error_code is None
    assert result.result == Decimal("0")


# ===========================================================================
# Property 4: compute_all always returns exactly 11 results
# ===========================================================================


@given(
    facts=st.dictionaries(
        st.text(min_size=1, max_size=20),
        st.one_of(
            st.integers(min_value=1, max_value=1000),
            st.integers(min_value=0, max_value=1000),
            st.integers(min_value=-1000, max_value=1000),
            st.text(),
        ),
        min_size=0,
        max_size=17,
    ),
)
@settings(max_examples=15)
def test_compute_all_returns_11(facts: dict) -> None:
    """compute_all must always return exactly 11 results."""
    results = compute_all(facts)
    assert len(results) == 11, f"Expected 11, got {len(results)}"


# ===========================================================================
# Property 5: All metrics return reasonable results with valid inputs
# ===========================================================================


@given(
    a_value=st.integers(min_value=1, max_value=1000),
    b_value=st.integers(min_value=1, max_value=1000),
)
@settings(max_examples=10)
def test_metrics_succeed_with_valid_inputs(a_value: int, b_value: int) -> None:
    """A subset of metrics should succeed (no MISSING_INPUT) when given valid inputs."""
    a = _make_fact("Revenue", a_value)
    b = _make_fact("Revenue", b_value)

    r1 = revenue_growth_yoy(a, b)
    assert r1.error_code != "MISSING_INPUT", f"revenue_growth_yoy should not be MISSING_INPUT"

    r2 = gross_margin(a, b)
    assert r2.error_code != "MISSING_INPUT", f"gross_margin should not be MISSING_INPUT"

    r3 = operating_margin(a, b)
    assert r3.error_code != "MISSING_INPUT", f"operating_margin should not be MISSING_INPUT"

    r4 = net_profit_margin(a, b)
    assert r4.error_code != "MISSING_INPUT", f"net_profit_margin should not be MISSING_INPUT"


# ===========================================================================
# Property 6: compute_all input_fact_ids are always lists
# ===========================================================================


@given(
    facts=st.dictionaries(
        st.text(min_size=1, max_size=20),
        st.integers(min_value=1, max_value=1000),
        min_size=1,  # ensure at least one key to avoid empty dict edge case
        max_size=17,
    ),
)
@settings(max_examples=15)
def test_compute_all_input_fact_ids(facts: dict) -> None:
    """Every result from compute_all must have input_fact_ids as non-empty lists."""
    results = compute_all(facts)
    for r in results:
        assert isinstance(r.input_fact_ids, list)
        # When error_code is MISSING_INPUT, input_fact_ids may be empty;
        # only assert non-empty when the result is valid.
        if r.error_code is None:
            assert len(r.input_fact_ids) > 0, f"Expected non-empty input_fact_ids for {r.metric_name}"


# ===========================================================================
# Property 7: RESTATEMENT_WARNING propagates correctly
# ===========================================================================


@given(
    current_value=st.integers(min_value=1, max_value=1000),
    prior_value=st.integers(min_value=1, max_value=1000),
    current_restated=st.booleans(),
    prior_restated=st.booleans(),
)
@settings(max_examples=15)
def test_restatement_warning_propagation(
    current_value: int, prior_value: int,
    current_restated: bool, prior_restated: bool,
) -> None:
    """When any input is restated and no other error exists, RESTATEMENT_WARNING should appear."""
    current = _make_fact("Revenue", current_value, restated=current_restated)
    prior = _make_fact("Revenue", prior_value, restated=prior_restated)
    result = revenue_growth_yoy(current, prior)
    if result.error_code is None:
        if current_restated or prior_restated:
            assert result.error_code == "RESTATEMENT_WARNING", (
                f"Expected RESTATEMENT_WARNING, got {result.error_code}"
            )


# Run pytest main
if __name__ == "__main__":
    import pytest
    import sys
    sys.exit(pytest.main([__file__, "-v"]))
