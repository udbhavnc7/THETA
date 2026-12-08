"""Tests for prompt-context formatting of snapshot data."""

from __future__ import annotations

from typing import Any

from research.snapshot_builder import _metric_priority, format_financial_facts


class _Snapshot:
    def __init__(
        self,
        facts: dict[str, Any],
        calculations: dict[str, Any] | None = None,
    ) -> None:
        self.financial_facts_json = facts
        self.calculations_json = calculations or {}


def test_priority_ranks_core_metrics_first() -> None:
    assert _metric_priority("Revenues") < _metric_priority("SomeObscureTag")
    assert _metric_priority("NetIncomeLoss") < _metric_priority("SomeObscureTag")


def test_core_metrics_render_before_obscure_ones() -> None:
    snapshot = _Snapshot(
        {
            "ZzzObscureTag": {"value": 1, "unit": "USD"},
            "NetIncomeLoss": {"value": 100, "unit": "USD", "fiscal_year": 2026},
            "Revenues": {"value": 400, "unit": "USD", "fiscal_year": 2026},
        }
    )

    lines = [
        line
        for line in format_financial_facts(snapshot).splitlines()
        if line.startswith("- ")
    ]

    assert "Revenues" in lines[0]
    assert "NetIncomeLoss" in lines[1]
    assert "ZzzObscureTag" in lines[2]


def test_empty_snapshot_returns_explanatory_text() -> None:
    text = format_financial_facts(_Snapshot({}))

    assert "No financial facts" in text
