"""
Unit tests for XBRLNormalizer.

Covers (≥10 cases):
 1.  Standard us-gaap tag is included and xbrl_tag formatted correctly.
 2.  Extension (custom namespace) tag is NOT discarded (Requirement 6.5).
 3.  dei tag is handled like any other namespace.
 4.  Multiple unit types (USD + shares) for the same concept produce separate rows.
 5.  Duration fact: period_start = start date, period_end = end date.
 6.  Instant fact (no "start"): period_start == period_end == end date.
 7.  Fact with null val is skipped.
 8.  Fact with missing val key is skipped.
 9.  Fiscal quarter mapping: FY → None, Q1 → 1, Q2 → 2, Q3 → 3, Q4 → 4.
10.  source_url is constructed from CIK and accession number (dashes stripped).
11.  publication_timestamp is a UTC datetime derived from the "filed" field.
12.  String-encoded numeric val is coerced to float.
13.  Empty facts JSON returns an empty list without raising.
14.  Metric name falls back to concept name when "label" is absent.
15.  retrieval_timestamp is propagated to every row unchanged.
16.  Facts with a missing "end" date are skipped (no period_end).
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone

import pytest

# ---------------------------------------------------------------------------
# Environment stubs (required before importing any backend module that pulls
# in config.py, which calls pydantic-settings with required fields).
# ---------------------------------------------------------------------------
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("SECRET_KEY", "test-secret-key-32-chars-minimum!")

from backend.sec_ingestion.xbrl_normalizer import FinancialFactDict, XBRLNormalizer  # noqa: E402

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

COMPANY_ID = "11111111-1111-1111-1111-111111111111"
RETRIEVAL_TS = datetime(2024, 6, 1, 12, 0, 0, tzinfo=timezone.utc)

# A minimal but realistic EDGAR XBRL company facts JSON.
_APPLE_CIK = 320193


def _make_raw_facts(facts_dict: dict) -> dict:
    """Wrap a facts namespace dict in the standard EDGAR envelope."""
    return {
        "cik": _APPLE_CIK,
        "entityName": "Test Corp",
        "facts": facts_dict,
    }


def _make_entry(
    *,
    val=1_000_000,
    start: str | None = "2022-10-01",
    end: str = "2023-09-30",
    accn: str = "0000320193-23-000106",
    fy: int | None = 2023,
    fp: str | None = "FY",
    filed: str = "2023-11-03",
    form: str = "10-K",
    frame: str | None = "CY2023",
) -> dict:
    """Convenience builder for a single EDGAR unit-entry dict."""
    entry: dict = {
        "end": end,
        "val": val,
        "accn": accn,
        "fy": fy,
        "fp": fp,
        "form": form,
        "filed": filed,
    }
    if start is not None:
        entry["start"] = start
    if frame is not None:
        entry["frame"] = frame
    return entry


# ---------------------------------------------------------------------------
# 1. Standard us-gaap tag
# ---------------------------------------------------------------------------


def test_standard_usgaap_tag_included():
    """A standard us-gaap concept produces a row with xbrl_tag = 'us-gaap/Revenues'."""
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [_make_entry()]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert len(rows) == 1
    assert rows[0]["xbrl_tag"] == "us-gaap/Revenues"
    assert rows[0]["metric_name"] == "Revenues"
    assert rows[0]["unit"] == "USD"


# ---------------------------------------------------------------------------
# 2. Extension namespace tag is NOT discarded (Requirement 6.5)
# ---------------------------------------------------------------------------


def test_extension_tag_not_discarded():
    """
    A company-extension concept (non us-gaap/dei namespace) must be included
    and xbrl_tag must carry the full 'namespace/concept' string.
    """
    raw = _make_raw_facts(
        {
            "aapl": {
                "RevenueFromContractWithCustomerExcludingAssessedTaxNetOfReturns": {
                    "label": "Net Revenue (custom)",
                    "units": {"USD": [_make_entry()]},
                }
            }
        }
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert len(rows) == 1
    assert rows[0]["xbrl_tag"].startswith("aapl/")
    assert "RevenueFromContractWithCustomerExcludingAssessedTaxNetOfReturns" in rows[0]["xbrl_tag"]


# ---------------------------------------------------------------------------
# 3. dei namespace tag is treated like any other namespace
# ---------------------------------------------------------------------------


def test_dei_tag_included():
    """dei (Document and Entity Information) concepts must be normalized."""
    raw = _make_raw_facts(
        {"dei": {"EntityCommonStockSharesOutstanding": {"label": "Common Stock Shares Outstanding", "units": {"shares": [_make_entry(val=15_634_232_000, start=None, fp="Q1")]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert len(rows) == 1
    assert rows[0]["xbrl_tag"] == "dei/EntityCommonStockSharesOutstanding"
    assert rows[0]["unit"] == "shares"


# ---------------------------------------------------------------------------
# 4. Multiple unit types produce separate rows
# ---------------------------------------------------------------------------


def test_multiple_units_produce_separate_rows():
    """EPS concept with both USD-per-share and USD units must yield two rows."""
    entry_usd = _make_entry(val=6.13)
    entry_shares = _make_entry(val=15_800_000_000, start=None, fp="Q4")

    raw = _make_raw_facts(
        {
            "us-gaap": {
                "EarningsPerShareBasic": {
                    "label": "EPS Basic",
                    "units": {
                        "USD/shares": [entry_usd],
                        "shares": [entry_shares],
                    },
                }
            }
        }
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert len(rows) == 2
    units = {r["unit"] for r in rows}
    assert units == {"USD/shares", "shares"}


# ---------------------------------------------------------------------------
# 5. Duration fact: period_start and period_end from "start" and "end"
# ---------------------------------------------------------------------------


def test_duration_fact_period_dates():
    """Duration facts (with 'start') must set period_start to the start date."""
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [
            _make_entry(start="2022-10-01", end="2023-09-30")
        ]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert rows[0]["period_start"] == date(2022, 10, 1)
    assert rows[0]["period_end"] == date(2023, 9, 30)


# ---------------------------------------------------------------------------
# 6. Instant fact (no "start"): period_start == period_end
# ---------------------------------------------------------------------------


def test_instant_fact_period_start_equals_period_end():
    """
    Instant facts (balance sheet items with no 'start') must have
    period_start set equal to period_end.
    """
    raw = _make_raw_facts(
        {"us-gaap": {"Assets": {"label": "Total Assets", "units": {"USD": [
            _make_entry(start=None, end="2023-09-30", fp="FY")
        ]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert rows[0]["period_start"] == date(2023, 9, 30)
    assert rows[0]["period_end"] == date(2023, 9, 30)


# ---------------------------------------------------------------------------
# 7. Fact with null val is skipped
# ---------------------------------------------------------------------------


def test_null_val_is_skipped():
    """An entry where val is explicitly null must not produce a row."""
    null_entry = {
        "end": "2023-09-30",
        "val": None,
        "accn": "0000320193-23-000106",
        "fy": 2023,
        "fp": "FY",
        "form": "10-K",
        "filed": "2023-11-03",
    }
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [null_entry]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert rows == []


# ---------------------------------------------------------------------------
# 8. Fact with missing val key is skipped
# ---------------------------------------------------------------------------


def test_missing_val_key_is_skipped():
    """An entry with no 'val' key at all must not produce a row."""
    no_val_entry = {
        "end": "2023-09-30",
        "accn": "0000320193-23-000106",
        "fy": 2023,
        "fp": "FY",
        "form": "10-K",
        "filed": "2023-11-03",
    }
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [no_val_entry]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert rows == []


# ---------------------------------------------------------------------------
# 9. Fiscal quarter mapping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fp_code, expected_quarter",
    [
        ("FY", None),
        ("Q1", 1),
        ("Q2", 2),
        ("Q3", 3),
        ("Q4", 4),
    ],
)
def test_fiscal_quarter_mapping(fp_code, expected_quarter):
    """EDGAR fp codes must map to the correct fiscal_quarter integer (or None)."""
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [
            _make_entry(fp=fp_code)
        ]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert len(rows) == 1
    assert rows[0]["fiscal_quarter"] == expected_quarter


# ---------------------------------------------------------------------------
# 10. source_url construction from CIK and accession number
# ---------------------------------------------------------------------------


def test_source_url_constructed_from_cik_and_accession():
    """
    source_url must be built as
    'https://www.sec.gov/Archives/edgar/data/{cik}/{accession_nodash}/'.
    """
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [
            _make_entry(accn="0000320193-23-000106")
        ]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    expected_url = (
        "https://www.sec.gov/Archives/edgar/data/320193/000032019323000106/"
    )
    assert rows[0]["source_url"] == expected_url


# ---------------------------------------------------------------------------
# 11. publication_timestamp from "filed" date
# ---------------------------------------------------------------------------


def test_publication_timestamp_from_filed_date():
    """publication_timestamp must be a UTC midnight datetime from the 'filed' string."""
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [
            _make_entry(filed="2023-11-03")
        ]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    expected_ts = datetime(2023, 11, 3, tzinfo=timezone.utc)
    assert rows[0]["publication_timestamp"] == expected_ts


# ---------------------------------------------------------------------------
# 12. String-encoded numeric val is coerced to float
# ---------------------------------------------------------------------------


def test_string_encoded_val_is_coerced():
    """val stored as a string in the JSON must be cast to a numeric type."""
    string_val_entry = {
        "end": "2023-09-30",
        "start": "2022-10-01",
        "val": "383285000000",  # string, not int
        "accn": "0000320193-23-000106",
        "fy": 2023,
        "fp": "FY",
        "form": "10-K",
        "filed": "2023-11-03",
    }
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [string_val_entry]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert len(rows) == 1
    assert rows[0]["value"] == float("383285000000")
    assert isinstance(rows[0]["value"], float)


# ---------------------------------------------------------------------------
# 13. Empty facts JSON returns empty list
# ---------------------------------------------------------------------------


def test_empty_facts_returns_empty_list():
    """An empty 'facts' dict must produce zero rows and no exception."""
    raw = {"cik": 320193, "entityName": "Empty Corp", "facts": {}}
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert rows == []


# ---------------------------------------------------------------------------
# 14. Metric name falls back to concept name when "label" is absent
# ---------------------------------------------------------------------------


def test_metric_name_falls_back_to_concept_name():
    """When 'label' is missing, metric_name must equal the concept key."""
    raw = _make_raw_facts(
        {"us-gaap": {"NetIncomeLoss": {"units": {"USD": [_make_entry()]}}}}
        # no "label" key
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert rows[0]["metric_name"] == "NetIncomeLoss"


# ---------------------------------------------------------------------------
# 15. retrieval_timestamp is propagated to every row
# ---------------------------------------------------------------------------


def test_retrieval_timestamp_propagated():
    """retrieval_timestamp on every row must equal the value passed to normalize_company_facts."""
    custom_ts = datetime(2025, 1, 15, 8, 30, 0, tzinfo=timezone.utc)
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [_make_entry()]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, custom_ts)

    assert all(r["retrieval_timestamp"] == custom_ts for r in rows)


# ---------------------------------------------------------------------------
# 16. Facts with a missing "end" date are skipped
# ---------------------------------------------------------------------------


def test_missing_end_date_skipped():
    """An entry with no 'end' field must be dropped (period_end is mandatory)."""
    no_end_entry = {
        "start": "2022-10-01",
        "val": 383285000000,
        "accn": "0000320193-23-000106",
        "fy": 2023,
        "fp": "FY",
        "form": "10-K",
        "filed": "2023-11-03",
    }
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [no_end_entry]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert rows == []


# ---------------------------------------------------------------------------
# 17. Mixed valid and invalid entries: only valid ones are returned
# ---------------------------------------------------------------------------


def test_mixed_valid_and_invalid_entries():
    """
    A batch with some null-val entries and some valid entries must return only
    the valid rows.
    """
    entries = [
        _make_entry(val=100, end="2021-09-30", start="2020-10-01", fy=2021),
        {"end": "2022-09-30", "val": None, "accn": "0000320193-22-000111", "fp": "FY", "filed": "2022-10-28"},  # skip: null val
        _make_entry(val=200, end="2022-09-30", start="2021-10-01", fy=2022),
        {"start": "2022-10-01", "val": 300, "accn": "0000320193-23-000106", "fp": "FY", "filed": "2023-11-03"},  # skip: no end
    ]
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": entries}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    # Only the two entries with valid val and end date survive.
    assert len(rows) == 2
    values = {r["value"] for r in rows}
    assert values == {100.0, 200.0}


# ---------------------------------------------------------------------------
# 18. company_id is propagated to every row
# ---------------------------------------------------------------------------


def test_company_id_propagated():
    """company_id on every row must equal the value passed to normalize_company_facts."""
    specific_id = "aaaabbbb-cccc-dddd-eeee-ffffaaaabbbb"
    raw = _make_raw_facts(
        {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": [_make_entry()]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, specific_id, RETRIEVAL_TS)

    assert all(r["company_id"] == specific_id for r in rows)


# ---------------------------------------------------------------------------
# 19. fiscal_year is None for instant facts that have no fy field
# ---------------------------------------------------------------------------


def test_fiscal_year_none_when_absent():
    """When an entry carries no 'fy' key, fiscal_year must be None."""
    no_fy_entry = {
        "end": "2023-09-30",
        "val": 2_702_000_000_000,
        "accn": "0000320193-23-000106",
        "fp": "FY",
        "form": "10-K",
        "filed": "2023-11-03",
        # "fy" key intentionally omitted
    }
    raw = _make_raw_facts(
        {"us-gaap": {"Assets": {"label": "Total Assets", "units": {"USD": [no_fy_entry]}}}}
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    assert rows[0]["fiscal_year"] is None


# ---------------------------------------------------------------------------
# 20. Multiple namespaces in a single call all produce rows
# ---------------------------------------------------------------------------


def test_multiple_namespaces_all_included():
    """
    When a company facts JSON carries us-gaap, dei, AND a custom extension
    namespace, rows from all three must appear in the result.
    """
    raw = _make_raw_facts(
        {
            "us-gaap": {
                "Revenues": {"label": "Revenues", "units": {"USD": [_make_entry()]}}
            },
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "label": "Shares Outstanding",
                    "units": {"shares": [_make_entry(start=None, fp="Q4")]},
                }
            },
            "customco": {
                "NonGAAPAdjustedRevenue": {
                    "label": "Adjusted Revenue",
                    "units": {"USD": [_make_entry()]},
                }
            },
        }
    )
    normalizer = XBRLNormalizer()
    rows = normalizer.normalize_company_facts(raw, COMPANY_ID, RETRIEVAL_TS)

    namespaces = {r["xbrl_tag"].split("/")[0] for r in rows}
    assert namespaces == {"us-gaap", "dei", "customco"}
    assert len(rows) == 3
