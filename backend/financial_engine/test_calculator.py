"""
Unit tests for backend/financial_engine/calculator.py.

Coverage targets
----------------
- All 11 formulas with valid, typical inputs.
- Zero-denominator cases for every metric that can produce DIV_ZERO.
- Negative-denominator cases for metrics where the spec treats negative
  denominators as undefined (ROE, ROIC, D/E, P/S).
- None-input (MISSING_INPUT) for all metrics — both inputs individually and
  both simultaneously.
- Period-mismatch guard for revenue_growth_yoy.
- Restatement warning: set restated=True on one input and confirm the flag
  propagates while the result is still computed.
- compute_all: full dict, partial dict (some keys missing), empty dict.

Requirements validated: 4.1, 4.2, 4.3, 4.4, 4.5
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from financial_engine.calculator import (
    CalculationResult,
    FactInput,
    compute_all,
    debt_to_equity,
    earnings_per_share,
    free_cash_flow,
    gross_margin,
    net_profit_margin,
    operating_margin,
    price_to_earnings,
    price_to_sales,
    return_on_equity,
    return_on_invested_capital,
    revenue_growth_yoy,
)

# ---------------------------------------------------------------------------
# Shared date fixtures
# ---------------------------------------------------------------------------

PRIOR_START = date(2022, 1, 1)
PRIOR_END = date(2022, 12, 31)
CURRENT_START = date(2023, 1, 1)
CURRENT_END = date(2023, 12, 31)

# A second period END that is 180 days from PRIOR_END — triggers mismatch.
WRONG_END = date(2023, 6, 30)


def _fact(
    metric_name: str,
    value: str,
    unit: str = "USD",
    period_start: date = CURRENT_START,
    period_end: date = CURRENT_END,
    restated: bool = False,
    fact_id: str = "fact-001",
) -> FactInput:
    return FactInput(
        fact_id=fact_id,
        metric_name=metric_name,
        value=Decimal(value),
        unit=unit,
        period_start=period_start,
        period_end=period_end,
        restated=restated,
    )


def _prior(metric_name: str, value: str, unit: str = "USD") -> FactInput:
    return _fact(
        metric_name,
        value,
        unit,
        period_start=PRIOR_START,
        period_end=PRIOR_END,
        fact_id="fact-002",
    )


# ===========================================================================
# 1. Revenue Growth (YoY)
# ===========================================================================


class TestRevenueGrowthYoY:
    """Tests for revenue_growth_yoy — Requirement 4.1."""

    def test_positive_growth(self) -> None:
        """10% year-over-year revenue increase."""
        result = revenue_growth_yoy(
            _fact("Revenue", "110"),
            _prior("Revenue", "100"),
        )
        assert result.result == Decimal("10")
        assert result.unit == "%"
        assert result.error_code is None

    def test_negative_growth(self) -> None:
        """Revenue declined year-over-year."""
        result = revenue_growth_yoy(
            _fact("Revenue", "80"),
            _prior("Revenue", "100"),
        )
        assert result.result == Decimal("-20")
        assert result.error_code is None

    def test_zero_growth(self) -> None:
        """Revenue unchanged — growth is exactly 0 %."""
        result = revenue_growth_yoy(
            _fact("Revenue", "100"),
            _prior("Revenue", "100"),
        )
        assert result.result == Decimal("0")

    def test_div_zero_prior_revenue(self) -> None:
        """Prior revenue = 0 triggers DIV_ZERO (Requirement 4.3)."""
        result = revenue_growth_yoy(
            _fact("Revenue", "100"),
            _prior("Revenue", "0"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_negative_prior_revenue_uses_abs(self) -> None:
        """Negative prior revenue uses abs() in denominator — no DIV_ZERO."""
        result = revenue_growth_yoy(
            _fact("Revenue", "100"),
            _prior("Revenue", "-50"),
        )
        # (100 - (-50)) / |-50| * 100 = 150/50*100 = 300
        assert result.result == Decimal("300")
        assert result.error_code is None

    def test_period_mismatch_too_short(self) -> None:
        """Delta of ~180 days triggers PERIOD_MISMATCH (Requirement 4.4)."""
        result = revenue_growth_yoy(
            _fact("Revenue", "110", period_end=WRONG_END),
            _prior("Revenue", "100"),
        )
        assert result.result is None
        assert result.error_code == "PERIOD_MISMATCH"

    def test_period_mismatch_too_long(self) -> None:
        """Delta > 380 days also triggers PERIOD_MISMATCH."""
        far_future = date(2025, 1, 1)
        result = revenue_growth_yoy(
            _fact("Revenue", "110", period_end=far_future),
            _prior("Revenue", "100"),
        )
        assert result.result is None
        assert result.error_code == "PERIOD_MISMATCH"

    def test_missing_current(self) -> None:
        """None current → MISSING_INPUT (Requirement 4.3)."""
        result = revenue_growth_yoy(None, _prior("Revenue", "100"))
        assert result.result is None
        assert result.error_code == "MISSING_INPUT"

    def test_missing_prior(self) -> None:
        """None prior → MISSING_INPUT."""
        result = revenue_growth_yoy(_fact("Revenue", "110"), None)
        assert result.result is None
        assert result.error_code == "MISSING_INPUT"

    def test_missing_both(self) -> None:
        """Both None → MISSING_INPUT."""
        result = revenue_growth_yoy(None, None)
        assert result.result is None
        assert result.error_code == "MISSING_INPUT"

    def test_restatement_warning(self) -> None:
        """Restated input still computes but sets RESTATEMENT_WARNING."""
        result = revenue_growth_yoy(
            _fact("Revenue", "110", restated=True),
            _prior("Revenue", "100"),
        )
        assert result.result == Decimal("10")
        assert result.error_code == "RESTATEMENT_WARNING"

    def test_formula_id_recorded(self) -> None:
        """formula_id is set correctly (Requirement 4.5)."""
        result = revenue_growth_yoy(
            _fact("Revenue", "110"), _prior("Revenue", "100"),
        )
        assert result.formula_id == "revenue_growth_yoy_v1"

    def test_input_fact_ids_recorded(self) -> None:
        """input_fact_ids contains both input UUIDs (Requirement 4.2)."""
        current = _fact("Revenue", "110", fact_id="uuid-current")
        prior = _prior("Revenue", "100")
        prior.fact_id = "uuid-prior"
        result = revenue_growth_yoy(current, prior)
        assert "uuid-current" in result.input_fact_ids
        assert "uuid-prior" in result.input_fact_ids

    def test_inputs_used_dict(self) -> None:
        """inputs_used carries named values for inspectability (Requirement 4.2)."""
        result = revenue_growth_yoy(
            _fact("Revenue", "110"), _prior("Revenue", "100"),
        )
        assert "current_revenue" in result.inputs_used
        assert "prior_revenue" in result.inputs_used

    def test_period_boundary_350_days(self) -> None:
        """350-day gap is within the allowed window."""
        from datetime import timedelta
        near_start = PRIOR_END + timedelta(days=350)
        result = revenue_growth_yoy(
            _fact("Revenue", "110", period_end=near_start),
            _prior("Revenue", "100"),
        )
        assert result.error_code != "PERIOD_MISMATCH"

    def test_period_boundary_380_days(self) -> None:
        """380-day gap is at the outer boundary — still allowed."""
        from datetime import timedelta
        near_start = PRIOR_END + timedelta(days=380)
        result = revenue_growth_yoy(
            _fact("Revenue", "110", period_end=near_start),
            _prior("Revenue", "100"),
        )
        assert result.error_code != "PERIOD_MISMATCH"


# ===========================================================================
# 2. Gross Margin
# ===========================================================================


class TestGrossMargin:
    """Tests for gross_margin — Requirement 4.1."""

    def test_typical(self) -> None:
        """60 % gross margin."""
        result = gross_margin(
            _fact("Revenue", "100"),
            _fact("COGS", "40"),
        )
        assert result.result == Decimal("60")
        assert result.unit == "%"

    def test_zero_cogs(self) -> None:
        """Zero COGS → 100 % gross margin."""
        result = gross_margin(
            _fact("Revenue", "100"),
            _fact("COGS", "0"),
        )
        assert result.result == Decimal("100")

    def test_cogs_exceeds_revenue(self) -> None:
        """Negative margin when COGS > revenue."""
        result = gross_margin(
            _fact("Revenue", "80"),
            _fact("COGS", "100"),
        )
        assert result.result == Decimal("-25")

    def test_div_zero_revenue(self) -> None:
        """Revenue = 0 → DIV_ZERO."""
        result = gross_margin(_fact("Revenue", "0"), _fact("COGS", "10"))
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_missing_revenue(self) -> None:
        result = gross_margin(None, _fact("COGS", "10"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_cogs(self) -> None:
        result = gross_margin(_fact("Revenue", "100"), None)
        assert result.error_code == "MISSING_INPUT"

    def test_restatement_warning(self) -> None:
        result = gross_margin(
            _fact("Revenue", "100", restated=True),
            _fact("COGS", "40"),
        )
        assert result.result == Decimal("60")
        assert result.error_code == "RESTATEMENT_WARNING"


# ===========================================================================
# 3. Operating Margin
# ===========================================================================


class TestOperatingMargin:
    """Tests for operating_margin — Requirement 4.1."""

    def test_typical(self) -> None:
        result = operating_margin(
            _fact("OperatingIncome", "20"),
            _fact("Revenue", "100"),
        )
        assert result.result == Decimal("20")
        assert result.unit == "%"

    def test_negative_operating_income(self) -> None:
        result = operating_margin(
            _fact("OperatingIncome", "-5"),
            _fact("Revenue", "100"),
        )
        assert result.result == Decimal("-5")

    def test_div_zero_revenue(self) -> None:
        result = operating_margin(
            _fact("OperatingIncome", "10"),
            _fact("Revenue", "0"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_missing_operating_income(self) -> None:
        result = operating_margin(None, _fact("Revenue", "100"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_revenue(self) -> None:
        result = operating_margin(_fact("OperatingIncome", "10"), None)
        assert result.error_code == "MISSING_INPUT"

    def test_restatement_warning(self) -> None:
        result = operating_margin(
            _fact("OperatingIncome", "20"),
            _fact("Revenue", "100", restated=True),
        )
        assert result.result == Decimal("20")
        assert result.error_code == "RESTATEMENT_WARNING"


# ===========================================================================
# 4. Net Profit Margin
# ===========================================================================


class TestNetProfitMargin:
    """Tests for net_profit_margin — Requirement 4.1."""

    def test_typical(self) -> None:
        result = net_profit_margin(
            _fact("NetIncome", "15"),
            _fact("Revenue", "100"),
        )
        assert result.result == Decimal("15")
        assert result.unit == "%"

    def test_negative_net_income(self) -> None:
        result = net_profit_margin(
            _fact("NetIncome", "-10"),
            _fact("Revenue", "100"),
        )
        assert result.result == Decimal("-10")

    def test_div_zero_revenue(self) -> None:
        result = net_profit_margin(
            _fact("NetIncome", "10"),
            _fact("Revenue", "0"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_missing_net_income(self) -> None:
        result = net_profit_margin(None, _fact("Revenue", "100"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_revenue(self) -> None:
        result = net_profit_margin(_fact("NetIncome", "15"), None)
        assert result.error_code == "MISSING_INPUT"


# ===========================================================================
# 5. Earnings Per Share
# ===========================================================================


class TestEarningsPerShare:
    """Tests for earnings_per_share — Requirement 4.1."""

    def test_typical(self) -> None:
        result = earnings_per_share(
            _fact("NetIncome", "1000000"),
            _fact("Shares", "1000000", unit="shares"),
        )
        assert result.result == Decimal("1")
        assert result.unit == "USD/share"

    def test_loss_per_share(self) -> None:
        result = earnings_per_share(
            _fact("NetIncome", "-500000"),
            _fact("Shares", "1000000", unit="shares"),
        )
        assert result.result == Decimal("-0.5")

    def test_div_zero_shares(self) -> None:
        result = earnings_per_share(
            _fact("NetIncome", "1000000"),
            _fact("Shares", "0", unit="shares"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_missing_net_income(self) -> None:
        result = earnings_per_share(None, _fact("Shares", "1000000", unit="shares"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_shares(self) -> None:
        result = earnings_per_share(_fact("NetIncome", "1000000"), None)
        assert result.error_code == "MISSING_INPUT"

    def test_restatement_warning(self) -> None:
        result = earnings_per_share(
            _fact("NetIncome", "1000000", restated=True),
            _fact("Shares", "1000000", unit="shares"),
        )
        assert result.result == Decimal("1")
        assert result.error_code == "RESTATEMENT_WARNING"


# ===========================================================================
# 6. Return on Equity
# ===========================================================================


class TestReturnOnEquity:
    """Tests for return_on_equity — Requirement 4.1, 4.3."""

    def test_typical(self) -> None:
        result = return_on_equity(
            _fact("NetIncome", "20"),
            _fact("AvgEquity", "100"),
        )
        assert result.result == Decimal("20")
        assert result.unit == "%"

    def test_negative_net_income(self) -> None:
        result = return_on_equity(
            _fact("NetIncome", "-10"),
            _fact("AvgEquity", "100"),
        )
        assert result.result == Decimal("-10")

    def test_div_zero_equity_zero(self) -> None:
        """Zero equity → DIV_ZERO (Requirement 4.3)."""
        result = return_on_equity(
            _fact("NetIncome", "20"),
            _fact("AvgEquity", "0"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_div_zero_equity_negative(self) -> None:
        """Negative equity → DIV_ZERO (formula undefined/misleading)."""
        result = return_on_equity(
            _fact("NetIncome", "20"),
            _fact("AvgEquity", "-50"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_missing_net_income(self) -> None:
        result = return_on_equity(None, _fact("AvgEquity", "100"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_equity(self) -> None:
        result = return_on_equity(_fact("NetIncome", "20"), None)
        assert result.error_code == "MISSING_INPUT"


# ===========================================================================
# 7. Return on Invested Capital
# ===========================================================================


class TestReturnOnInvestedCapital:
    """Tests for return_on_invested_capital — Requirement 4.1, 4.3."""

    def test_typical(self) -> None:
        result = return_on_invested_capital(
            _fact("NOPAT", "15"),
            _fact("InvestedCapital", "100"),
        )
        assert result.result == Decimal("15")
        assert result.unit == "%"

    def test_div_zero_invested_capital_zero(self) -> None:
        result = return_on_invested_capital(
            _fact("NOPAT", "15"),
            _fact("InvestedCapital", "0"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_div_zero_invested_capital_negative(self) -> None:
        result = return_on_invested_capital(
            _fact("NOPAT", "15"),
            _fact("InvestedCapital", "-100"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_missing_nopat(self) -> None:
        result = return_on_invested_capital(None, _fact("InvestedCapital", "100"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_invested_capital(self) -> None:
        result = return_on_invested_capital(_fact("NOPAT", "15"), None)
        assert result.error_code == "MISSING_INPUT"

    def test_restatement_warning(self) -> None:
        result = return_on_invested_capital(
            _fact("NOPAT", "15", restated=True),
            _fact("InvestedCapital", "100"),
        )
        assert result.result == Decimal("15")
        assert result.error_code == "RESTATEMENT_WARNING"


# ===========================================================================
# 8. Debt-to-Equity
# ===========================================================================


class TestDebtToEquity:
    """Tests for debt_to_equity — Requirement 4.1, 4.3."""

    def test_typical(self) -> None:
        result = debt_to_equity(
            _fact("TotalDebt", "50"),
            _fact("Equity", "100"),
        )
        assert result.result == Decimal("0.5")
        assert result.unit == "x"

    def test_zero_debt(self) -> None:
        result = debt_to_equity(
            _fact("TotalDebt", "0"),
            _fact("Equity", "100"),
        )
        assert result.result == Decimal("0")

    def test_div_zero_equity_zero(self) -> None:
        result = debt_to_equity(
            _fact("TotalDebt", "50"),
            _fact("Equity", "0"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_div_zero_equity_negative(self) -> None:
        result = debt_to_equity(
            _fact("TotalDebt", "50"),
            _fact("Equity", "-1"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_missing_total_debt(self) -> None:
        result = debt_to_equity(None, _fact("Equity", "100"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_equity(self) -> None:
        result = debt_to_equity(_fact("TotalDebt", "50"), None)
        assert result.error_code == "MISSING_INPUT"


# ===========================================================================
# 9. Free Cash Flow
# ===========================================================================


class TestFreeCashFlow:
    """Tests for free_cash_flow — Requirement 4.1.  No division → no DIV_ZERO."""

    def test_typical_positive_fcf(self) -> None:
        result = free_cash_flow(
            _fact("OperatingCashFlow", "80"),
            _fact("Capex", "30"),
        )
        assert result.result == Decimal("50")
        assert result.unit == "USD"

    def test_negative_fcf(self) -> None:
        """Capex exceeds operating cash flow."""
        result = free_cash_flow(
            _fact("OperatingCashFlow", "20"),
            _fact("Capex", "50"),
        )
        assert result.result == Decimal("-30")

    def test_zero_capex(self) -> None:
        result = free_cash_flow(
            _fact("OperatingCashFlow", "80"),
            _fact("Capex", "0"),
        )
        assert result.result == Decimal("80")

    def test_zero_operating_cash_flow(self) -> None:
        result = free_cash_flow(
            _fact("OperatingCashFlow", "0"),
            _fact("Capex", "30"),
        )
        assert result.result == Decimal("-30")

    def test_missing_operating_cash_flow(self) -> None:
        result = free_cash_flow(None, _fact("Capex", "30"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_capex(self) -> None:
        result = free_cash_flow(_fact("OperatingCashFlow", "80"), None)
        assert result.error_code == "MISSING_INPUT"

    def test_no_div_zero_possible(self) -> None:
        """Even with zero capex there is no division, so no DIV_ZERO."""
        result = free_cash_flow(
            _fact("OperatingCashFlow", "80"),
            _fact("Capex", "0"),
        )
        assert result.error_code is None

    def test_restatement_warning(self) -> None:
        result = free_cash_flow(
            _fact("OperatingCashFlow", "80", restated=True),
            _fact("Capex", "30"),
        )
        assert result.result == Decimal("50")
        assert result.error_code == "RESTATEMENT_WARNING"


# ===========================================================================
# 10. Price-to-Earnings
# ===========================================================================


class TestPriceToEarnings:
    """Tests for price_to_earnings — Requirement 4.1."""

    def test_typical(self) -> None:
        result = price_to_earnings(
            _fact("Price", "30"),
            _fact("EPS", "2"),
        )
        assert result.result == Decimal("15")
        assert result.unit == "x"

    def test_div_zero_eps(self) -> None:
        result = price_to_earnings(
            _fact("Price", "30"),
            _fact("EPS", "0"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_negative_eps(self) -> None:
        """Negative EPS (loss) produces a negative P/E — not DIV_ZERO."""
        result = price_to_earnings(
            _fact("Price", "30"),
            _fact("EPS", "-2"),
        )
        assert result.result == Decimal("-15")
        assert result.error_code is None

    def test_missing_price(self) -> None:
        result = price_to_earnings(None, _fact("EPS", "2"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_eps(self) -> None:
        result = price_to_earnings(_fact("Price", "30"), None)
        assert result.error_code == "MISSING_INPUT"

    def test_restatement_warning(self) -> None:
        result = price_to_earnings(
            _fact("Price", "30"),
            _fact("EPS", "2", restated=True),
        )
        assert result.result == Decimal("15")
        assert result.error_code == "RESTATEMENT_WARNING"


# ===========================================================================
# 11. Price-to-Sales
# ===========================================================================


class TestPriceToSales:
    """Tests for price_to_sales — Requirement 4.1."""

    def test_typical(self) -> None:
        result = price_to_sales(
            _fact("MarketCap", "500"),
            _fact("Revenue", "100"),
        )
        assert result.result == Decimal("5")
        assert result.unit == "x"

    def test_div_zero_revenue(self) -> None:
        result = price_to_sales(
            _fact("MarketCap", "500"),
            _fact("Revenue", "0"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_div_zero_negative_revenue(self) -> None:
        """Negative revenue is treated as undefined for P/S."""
        result = price_to_sales(
            _fact("MarketCap", "500"),
            _fact("Revenue", "-10"),
        )
        assert result.result is None
        assert result.error_code == "DIV_ZERO"

    def test_missing_market_cap(self) -> None:
        result = price_to_sales(None, _fact("Revenue", "100"))
        assert result.error_code == "MISSING_INPUT"

    def test_missing_revenue(self) -> None:
        result = price_to_sales(_fact("MarketCap", "500"), None)
        assert result.error_code == "MISSING_INPUT"

    def test_restatement_warning(self) -> None:
        result = price_to_sales(
            _fact("MarketCap", "500"),
            _fact("Revenue", "100", restated=True),
        )
        assert result.result == Decimal("5")
        assert result.error_code == "RESTATEMENT_WARNING"


# ===========================================================================
# CalculationResult structural invariants (Requirement 4.2, 4.5)
# ===========================================================================


class TestCalculationResultStructure:
    """Verify that every result carries the required metadata fields."""

    def test_successful_result_has_no_error_code(self) -> None:
        result = gross_margin(_fact("Revenue", "100"), _fact("COGS", "40"))
        assert result.error_code is None
        assert result.result is not None

    def test_failed_result_has_null_result(self) -> None:
        result = gross_margin(_fact("Revenue", "0"), _fact("COGS", "40"))
        assert result.result is None

    def test_formula_description_always_present(self) -> None:
        for calc_fn, args in [
            (gross_margin, (_fact("Revenue", "100"), _fact("COGS", "40"))),
            (operating_margin, (_fact("OI", "20"), _fact("Revenue", "100"))),
        ]:
            result = calc_fn(*args)
            assert isinstance(result.formula_description, str)
            assert len(result.formula_description) > 0

    def test_input_fact_ids_match_inputs(self) -> None:
        """input_fact_ids must reference the UUIDs of the actual inputs."""
        f1 = _fact("Revenue", "100", fact_id="uid-rev")
        f2 = _fact("COGS", "40", fact_id="uid-cogs")
        result = gross_margin(f1, f2)
        assert set(result.input_fact_ids) == {"uid-rev", "uid-cogs"}

    def test_inputs_used_dict_populated(self) -> None:
        result = earnings_per_share(
            _fact("NetIncome", "1000"), _fact("Shares", "500", unit="shares"),
        )
        assert len(result.inputs_used) == 2

    def test_period_start_end_propagated(self) -> None:
        result = gross_margin(
            _fact("Revenue", "100", period_start=date(2023, 1, 1), period_end=date(2023, 12, 31)),
            _fact("COGS", "40", period_start=date(2023, 1, 1), period_end=date(2023, 12, 31)),
        )
        assert result.period_start == date(2023, 1, 1)
        assert result.period_end == date(2023, 12, 31)


# ===========================================================================
# compute_all
# ===========================================================================


class TestComputeAll:
    """Tests for compute_all bulk dispatcher — Requirement 4.1."""

    def _full_facts(self) -> dict:
        return {
            "revenue_current": _fact("Revenue", "110", period_start=CURRENT_START, period_end=CURRENT_END, fact_id="rev-cur"),
            "revenue_prior": _prior("Revenue", "100"),
            "cogs": _fact("COGS", "44"),
            "operating_income": _fact("OperatingIncome", "22"),
            "net_income": _fact("NetIncome", "15"),
            "shares": _fact("Shares", "1000", unit="shares"),
            "avg_equity": _fact("AvgEquity", "75"),
            "nopat": _fact("NOPAT", "18"),
            "invested_capital": _fact("InvestedCapital", "120"),
            "total_debt": _fact("TotalDebt", "60"),
            "equity": _fact("Equity", "75"),
            "operating_cash_flow": _fact("OCF", "30"),
            "capex": _fact("Capex", "10"),
            "price": _fact("Price", "50"),
            "eps": _fact("EPS", "2"),
            "market_cap": _fact("MarketCap", "5000"),
        }

    def test_returns_11_results(self) -> None:
        """compute_all always returns exactly 11 results (Requirement 4.1)."""
        results = compute_all(self._full_facts())
        assert len(results) == 11

    def test_all_results_are_calculation_result_instances(self) -> None:
        results = compute_all(self._full_facts())
        for r in results:
            assert isinstance(r, CalculationResult)

    def test_full_facts_all_succeed(self) -> None:
        """With a complete input dict, every result should be non-null."""
        results = compute_all(self._full_facts())
        for r in results:
            assert r.result is not None, f"{r.metric_name} returned None unexpectedly"

    def test_empty_dict_all_missing(self) -> None:
        """Empty dict → all 11 results have MISSING_INPUT."""
        results = compute_all({})
        for r in results:
            assert r.error_code == "MISSING_INPUT"

    def test_partial_dict_missing_handled(self) -> None:
        """Partial dict: metrics with missing inputs return MISSING_INPUT,
        metrics with present inputs may succeed."""
        facts = {
            "revenue_current": _fact("Revenue", "110", period_start=CURRENT_START, period_end=CURRENT_END),
            "cogs": _fact("COGS", "44"),
        }
        results = compute_all(facts)
        gross = next(r for r in results if r.formula_id == "gross_margin_v1")
        assert gross.result == Decimal("60")

    def test_returns_11_even_with_partial_dict(self) -> None:
        """compute_all always returns 11 items regardless of input coverage."""
        results = compute_all({"revenue_current": _fact("Revenue", "100", period_start=CURRENT_START, period_end=CURRENT_END)})
        assert len(results) == 11
