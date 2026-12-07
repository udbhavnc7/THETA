"""Tests for deterministic judge-report fallbacks."""

from __future__ import annotations

from agents.schemas import ClaimStatus
from judging.judge_agent import _statements_for_status


def test_statements_for_status_maps_refuted_claims() -> None:
    ledger = [
        {"claim_id": "c1", "statement": "Revenue grew 20%."},
        {"claim_id": "c2", "statement": "Debt is risk-free."},
        {"claim_id": "c3", "statement": "Margins improved."},
    ]
    results = {
        "c1": {"status": ClaimStatus.verified},
        "c2": {"status": ClaimStatus.refuted},
        "c3": {"status": ClaimStatus.unverified},
    }

    assert _statements_for_status(results, ledger, ClaimStatus.refuted) == [
        "Debt is risk-free."
    ]


def test_statements_for_status_ignores_unknown_claims() -> None:
    assert (
        _statements_for_status(
            {"missing": {"status": ClaimStatus.contradicted}},
            [{"claim_id": "c1", "statement": "A claim."}],
            ClaimStatus.contradicted,
        )
        == []
    )
