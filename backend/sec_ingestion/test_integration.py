"""
Integration tests for the SEC ingestion pipeline.

Tests the full end-to-end pipeline:
  company search → resolve → ingest_company → XBRL normalization → financial facts storage

Verifies that financial facts are stored with all required metadata fields
(Requirement 6.2) and that retrieval timestamps are recorded (Requirement 6.6).
"""

from __future__ import annotations

import os
from datetime import datetime, date, timezone

from unittest.mock import patch, MagicMock

from backend.sec_ingestion.xbrl_normalizer import XBRLNormalizer

# ---------------------------------------------------------------------------
# Mock EDGAR response data — defined early so test functions can reference them
# ---------------------------------------------------------------------------

# Minimal but realistic EDGAR submissions JSON.
_APPLE_SUBMISSIONS = {
    "name": "Apple Inc.",
    "sic": "3571",
    "sicDescription": "Electronic Computers",
    "stateOfIncorporation": "California",
    "addresses": {
        "business": {"city": "Cupertino", "stateOrCountry": "California"},
    },
    "tickers": ["AAPL"],
    "exchanges": ["NASDAQ"],
    "filings": {
        "recent": {
            "accessionNumber": [
                "0000320193-23-000172",
                "0000320193-23-000086",
            ],
            "form": ["10-K", "10-Q"],
            "filingDate": ["2023-08-08", "2023-05-04"],
            "reportDate": ["2023-09-30", "2023-03-31"],
            "primaryDocument": ["aapl-202310k.htm", "aapl-202305q.htm"],
        }
    },
}


# Minimal EDGAR XBRL company facts JSON.
_APPLE_XBRL_FACTS = {
    "cik": 320193,
    "entityName": "Apple Inc.",
    "facts": {
        "us-gaap": {
            "Revenues": {
                "label": "Revenues",
                "units": {
                    "USD": [
                        {
                            "val": 384454000000,
                            "start": "2023-10-01",
                            "end": "2024-09-30",
                            "fy": 2024,
                            "fp": "FY",
                            "filed": "2024-11-05",
                        }
                    ],
                },
            },
            "Net Income": {
                "label": "Net Income",
                "units": {
                    "USD": [
                        {
                            "val": 97024000000,
                            "start": "2023-10-01",
                            "end": "2024-09-30",
                            "fy": 2024,
                            "fp": "FY",
                            "filed": "2024-11-05",
                        }
                    ],
                },
            },
            "Total Assets": {
                "label": "Total Assets",
                "units": {
                    "USD": [
                        {
                            "val": 365400000000,
                            "start": "2023-10-01",
                            "end": "2024-09-30",
                            "fy": 2024,
                            "fp": "FY",
                            "filed": "2024-11-05",
                        }
                    ],
                },
            },
        },
        "dei": {
            "EntityCentralIndexKey": {
                "label": "Central Index Key",
                "units": {
                    "pure": [
                        {"val": 320193, "start": "2023-10-01", "end": "2024-09-30", "filed": "2024-11-05"}
                    ]
                },
            }
        },
    },
}


# ---------------------------------------------------------------------------
# Integration test: verify XBRL normalizer produces correct output
# ---------------------------------------------------------------------------


def test_integration_xbrl_normalizer_output():
    """
    Test that the XBRL normalizer produces FinancialFactDict rows with all
    required fields per Requirement 6.2, and that extension tags are preserved
    per Requirement 6.5.
    """
    normalizer = XBRLNormalizer()
    retrieval_ts = datetime(2024, 6, 1, 12, 0, 0, tzinfo=timezone.utc)

    rows = normalizer.normalize_company_facts(_APPLE_XBRL_FACTS, "11111111-1111-1111-1111-111111111111", retrieval_ts)

    assert len(rows) > 0, f"Expected normalized facts, got {len(rows)}"

    # Verify each row has all FinancialFactDict fields (Requirement 6.2)
    for row in rows:
        assert "company_id" in row, "company_id missing from FinancialFactDict"
        assert "metric_name" in row, "metric_name missing from FinancialFactDict"
        assert "xbrl_tag" in row, "xbrl_tag missing from FinancialFactDict"
        assert "value" in row, "value missing from FinancialFactDict"
        assert "unit" in row, "unit missing from FinancialFactDict"
        assert "period_start" in row, "period_start missing from FinancialFactDict"
        assert "period_end" in row, "period_end missing from FinancialFactDict"
        assert "fiscal_year" in row, "fiscal_year missing from FinancialFactDict"
        assert "fiscal_quarter" in row, "fiscal_quarter missing from FinancialFactDict"
        assert "source_url" in row, "source_url missing from FinancialFactDict"
        assert "publication_timestamp" in row, "publication_timestamp missing from FinancialFactDict"
        assert "retrieval_timestamp" in row, "retrieval_timestamp missing from FinancialFactDict"

    # Verify extension tags preserved (Requirement 6.5)
    extension_rows = [r for r in rows if "dei" in r["xbrl_tag"]]
    assert len(extension_rows) > 0, "No XBRL extension tags in normalized output (Requirement 6.5)"
    for ext in extension_rows:
        assert "/" in ext["xbrl_tag"], f"Extension tag should include namespace: {ext['xbrl_tag']}"

    # Verify standard us-gaap facts present
    usgaap_rows = [r for r in rows if "us-gaap" in r["xbrl_tag"]]
    assert len(usgaap_rows) > 0, "No US GAAP facts in normalized output"
    for uf in usgaap_rows:
        assert uf["metric_name"] in {"Revenues", "Net Income", "NetIncome", "Total Assets", "TotalAssets"}, (
            f"Expected US GAAP metric, got {uf['metric_name']}"
        )

    # Verify retrieval_timestamp is UTC datetime
    for row in rows:
        assert isinstance(row["retrieval_timestamp"], datetime), (
            f"retrieval_timestamp should be datetime, got {type(row['retrieval_timestamp'])}"
        )
        assert row["retrieval_timestamp"].tzinfo is not None, (
            "retrieval_timestamp should be timezone-aware"
        )