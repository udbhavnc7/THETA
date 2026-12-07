"""Unit tests for deterministic SEC fact selection and company analysis."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from financial_data.analysis import build_annual_series, build_company_brief
from financial_data.fact_selection import build_financial_model


def fact(
    tag: str,
    value: float,
    start: date,
    end: date,
    *,
    label: str | None = None,
    filed: datetime | None = None,
    unit: str = "USD",
    restated: bool = False,
):
    return SimpleNamespace(
        id=uuid4(),
        metric_name=label or tag.rsplit("/", 1)[-1],
        xbrl_tag=tag if "/" in tag else f"us-gaap/{tag}",
        value=Decimal(str(value)),
        unit=unit,
        period_start=start,
        period_end=end,
        fiscal_year=end.year,
        fiscal_quarter=None,
        restated=restated,
        publication_timestamp=filed or datetime(end.year, 11, 1, tzinfo=timezone.utc),
        retrieval_timestamp=filed or datetime(end.year, 11, 2, tzinfo=timezone.utc),
        source_url=None,
        filing_id=None,
    )


def annual_facts():
    """A small but complete three-year company."""
    return [
        # Revenue: overlapping tags, plus a Q4 three-month decoy.
        fact(
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            1000,
            date(2022, 1, 1),
            date(2022, 12, 31),
        ),
        fact("Revenues", 990, date(2022, 1, 1), date(2022, 12, 31)),
        fact(
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            1200,
            date(2023, 1, 1),
            date(2023, 12, 31),
        ),
        fact(
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            1500,
            date(2024, 1, 1),
            date(2024, 12, 31),
        ),
        fact(
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            425,
            date(2024, 10, 1),
            date(2024, 12, 31),
        ),
        # Costs and income.
        fact("CostOfGoodsAndServicesSold", 600, date(2024, 1, 1), date(2024, 12, 31)),
        fact("OperatingIncomeLoss", 300, date(2024, 1, 1), date(2024, 12, 31)),
        fact("NetIncomeLoss", 210, date(2024, 1, 1), date(2024, 12, 31)),
        fact(
            "EarningsPerShareDiluted",
            2.1,
            date(2024, 1, 1),
            date(2024, 12, 31),
            unit="USD/shares",
        ),
        fact(
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            100,
            date(2024, 1, 1),
            date(2024, 12, 31),
            unit="shares",
        ),
        fact(
            "NetCashProvidedByUsedInOperatingActivities",
            260,
            date(2024, 1, 1),
            date(2024, 12, 31),
        ),
        fact(
            "PaymentsToAcquirePropertyPlantAndEquipment",
            60,
            date(2024, 1, 1),
            date(2024, 12, 31),
        ),
        # Balance sheet: latest and prior year.
        fact("StockholdersEquity", 800, date(2024, 12, 31), date(2024, 12, 31)),
        fact("StockholdersEquity", 700, date(2023, 12, 31), date(2023, 12, 31)),
        fact("LongTermDebtNoncurrent", 300, date(2024, 12, 31), date(2024, 12, 31)),
        fact("LongTermDebtCurrent", 50, date(2024, 12, 31), date(2024, 12, 31)),
        fact("CashAndCashEquivalentsAtCarryingValue", 100, date(2024, 12, 31), date(2024, 12, 31)),
        # Tax inputs for NOPAT.
        fact("IncomeTaxExpenseBenefit", 60, date(2024, 1, 1), date(2024, 12, 31)),
        fact(
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            270,
            date(2024, 1, 1),
            date(2024, 12, 31),
        ),
    ]


class TestFactSelection:
    def test_tag_priority_selects_standard_revenue_tag(self):
        model = build_financial_model(annual_facts())
        assert model.inputs["revenue_current"].value == Decimal("1500")

    def test_quarterly_decoy_is_excluded(self):
        model = build_financial_model(annual_facts())
        # 425 is the Q4 three-month fact; the annual value is 1500.
        assert model.inputs["revenue_current"].value == Decimal("1500")

    def test_prior_year_revenue_and_growth_inputs(self):
        model = build_financial_model(annual_facts())
        assert model.inputs["revenue_prior"].value == Decimal("1200")
        assert "revenue_current" not in model.missing
        assert "revenue_prior" not in model.missing

    def test_latest_filed_restatement_wins(self):
        start, end = date(2024, 1, 1), date(2024, 12, 31)
        original = fact(
            "Revenues", 1000, start, end, filed=datetime(2025, 2, 1, tzinfo=timezone.utc)
        )
        restated = fact(
            "Revenues",
            1050,
            start,
            end,
            filed=datetime(2025, 6, 1, tzinfo=timezone.utc),
            restated=True,
        )
        model = build_financial_model([original, restated])
        assert model.inputs["revenue_current"].value == Decimal("1050")
        assert model.inputs["revenue_current"].restated is True

    def test_average_equity_and_total_debt(self):
        model = build_financial_model(annual_facts())
        assert model.inputs["equity"].value == Decimal("800")
        assert model.inputs["avg_equity"].value == Decimal("750")
        assert model.inputs["total_debt"].value == Decimal("350")

    def test_nopat_uses_reported_tax_rate(self):
        model = build_financial_model(annual_facts())
        # tax rate = 60 / 270 = 22.22%; NOPAT = 300 * (1 - 0.2222) = 233.33
        nopat = model.inputs["nopat"].value
        assert Decimal("233") < nopat < Decimal("234")
        assert model.inputs["invested_capital"].value == Decimal("1050")  # 800 + 350 - 100

    def test_fcf_inputs_are_available(self):
        model = build_financial_model(annual_facts())
        assert model.inputs["operating_cash_flow"].value == Decimal("260")
        assert model.inputs["capex"].value == Decimal("60")

    def test_price_inputs_are_missing_not_fabricated(self):
        model = build_financial_model(annual_facts())
        assert model.inputs["price"] is None
        assert model.inputs["market_cap"] is None
        assert "price" in model.missing

    def test_latest_interim_balance_sheet_is_not_mixed_with_annual_income(self):
        facts = annual_facts()
        # A later 10-Q balance sheet must not be paired with FY2024 income.
        facts.append(
            fact("StockholdersEquity", 999, date(2025, 3, 31), date(2025, 3, 31))
        )
        model = build_financial_model(facts)
        assert model.inputs["equity"].value == Decimal("800")
        assert model.inputs["avg_equity"].value == Decimal("750")


class TestAnnualSeries:
    def test_series_has_margins_and_growth(self):
        series = build_annual_series(annual_facts())
        latest = series[-1]
        assert latest["fiscal_year"] == 2024
        assert latest["revenue"] == Decimal("1500")
        assert latest["gross_margin"] == Decimal("60")
        assert latest["operating_margin"] == Decimal("20")
        assert latest["net_margin"] == Decimal("14")
        assert latest["free_cash_flow"] == Decimal("200")
        assert latest["revenue_growth"] == Decimal("25.00")

    def test_series_dedupes_quarterly_facts(self):
        series = build_annual_series(annual_facts())
        assert [row["fiscal_year"] for row in series] == [2022, 2023, 2024]
        assert all(row["revenue"] != Decimal("425") for row in series)


class TestCompanyBrief:
    def test_brief_is_deterministic_and_grounded(self):
        series = build_annual_series(annual_facts())
        brief = build_company_brief(
            company_name="Example Corp",
            ticker="EX",
            series=series,
            ratio_results=[],
            fact_count=len(annual_facts()),
            filing_count=3,
        )
        assert "Example Corp" in brief["headline"]
        assert any("Revenue" in item["detail"] or "revenue" in item["detail"] for item in brief["observations"])
        assert brief["coverage"]["annual_periods"] == 3
        assert brief["coverage"]["latest_period_end"] == "2024-12-31"

    def test_brief_reports_missing_data_without_inventing(self):
        brief = build_company_brief(
            company_name="Empty Corp",
            ticker=None,
            series=[],
            ratio_results=[],
            fact_count=0,
            filing_count=0,
        )
        assert "no annual financial facts" in brief["headline"]
        assert brief["observations"] == []
        assert brief["watchpoints"]

    def test_brief_flags_a_revenue_decline(self):
        facts = annual_facts()
        # Replace the latest revenue with a decline.
        for item in facts:
            if (
                item.xbrl_tag.endswith("RevenueFromContractWithCustomerExcludingAssessedTax")
                and item.period_end == date(2024, 12, 31)
                and item.period_start == date(2024, 1, 1)
            ):
                item.value = Decimal("900")
        series = build_annual_series(facts)
        brief = build_company_brief(
            company_name="Declining Corp",
            ticker="DC",
            series=series,
            ratio_results=[],
            fact_count=len(facts),
            filing_count=1,
        )
        assert any("declined" in warning.lower() for warning in brief["watchpoints"])
