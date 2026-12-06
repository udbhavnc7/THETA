"""Claim extraction and Claim Ledger writer (Phase 3, Task 3.8).

Responsibility
--------------
Parse the Bull and Bear analyst outputs, classify each claim into one of the
eight categories, persist to the `claims` table with status `pending`, and
enforce append-only (no updates to existing rows).

Requirement references
--------------------
- 9.1  Claim extraction from analyst outputs
- 9.2  Eight claim categories with structured metadata
- 9.3  Append-only writes to the claims table (never UPDATE existing rows)
- 9.4  Verification status enforcement (pending → verified/refuted/etc via Auditor)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, insert

from agents.schemas import (
    ClaimCategory,
    ClaimStatus,
    ClaimBase,
    ClaimCreate,
    ClaimRead,
    EvidenceRef,
    SourceDocument,
)
from agents.schemas import ClaimRead as ClaimReadSchema


# ──────────────────────────────────────────────────────────────────────
# Category inference from analyst output
# ──────────────────────────────────────────────────────────────────────


def _classify_category(
    statement: str,
    strengths: Optional[List[Dict]] = None,
    weaknesses: Optional[List[Dict]] = None,
    risk_factors: Optional[List[str]] = None,
    category_hints: Optional[List[ClaimCategory]] = None,
) -> ClaimCategory:
    """Heuristically classify a claim into one of the eight ClaimCategory values.

    This is a best-effort helper; the Auditor will later verify each claim
    independently.  The actual classification in the DB uses the explicit
    category field from the analyst output.
    """
    text = statement.lower()

    # Map keywords to categories
    if any(kw in text for kw in ["growth", "revenue increase", "earnings growth", "expansion"]):
        return ClaimCategory.growth
    if any(kw in text for kw in ["competitive advantage", "moat", "market position", "competitive landscape"]):
        return ClaimCategory.competitive
    if any(kw in text for kw in ["catalyst", "earnings date", "product launch", "regulatory approval"]):
        return ClaimCategory.catalyst
    if any(kw in text for kw in ["risk", "risk factor", "downside", "threat"]):
        return ClaimCategory.risk
    if any(kw in text for kw in ["declining", "decrease", "decline", "decrease", "fall"]):
        return ClaimCategory.declining
    if any(kw in text for kw in ["threat", "competitor", "competitive threat"]):
        return ClaimCategory.threat
    if any(kw in text for kw in ["governance", "board", "compliance", "ethics", "audit"]):
        return ClaimCategory.governance
    return ClaimCategory.other


# ──────────────────────────────────────────────────────────────────────
# Claim extraction from analyst outputs
# ──────────────────────────────────────────────────────────────────────


async def extract_claims_from_analyst_outputs(
    db: AsyncSession,
    *,
    analysis_id: uuid.UUID,
    bull_output: Dict[str, Any],
    bear_output: Dict[str, Any],
    model_version: str,
    prompt_version: str,
) -> List[ClaimReadSchema]:
    """Extract claims from Bull and Bear analyst outputs and persist them.

    Steps
    -----
    1. Parse strengths from bull_output -> claim objects with category "growth"
       or "competitive" depending on content.
    2. Parse weaknesses from bear_output -> claim objects with category "risk"
       or "declining" or "threat".
    3. For each claim, assign a unique claim_id, statement, position, category.
    4. Insert all claims into the `claims` table with status "pending".
    5. Return the list of ClaimReadSchema objects.

    The writes are append-only: we INSERT new rows; we never UPDATE existing
    claim rows (Requirement 9.3).
    """

    from uuid import uuid4

    claims: List[Dict[str, Any]] = []

    # ---- Extract from Bull (positive) analyst output ----
    bull_strengths = bull_output.get("strengths", [])
    for i, strength in enumerate(bull_strengths):
        description = strength.get("description", "")
        metric = strength.get("metric")
        value = strength.get("value")

        # Heuristic categorization
        category = _classify_category(description, strengths=bull_strengths)

        # Position is "positive" for bull strengths
        claim_id = f"c_{analysis_id}_bull_{i:03d}"

        claim_dict = {
            "id": uuid4(),
            "analysis_id": analysis_id,
            "claim_id": claim_id,
            "category": category,
            "statement": description,
            "position": "positive",
            "support_evidence_json": json.dumps(
                {"metric": metric, "value": value, "source": "bull_analyst"}
            ),
            "verification_status": ClaimStatus.pending,
            "auditor_run_id": None,
            "judge_score": None,
            "judge_disclaimer": None,
            "created_at": None,  # will be set by DB default
        }
        claims.append(claim_dict)

    # ---- Extract from Bear (critical) analyst output ----
    bear_weaknesses = bear_output.get("weaknesses", [])
    for i, weakness in enumerate(bear_weaknesses):
        description = weakness.get("description", "")
        metric = weakness.get("metric")
        value = weakness.get("value")

        # Heuristic categorization
        category = _classify_category(description, weaknesses=bear_weaknesses)

        # Position is "negative" for bear weaknesses
        claim_id = f"c_{analysis_id}_bear_{i:03d}"

        claim_dict = {
            "id": uuid4(),
            "analysis_id": analysis_id,
            "claim_id": claim_id,
            "category": category,
            "statement": description,
            "position": "negative",
            "support_evidence_json": json.dumps(
                {"metric": metric, "value": value, "source": "bear_analyst"}
            ),
            "verification_status": ClaimStatus.pending,
            "auditor_run_id": None,
            "judge_score": None,
            "judge_disclaimer": None,
            "created_at": None,
        }
        claims.append(claim_dict)

    # Also extract risk factors from bear output as separate claims
    bear_risk_factors = bear_output.get("risk_factors", [])
    for i, rf in enumerate(bear_risk_factors):
        description = rf
        category = _classify_category(description, risk_factors=bear_risk_factors)

        claim_id = f"c_{analysis_id}_bear_risk_{i:03d}"

        claim_dict = {
            "id": uuid4(),
            "analysis_id": analysis_id,
            "claim_id": claim_id,
            "category": category,
            "statement": description,
            "position": "negative",
            "support_evidence_json": json.dumps(
                {"source": "bear_analyst_risk_factor"}
            ),
            "verification_status": ClaimStatus.pending,
            "auditor_run_id": None,
            "judge_score": None,
            "judge_disclaimer": None,
            "created_at": None,
        }
        claims.append(claim_dict)

    # ---- Persist claims to DB (append-only INSERT) ----
    for claim in claims:
        # Check if a claim with same claim_id already exists for this analysis
        # (idempotency guard — if it does, skip to avoid duplicates)
        result = await db.execute(
            select(ClaimReadSchema).where(
                and_(
                    ClaimReadSchema.analysis_id == analysis_id,
                    ClaimReadSchema.claim_id == claim["claim_id"],
                )
            )
        )
        existing = result.scalar_one_or_none()
        if existing is None:
            # Insert new claim (append-only)
            await db.execute(
                insert("claims").values(
                    id=claim["id"],
                    analysis_id=analysis_id,
                    claim_id=claim["claim_id"],
                    category=claim["category"],
                    statement=claim["statement"],
                    position=claim["position"],
                    support_evidence_json=claim["support_evidence_json"],
                    verification_status=ClaimStatus.pending,
                    auditor_run_id=None,
                    judge_score=None,
                    judge_disclaimer=None,
                    created_at=None,  # DB will set now()
                )
            )

    # Refresh all claims from DB to return proper schema objects
    result_claims: List[ClaimReadSchema] = []
    for claim in claims:
        # Re-read from DB
        result = await db.execute(
            select(ClaimReadSchema).where(
                and_(
                    ClaimReadSchema.analysis_id == analysis_id,
                    ClaimReadSchema.claim_id == claim["claim_id"],
                )
            )
        )
        db_claim = result.scalar_one()
        result_claims.append(db_claim)

    await db.commit()

    return result_claims
