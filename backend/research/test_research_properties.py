"""Property-based tests for the Phase 3 research committee (Tasks 3.18-3.20).

Property 4 - Research Snapshot immutability: prompt formatting is a pure,
    deterministic read of the snapshot and never mutates its stored JSON.
Property 5 - Claim Ledger append-only: extraction is deterministic, re-running
    it over the same inputs never rewrites earlier entries, and every claim has
    a unique id and a category from the documented eight.
Property 6 - Verification status exhaustiveness: the Auditor can only ever
    persist one of the six documented outcomes (never ``pending``), and it
    returns exactly one result per input claim.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import hypothesis.strategies as st
from hypothesis import HealthCheck, given, settings

from agents.claim_extractor import collect_claim_seeds
from agents.schemas import ClaimCategory, ClaimStatus
from research.models import ResearchSnapshot
from research.snapshot_builder import (
    format_filing_references,
    format_filing_sections,
    format_financial_facts,
)
from verification.auditor_agent import AUDITOR_RESULTS, _coerce_verification_map

SETTINGS = settings(
    max_examples=30,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

_POSITIONS = {"positive", "negative", "neutral"}


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_text = st.text(min_size=0, max_size=40)

_claim_statement = st.one_of(
    _text,
    st.fixed_dictionaries({"description": _text, "metric": _text, "value": st.integers()}),
)

_bull_output = st.fixed_dictionaries(
    {},
    optional={
        "strengths": st.lists(_claim_statement, max_size=4),
        "competitive_advantages": st.lists(_text, max_size=3),
        "catalysts": st.lists(_text, max_size=3),
        "growth_analysis": _text,
        "risk_acknowledgment": _text,
    },
)

_bear_output = st.fixed_dictionaries(
    {},
    optional={
        "weaknesses": st.lists(_claim_statement, max_size=4),
        "risk_factors": st.lists(_text, max_size=3),
        "declining_metrics": st.lists(_text, max_size=3),
        "competitive_threats": st.lists(_text, max_size=3),
        "positive_evidence_acknowledgment": _text,
    },
)

_debate_entry = st.fixed_dictionaries(
    {},
    optional={
        "side": st.sampled_from(["bull", "bear", "debate"]),
        "stage": st.sampled_from(["rebuttal", "closing", "debate"]),
        "position": st.sampled_from(["positive", "negative", "neutral"]),
        "statements": st.lists(_text, max_size=3),
    },
)

_section = st.fixed_dictionaries(
    {},
    optional={
        "section_name": _text,
        "item_number": st.one_of(st.none(), _text),
        "text": st.text(max_size=120),
        "word_count": st.integers(min_value=0),
    },
)

_filing = st.fixed_dictionaries(
    {},
    optional={
        "accession_number": _text,
        "form_type": st.sampled_from(["10-K", "10-Q", "8-K"]),
        "filing_date": st.dates().map(str),
        "sections": st.lists(_section, max_size=3),
    },
)

_facts = st.dictionaries(
    _text,
    st.fixed_dictionaries(
        {},
        optional={
            "value": st.one_of(st.none(), st.floats(allow_nan=False, allow_infinity=False)),
            "unit": st.one_of(st.none(), _text),
            "period_end": st.one_of(st.none(), st.dates().map(str)),
            "fiscal_year": st.one_of(st.none(), st.integers(min_value=1990, max_value=2030)),
        },
    ),
    max_size=5,
)

_calculations = st.dictionaries(
    st.sampled_from(["revenue_growth_yoy", "gross_margin", "net_profit_margin"]),
    st.fixed_dictionaries(
        {},
        optional={
            "result": st.one_of(st.none(), st.floats(allow_nan=False, allow_infinity=False)),
            "unit": st.one_of(st.none(), _text),
            "error_code": st.one_of(st.none(), _text),
        },
    ),
    max_size=3,
)


def _snapshot(
    filings: list[dict],
    facts: dict,
    calculations: dict,
) -> ResearchSnapshot:
    """An in-memory snapshot (never flushed) for pure formatting tests."""
    return ResearchSnapshot(
        snapshot_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        model_version="mock-v1",
        prompt_version="v1.0",
        data_version="v1",
        company_profile_json={"name": "Test Co"},
        financial_facts_json=facts,
        calculations_json=calculations,
        filings_json=filings,
        evidence_references_json=[],
    )


# ---------------------------------------------------------------------------
# Property 4 - Research Snapshot immutability
# ---------------------------------------------------------------------------


@given(filings=st.lists(_filing, max_size=3), facts=_facts, calculations=_calculations)
@SETTINGS
def test_snapshot_formatting_never_mutates_the_snapshot(
    filings: list[dict], facts: dict, calculations: dict
) -> None:
    snapshot = _snapshot(filings, facts, calculations)
    before = (list(snapshot.filings_json), dict(snapshot.financial_facts_json), dict(snapshot.calculations_json))

    format_financial_facts(snapshot)
    format_filing_sections(snapshot)
    format_filing_references(snapshot)

    after = (list(snapshot.filings_json), dict(snapshot.financial_facts_json), dict(snapshot.calculations_json))
    assert before == after


@given(filings=st.lists(_filing, max_size=3), facts=_facts, calculations=_calculations)
@SETTINGS
def test_snapshot_formatting_is_deterministic(
    filings: list[dict], facts: dict, calculations: dict
) -> None:
    snapshot = _snapshot(filings, facts, calculations)
    assert format_financial_facts(snapshot) == format_financial_facts(snapshot)
    assert format_filing_sections(snapshot) == format_filing_sections(snapshot)
    assert format_filing_references(snapshot) == format_filing_references(snapshot)


# ---------------------------------------------------------------------------
# Property 5 - Claim Ledger append-only
# ---------------------------------------------------------------------------


@given(
    bull=_bull_output,
    bear=_bear_output,
    debate=st.lists(_debate_entry, max_size=4),
)
@SETTINGS
def test_claim_extraction_is_deterministic(bull: dict, bear: dict, debate: list[dict]) -> None:
    first = collect_claim_seeds(bull, bear, debate)
    second = collect_claim_seeds(bull, bear, debate)
    assert first == second


@given(
    bull=_bull_output,
    bear=_bear_output,
    debate=st.lists(_debate_entry, max_size=4),
)
@SETTINGS
def test_claim_categories_and_positions_are_exhaustive(
    bull: dict, bear: dict, debate: list[dict]
) -> None:
    for seed in collect_claim_seeds(bull, bear, debate):
        assert seed["category"] in ClaimCategory.ALL
        assert seed["position"] in _POSITIONS
        assert seed["statement"].strip()


@given(
    bull=_bull_output,
    bear=_bear_output,
    debate=st.lists(_debate_entry, max_size=3),
    extra=st.lists(_debate_entry, max_size=3),
)
@SETTINGS
def test_claim_extraction_is_append_only(
    bull: dict, bear: dict, debate: list[dict], extra: list[dict]
) -> None:
    """Re-running with more debate turns never changes earlier ledger entries."""
    original = collect_claim_seeds(bull, bear, debate)
    extended = collect_claim_seeds(bull, bear, debate + extra)
    assert extended[: len(original)] == original


@given(
    bull=_bull_output,
    bear=_bear_output,
    debate=st.lists(_debate_entry, max_size=5),
)
@SETTINGS
def test_claim_ids_are_unique(bull: dict, bear: dict, debate: list[dict]) -> None:
    ids = [seed["claim_id"] for seed in collect_claim_seeds(bull, bear, debate)]
    assert len(ids) == len(set(ids))


# ---------------------------------------------------------------------------
# Property 6 - Verification status exhaustiveness
# ---------------------------------------------------------------------------

_arbitrary_status = st.one_of(
    st.sampled_from(list(AUDITOR_RESULTS) + [ClaimStatus.pending, "", "nonsense", "VERIFIED"]),
    _text,
)


@given(
    claim_ids=st.sets(st.uuids().map(str), min_size=1, max_size=4),
    statuses=st.lists(_arbitrary_status, max_size=6),
    justification=_text,
)
@SETTINGS
def test_auditor_outputs_only_the_six_documented_statuses(
    claim_ids: set[str], statuses: list[str], justification: str
) -> None:
    payload = {
        "verification_results": {
            claim_id: {
                "status": statuses[index % len(statuses)] if statuses else "",
                "justification": justification,
            }
            for index, claim_id in enumerate(claim_ids)
        }
    }

    results = _coerce_verification_map(payload, set(claim_ids))

    assert set(results) == claim_ids
    for result in results.values():
        assert result["status"] in AUDITOR_RESULTS
        assert result["status"] != ClaimStatus.pending


@given(
    claim_ids=st.sets(st.uuids().map(str), min_size=1, max_size=4),
    unknown=st.sets(st.uuids().map(str), min_size=1, max_size=3),
    statuses=st.lists(_arbitrary_status, max_size=5),
)
@SETTINGS
def test_auditor_ignores_unknown_claims_and_fills_missing_ones(
    claim_ids: set[str], unknown: set[str], statuses: list[str]
) -> None:
    expected = claim_ids - unknown
    if not expected:
        return

    payload = {
        "verification_results": {
            claim_id: {
                "status": statuses[index % len(statuses)] if statuses else "",
            }
            for index, claim_id in enumerate(unknown | claim_ids)
        }
    }
    results = _coerce_verification_map(payload, expected)
    assert set(results) == expected


@given(payload=st.one_of(st.text(), st.lists(st.text()), st.dictionaries(_text, st.text())))
@SETTINGS
def test_auditor_rejects_or_normalises_malformed_payloads(payload: object) -> None:
    """Arbitrary model output must never escape as an invalid status."""
    expected = {"claim-a", "claim-b"}
    try:
        results = _coerce_verification_map(payload, expected)  # type: ignore[arg-type]
    except ValueError:
        return
    assert set(results) == expected
    assert all(result["status"] in AUDITOR_RESULTS for result in results.values())
