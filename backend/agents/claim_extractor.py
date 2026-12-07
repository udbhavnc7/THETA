"""Claim Ledger writer for the AI Research Committee (Phase 3, Task 3.8).

Parses the Bull/Bear opening arguments, the debate rebuttals, and the closing
statements into structured claims, classifies each into one of the eight
categories, and appends it to the ``claims`` table with status ``pending``.

The extraction is deterministic: it never asks a second model to rewrite the
analysts' words, which keeps the Claim Ledger auditable and prevents an
extractor step from inventing facts.  Writes are append-only — existing rows are
never updated or deleted (Requirement 9.4).

Requirement references
----------------------
- 9.1  claim extraction from analyst output
- 9.2  eight claim categories
- 9.3  new claims start as ``pending``
- 9.4  append-only Claim Ledger
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.schemas import ClaimCategory, ClaimStatus
from research.models import Claim

logger = logging.getLogger(__name__)

_MAX_STATEMENT_CHARS = 2_000

# Category keyword rules.  Earlier rules win, so the most specific categories
# come first (a "competitive threat" is a threat, not a generic risk).
_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        ClaimCategory.declining,
        ("declin", "decreas", "fell", "falling", "contraction", "deteriorat",
         "margin compression", "loss widened", "slowdown"),
    ),
    (
        ClaimCategory.threat,
        ("competitive threat", "competitor", "competition", "market share loss",
         "disrupt", "new entrant", "price war"),
    ),
    (
        ClaimCategory.governance,
        ("governance", "board", "compliance", "ethic", "audit committee",
         "executive compensation", "insider", "regulatory sanction"),
    ),
    (
        ClaimCategory.catalyst,
        ("catalyst", "upcoming", "product launch", "regulatory approval",
         "earnings date", "acquisition", "divestiture", "guidance raise"),
    ),
    (
        ClaimCategory.growth,
        ("growth", "grew", "increase", "expanding", "expansion", "record revenue",
         "accelerat", "outperform"),
    ),
    (
        ClaimCategory.competitive,
        ("competitive advantage", "moat", "brand", "market position",
         "pricing power", "switching cost", "network effect", "scale advantage"),
    ),
    (
        ClaimCategory.risk,
        ("risk", "downside", "uncertain", "headwind", "exposure", "litigation",
         "leverage", "impairment", "volatil", "macro"),
    ),
)


def classify_claim(statement: str) -> str:
    """Return exactly one of the eight ``ClaimCategory`` values."""
    text = (statement or "").lower()
    for category, keywords in _CATEGORY_RULES:
        if any(keyword in text for keyword in keywords):
            return category
    return ClaimCategory.other


def _clean_statement(value: Any) -> str:
    text = " ".join(str(value or "").split())
    return text[:_MAX_STATEMENT_CHARS]


def _claim_seed(
    *,
    claim_id: str,
    statement: Any,
    position: str,
    source: str,
    category: Optional[str] = None,
    metric: Any = None,
    value: Any = None,
) -> Optional[Dict[str, Any]]:
    cleaned = _clean_statement(statement)
    if not cleaned:
        return None
    return {
        "claim_id": claim_id,
        "category": category or classify_claim(cleaned),
        "statement": cleaned,
        "position": position,
        "support_evidence_json": {
            "source": source,
            "metric": metric,
            "value": value,
        },
    }


def _iterate_items(value: Any) -> Iterable[Any]:
    if isinstance(value, list):
        return value
    return []


def _collect_claim_seeds(
    bull_output: Dict[str, Any],
    bear_output: Dict[str, Any],
    debate_statements: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    seeds: List[Dict[str, Any]] = []

    # ── Bull opening ────────────────────────────────────────────────────
    for index, strength in enumerate(_iterate_items(bull_output.get("strengths"))):
        if isinstance(strength, dict):
            seed = _claim_seed(
                claim_id=f"c_bull_strength_{index:03d}",
                statement=strength.get("description"),
                position="positive",
                source="bull_opening",
                metric=strength.get("metric"),
                value=strength.get("value"),
            )
        else:
            seed = _claim_seed(
                claim_id=f"c_bull_strength_{index:03d}",
                statement=strength,
                position="positive",
                source="bull_opening",
            )
        if seed:
            seeds.append(seed)

    for index, item in enumerate(_iterate_items(bull_output.get("competitive_advantages"))):
        seed = _claim_seed(
            claim_id=f"c_bull_advantage_{index:03d}",
            statement=item,
            position="positive",
            source="bull_opening",
            category=ClaimCategory.competitive,
        )
        if seed:
            seeds.append(seed)

    for index, item in enumerate(_iterate_items(bull_output.get("catalysts"))):
        seed = _claim_seed(
            claim_id=f"c_bull_catalyst_{index:03d}",
            statement=item,
            position="positive",
            source="bull_opening",
            category=ClaimCategory.catalyst,
        )
        if seed:
            seeds.append(seed)

    growth = bull_output.get("growth_analysis")
    if growth:
        seed = _claim_seed(
            claim_id="c_bull_growth_000",
            statement=growth,
            position="positive",
            source="bull_opening",
            category=ClaimCategory.growth,
        )
        if seed:
            seeds.append(seed)

    risk_ack = bull_output.get("risk_acknowledgment")
    if risk_ack:
        seed = _claim_seed(
            claim_id="c_bull_risk_ack_000",
            statement=risk_ack,
            position="negative",
            source="bull_opening",
            category=ClaimCategory.risk,
        )
        if seed:
            seeds.append(seed)

    # ── Bear opening ────────────────────────────────────────────────────
    for index, weakness in enumerate(_iterate_items(bear_output.get("weaknesses"))):
        if isinstance(weakness, dict):
            seed = _claim_seed(
                claim_id=f"c_bear_weakness_{index:03d}",
                statement=weakness.get("description"),
                position="negative",
                source="bear_opening",
                metric=weakness.get("metric"),
                value=weakness.get("value"),
            )
        else:
            seed = _claim_seed(
                claim_id=f"c_bear_weakness_{index:03d}",
                statement=weakness,
                position="negative",
                source="bear_opening",
            )
        if seed:
            seeds.append(seed)

    for index, item in enumerate(_iterate_items(bear_output.get("risk_factors"))):
        seed = _claim_seed(
            claim_id=f"c_bear_risk_{index:03d}",
            statement=item,
            position="negative",
            source="bear_opening",
            category=ClaimCategory.risk,
        )
        if seed:
            seeds.append(seed)

    for index, item in enumerate(_iterate_items(bear_output.get("declining_metrics"))):
        seed = _claim_seed(
            claim_id=f"c_bear_declining_{index:03d}",
            statement=item,
            position="negative",
            source="bear_opening",
            category=ClaimCategory.declining,
        )
        if seed:
            seeds.append(seed)

    for index, item in enumerate(_iterate_items(bear_output.get("competitive_threats"))):
        seed = _claim_seed(
            claim_id=f"c_bear_threat_{index:03d}",
            statement=item,
            position="negative",
            source="bear_opening",
            category=ClaimCategory.threat,
        )
        if seed:
            seeds.append(seed)

    positive_ack = bear_output.get("positive_evidence_acknowledgment")
    if positive_ack:
        seed = _claim_seed(
            claim_id="c_bear_positive_ack_000",
            statement=positive_ack,
            position="positive",
            source="bear_opening",
            category=ClaimCategory.other,
        )
        if seed:
            seeds.append(seed)

    # ── Rebuttals and closings ──────────────────────────────────────────
    # claim_id must stay unique within the ledger even if two turns share the
    # same side/stage (their per-entry index restarts at 0).
    used_ids: set[str] = {seed["claim_id"] for seed in seeds}
    for entry in debate_statements or []:
        if not isinstance(entry, dict):
            continue
        side = str(entry.get("side") or entry.get("agent_type") or "debate")
        stage = str(entry.get("stage") or "debate")
        position = str(entry.get("position") or "neutral")
        statements = entry.get("statements") or []
        for index, item in enumerate(_iterate_items(statements)):
            base_id = f"c_{side}_{stage}_{index:03d}"
            claim_id = base_id
            suffix = 1
            while claim_id in used_ids:
                suffix += 1
                claim_id = f"{base_id}_d{suffix}"
            used_ids.add(claim_id)
            seed = _claim_seed(
                claim_id=claim_id,
                statement=item,
                position=position,
                source=f"{side}_{stage}",
            )
            if seed:
                seeds.append(seed)

    # Remove exact duplicates while preserving order.  Duplicate IDs are
    # handled separately (first write wins).
    seen_statements: set[str] = set()
    unique: List[Dict[str, Any]] = []
    for seed in seeds:
        key = seed["statement"].lower()
        if key in seen_statements:
            continue
        seen_statements.add(key)
        unique.append(seed)
    return unique


async def extract_claims_from_analyst_outputs(
    db: AsyncSession,
    *,
    analysis_id: uuid.UUID,
    bull_output: Dict[str, Any],
    bear_output: Dict[str, Any],
    model_version: str,
    prompt_version: str,
    debate_statements: Optional[List[Dict[str, Any]]] = None,
) -> List[Claim]:
    """Extract and persist the Claim Ledger for *analysis_id*.

    The caller owns the transaction; this function flushes but does not commit.
    Re-running the extractor for the same analysis is idempotent because each
    claim has a stable ``claim_id`` and existing rows are skipped (append-only).
    """
    seeds = _collect_claim_seeds(bull_output, bear_output, debate_statements)
    if not seeds:
        logger.warning("No material claims extracted for analysis %s", analysis_id)
        return []

    existing_result = await db.execute(
        select(Claim).where(Claim.analysis_id == analysis_id)
    )
    existing_by_claim_id = {
        claim.claim_id: claim for claim in existing_result.scalars().all()
    }
    already_present = sum(
        1 for seed in seeds if seed["claim_id"] in existing_by_claim_id
    )

    claims: List[Claim] = []
    for seed in seeds:
        existing = existing_by_claim_id.get(seed["claim_id"])
        if existing is not None:
            claims.append(existing)
            continue

        claim = Claim(
            id=uuid.uuid4(),
            analysis_id=analysis_id,
            claim_id=seed["claim_id"],
            category=seed["category"],
            statement=seed["statement"],
            position=seed["position"],
            support_evidence_json=seed["support_evidence_json"],
            verification_status=ClaimStatus.pending,
        )
        db.add(claim)
        existing_by_claim_id[claim.claim_id] = claim
        claims.append(claim)

    await db.flush()
    logger.info(
        "Claim Ledger for analysis %s: %d extracted (%d already present)",
        analysis_id,
        len(claims),
        already_present,
    )
    return claims


def collect_claim_seeds(
    bull_output: Dict[str, Any],
    bear_output: Dict[str, Any],
    debate_statements: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Return the deterministic claim seeds without touching the database.

    Celery workers persist claims through a synchronous session, so they cannot
    call :func:`extract_claims_from_analyst_outputs` directly.  This public
    wrapper exposes exactly the same extraction rules for that path.
    """
    return _collect_claim_seeds(bull_output, bear_output, debate_statements)


def claim_to_dict(claim: Claim) -> Dict[str, Any]:
    """Serialise a Claim ORM row for prompts and API responses."""
    return {
        "id": str(claim.id),
        "claim_id": claim.claim_id,
        "category": claim.category,
        "statement": claim.statement,
        "position": claim.position,
        "verification_status": claim.verification_status,
        "judge_score": claim.judge_score,
        "judge_disclaimer": claim.judge_disclaimer,
        "support_evidence": claim.support_evidence_json or {},
    }


__all__ = [
    "classify_claim",
    "collect_claim_seeds",
    "extract_claims_from_analyst_outputs",
    "claim_to_dict",
]
