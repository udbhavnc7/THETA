"""Thesis API router (Phase 4).

Endpoints
---------
POST  /api/v1/theses                  create a thesis and its first version
GET   /api/v1/theses                  list theses (status/company/user filters)
GET   /api/v1/theses/{thesis_id}      thesis detail with current version history
PATCH /api/v1/theses/{thesis_id}      append a new immutable version
GET   /api/v1/theses/{thesis_id}/history  chronological version history

The version history is append-only: an edit never mutates an existing
``thesis_versions`` row (Requirement 12.3).  Status changes are checked against
the state machine in :mod:`theses.status` (Requirement 12.2).
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from companies.models import Company
from database import get_db
from research.models import JudgeReport, ResearchAnalysis
from theses.models import Thesis, ThesisVersion
from theses.status import is_valid_transition

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/theses", tags=["theses"])


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class ThesisCreate(BaseModel):
    """Payload for creating a thesis and its initial version."""

    company_id: uuid.UUID
    user_id: Optional[uuid.UUID] = None
    title: str = Field(..., min_length=1)
    investment_horizon: Optional[str] = None
    catalysts: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    change_reason: Optional[str] = None


class ThesisVersionCreate(BaseModel):
    """Payload for appending a new thesis version."""

    content: Optional[str] = None
    title: Optional[str] = None
    investment_horizon: Optional[str] = None
    assumptions: Optional[list[str]] = None
    catalysts: Optional[list[str]] = None
    change_reason: Optional[str] = None
    invalidation_reason: Optional[str] = None
    status: Optional[str] = None


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _version_payload(version: ThesisVersion) -> dict[str, Any]:
    return {
        "id": str(version.id),
        "version_number": version.version_number,
        "content": version.content,
        "assumptions": version.assumptions or [],
        "catalysts": version.catalysts or [],
        "invalidated_at": _iso(version.invalidated_at),
        "invalidation_reason": version.invalidation_reason,
        "created_at": _iso(version.created_at),
    }


def _thesis_payload(
    thesis: Thesis,
    *,
    versions: Optional[list[ThesisVersion]] = None,
    version_count: Optional[int] = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": str(thesis.id),
        "thesis_id": str(thesis.id),
        "company_id": str(thesis.company_id),
        "user_id": str(thesis.user_id) if thesis.user_id else None,
        "title": thesis.title,
        "status": thesis.status,
        "investment_horizon": thesis.investment_horizon,
        "catalysts": thesis.catalysts or [],
        "assumptions_json": thesis.assumptions_json or [],
        "change_reason": thesis.change_reason,
        "created_at": _iso(thesis.created_at),
        "updated_at": _iso(thesis.updated_at),
        "version_count": (
            version_count
            if version_count is not None
            else (len(versions) if versions is not None else 0)
        ),
    }
    if versions is not None:
        payload["versions"] = [_version_payload(version) for version in versions]
    return payload


async def _get_thesis_or_404(
    db: AsyncSession,
    thesis_id: str,
    *,
    with_versions: bool = False,
) -> Thesis:
    try:
        thesis_uuid = uuid.UUID(str(thesis_id))
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail="Invalid thesis_id format"
        ) from exc

    stmt = select(Thesis).where(Thesis.id == thesis_uuid)
    if with_versions:
        stmt = stmt.options(selectinload(Thesis.versions))
    thesis = (await db.execute(stmt)).scalar_one_or_none()
    if thesis is None:
        raise HTTPException(status_code=404, detail=f"Thesis {thesis_id} not found")
    return thesis


async def _next_version_number(db: AsyncSession, thesis_id: uuid.UUID) -> int:
    current = (
        await db.execute(
            select(func.max(ThesisVersion.version_number)).where(
                ThesisVersion.thesis_id == thesis_id
            )
        )
    ).scalar_one_or_none()
    return int(current or 0) + 1


# ---------------------------------------------------------------------------
# POST /api/v1/theses
# ---------------------------------------------------------------------------


@router.post(
    "/",
    status_code=201,
    summary="Create a new thesis and its first version",
)
async def create_thesis(
    payload: ThesisCreate,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    company = await db.get(Company, payload.company_id)
    if company is None:
        raise HTTPException(
            status_code=404, detail=f"Company {payload.company_id} not found"
        )

    thesis = Thesis(
        id=uuid.uuid4(),
        company_id=payload.company_id,
        user_id=payload.user_id,
        title=payload.title.strip(),
        investment_horizon=payload.investment_horizon,
        status="Draft",
        catalysts=payload.catalysts,
        assumptions_json=payload.assumptions,
        change_reason=payload.change_reason,
    )
    db.add(thesis)
    await db.flush()

    version = ThesisVersion(
        id=uuid.uuid4(),
        thesis_id=thesis.id,
        version_number=1,
        content=payload.title.strip(),
        assumptions=payload.assumptions,
        catalysts=payload.catalysts,
        invalidation_reason=None,
    )
    db.add(version)
    await db.commit()

    logger.info("Created thesis %s for company %s", thesis.id, payload.company_id)
    return {
        "thesis_id": str(thesis.id),
        "id": str(thesis.id),
        "status": thesis.status,
        "version": 1,
        "message": "Thesis created successfully. First version recorded.",
    }


# ---------------------------------------------------------------------------
# GET /api/v1/theses
# ---------------------------------------------------------------------------


@router.get(
    "/",
    summary="List theses",
)
async def list_theses(
    status: Optional[str] = Query(None, description="Filter by thesis status"),
    company_id: Optional[uuid.UUID] = Query(None),
    user_id: Optional[uuid.UUID] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    counts = (
        select(
            ThesisVersion.thesis_id.label("thesis_id"),
            func.count(ThesisVersion.id).label("version_count"),
        )
        .group_by(ThesisVersion.thesis_id)
        .subquery()
    )

    stmt = (
        select(Thesis, func.coalesce(counts.c.version_count, 0))
        .outerjoin(counts, counts.c.thesis_id == Thesis.id)
        .order_by(Thesis.created_at.desc())
    )
    if status:
        stmt = stmt.where(Thesis.status == status)
    if company_id:
        stmt = stmt.where(Thesis.company_id == company_id)
    if user_id:
        stmt = stmt.where(Thesis.user_id == user_id)

    rows = (await db.execute(stmt.offset(offset).limit(limit))).all()
    theses = [
        _thesis_payload(thesis, version_count=int(count or 0))
        for thesis, count in rows
    ]

    return {
        "theses": theses,
        "total": len(theses),
        "status_filter": status or "all",
    }


# ---------------------------------------------------------------------------
# GET /api/v1/theses/{thesis_id}
# ---------------------------------------------------------------------------


@router.get(
    "/{thesis_id}",
    summary="Get a thesis with its version history",
)
async def get_thesis(
    thesis_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    thesis = await _get_thesis_or_404(db, thesis_id, with_versions=True)
    versions = sorted(thesis.versions, key=lambda version: version.version_number)
    payload = _thesis_payload(thesis, versions=versions)
    payload["current_version"] = (
        _version_payload(versions[-1]) if versions else None
    )
    return payload


# ---------------------------------------------------------------------------
# GET /api/v1/theses/{thesis_id}/analyses
# ---------------------------------------------------------------------------


@router.get(
    "/{thesis_id}/analyses",
    summary="List research analyses linked to this thesis",
    description=(
        "Analyses are linked to a specific immutable thesis version. This "
        "endpoint returns every linked debate with its judge verdict, score "
        "and replay cutoff."
    ),
)
async def get_thesis_analyses(
    thesis_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    thesis = await _get_thesis_or_404(db, thesis_id, with_versions=True)
    versions = {version.id: version for version in thesis.versions}

    if versions:
        rows = (
            await db.execute(
                select(ResearchAnalysis)
                .where(ResearchAnalysis.thesis_version_id.in_(list(versions)))
                .order_by(ResearchAnalysis.created_at.desc())
            )
        ).scalars().all()
    else:
        rows = []

    analyses: list[dict[str, Any]] = []
    for analysis in rows:
        report = (
            await db.execute(
                select(JudgeReport)
                .where(JudgeReport.analysis_id == analysis.id)
                .order_by(JudgeReport.written_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        assessment = analysis.assessment or {}
        version = versions.get(analysis.thesis_version_id)
        analyses.append(
            {
                "analysis_id": str(analysis.id),
                "company_id": str(analysis.company_id),
                "thesis_version_id": (
                    str(analysis.thesis_version_id)
                    if analysis.thesis_version_id
                    else None
                ),
                "thesis_version_number": version.version_number if version else None,
                "status": analysis.status,
                "verdict": report.verdict if report else assessment.get("verdict"),
                "overall_score": (
                    report.overall_score
                    if report
                    else assessment.get("overall_score")
                ),
                "as_of": (analysis.debate_config or {}).get("as_of"),
                "model_version": analysis.model_version,
                "created_at": _iso(analysis.created_at),
                "completed_at": _iso(analysis.completed_at),
            }
        )

    return {
        "thesis_id": str(thesis.id),
        "analyses": analyses,
        "total": len(analyses),
    }


# ---------------------------------------------------------------------------
# PATCH /api/v1/theses/{thesis_id}
# ---------------------------------------------------------------------------


@router.patch(
    "/{thesis_id}",
    summary="Append a new immutable thesis version",
)
async def create_thesis_version(
    thesis_id: str,
    payload: ThesisVersionCreate,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    thesis = await _get_thesis_or_404(db, thesis_id, with_versions=True)
    versions = sorted(thesis.versions, key=lambda version: version.version_number)
    latest = versions[-1] if versions else None

    if payload.status and payload.status != thesis.status:
        try:
            allowed = is_valid_transition(thesis.status, payload.status)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not allowed:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Invalid thesis status transition "
                    f"{thesis.status!r} -> {payload.status!r}"
                ),
            )

    if payload.title is not None:
        thesis.title = payload.title
    if payload.investment_horizon is not None:
        thesis.investment_horizon = payload.investment_horizon
    if payload.catalysts is not None:
        thesis.catalysts = payload.catalysts
    if payload.assumptions is not None:
        thesis.assumptions_json = payload.assumptions
    if payload.status is not None:
        thesis.status = payload.status
    thesis.change_reason = (
        payload.change_reason
        or payload.invalidation_reason
        or "Thesis version update"
    )
    if payload.invalidation_reason:
        thesis.status = "Invalidated"

    content = (
        payload.content
        or (latest.content if latest is not None else None)
        or thesis.title
    )
    new_version = ThesisVersion(
        id=uuid.uuid4(),
        thesis_id=thesis.id,
        version_number=await _next_version_number(db, thesis.id),
        content=content,
        assumptions=(
            payload.assumptions
            if payload.assumptions is not None
            else (latest.assumptions if latest is not None else [])
        ),
        catalysts=(
            payload.catalysts
            if payload.catalysts is not None
            else (latest.catalysts if latest is not None else [])
        ),
        invalidation_reason=payload.invalidation_reason,
    )
    db.add(new_version)
    await db.commit()

    return {
        "thesis_id": str(thesis.id),
        "new_version": new_version.version_number,
        "status": thesis.status,
        "message": (
            f"Thesis version {new_version.version_number} created successfully "
            "(append-only)."
        ),
    }


# ---------------------------------------------------------------------------
# GET /api/v1/theses/{thesis_id}/history
# ---------------------------------------------------------------------------


@router.get(
    "/{thesis_id}/history",
    summary="Get thesis version history",
)
async def get_thesis_history(
    thesis_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    thesis = await _get_thesis_or_404(db, thesis_id)
    versions = (
        await db.execute(
            select(ThesisVersion)
            .where(ThesisVersion.thesis_id == thesis.id)
            .order_by(ThesisVersion.version_number.asc())
        )
    ).scalars().all()

    return {
        "thesis_id": str(thesis.id),
        "title": thesis.title,
        "current_status": thesis.status,
        "versions": [_version_payload(version) for version in versions],
        "total_versions": len(versions),
    }
