"""Tests for eager filing-parse selection."""

from __future__ import annotations

from datetime import date

from sec_ingestion.tasks import _select_filings_for_parsing


class _Filing:
    def __init__(self, form_type: str, filing_date: date) -> None:
        self.form_type = form_type
        self.filing_date = filing_date


def test_selection_prefers_annual_and_quarterly_reports() -> None:
    filings = [
        _Filing("8-K", date(2026, 11, 2)),
        _Filing("10-K", date(2026, 11, 1)),
        _Filing("4", date(2026, 10, 30)),
        _Filing("10-Q", date(2026, 10, 29)),
        _Filing("144", date(2026, 10, 28)),
        _Filing("10-Q", date(2026, 10, 27)),
        _Filing("10-K", date(2025, 11, 1)),
        _Filing("10-Q", date(2025, 10, 25)),
    ]

    selected = _select_filings_for_parsing(filings, limit=12)

    assert [filing.form_type for filing in selected] == [
        "10-K",
        "10-K",
        "10-Q",
        "10-Q",
        "10-Q",
        "8-K",
        "4",
        "144",
    ]


def test_selection_respects_limit_without_dropping_key_reports() -> None:
    filings = [
        _Filing("8-K", date(2026, 11, 6)),
        _Filing("8-K", date(2026, 11, 5)),
        _Filing("10-Q", date(2026, 11, 4)),
        _Filing("10-K", date(2026, 11, 3)),
        _Filing("4", date(2026, 11, 2)),
    ]

    selected = _select_filings_for_parsing(filings, limit=3)

    assert [filing.form_type for filing in selected] == ["10-K", "10-Q", "8-K"]
