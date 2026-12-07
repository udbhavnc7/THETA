"""Research API router (Phase 3).

Endpoints
---------
POST /api/v1/research                     create analysis, snapshot, enqueue debate
GET  /api/v1/research/{id}                status, agent runs, and final report
GET  /api/v1/research/{id}/claims         Claim Ledger with evidence
GET  /api/v1/research/{id}/verification   Auditor results
GET  /api/v1/research/{id}/judge          Judge report
GET  /api/v1/research/{id}/stream         SSE progress stream
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from agents.claude_client import default_model_for_provider, resolve_provider
from agents.schemas import ClaimStatus, ResearchAnalysisCreate
from celery_app import celery_worker_count
from companies.models import Company
from database import AsyncSessionLocal, get_db
from research.models import (
    AgentRun,
    Claim,
    DebateMessage,
    JudgeReport,
    ResearchAnalysis,
    ResearchSnapshot,
)
from research.snapshot_builder import build_research_snapshot
from theses.models import Thesis, ThesisVersion

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/research", tags=["research"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse_uuid(value: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid {field} format") from exc


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


async def _get_analysis(db: AsyncSession, analysis_id: str) -> ResearchAnalysis:
    analysis_uuid = _parse_uuid(analysis_id, "analysis_id")
    analysis = await db.get(ResearchAnalysis, analysis_uuid)
    if analysis is None:
        raise HTTPException(
            status_code=404, detail=f"Research analysis {analysis_id} not found"
        )
    return analysis


def _run_payload(run: AgentRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "agent_type": run.agent_type,
        "agent_name": run.agent_name,
        "status": run.status,
        "model_version": run.model_version,
        "prompt_version": run.prompt_version,
        "started_at": _iso(run.started_at),
        "completed_at": _iso(run.completed_at),
        "error_message": run.error_message,
    }


def _report_payload(report: JudgeReport) -> dict[str, Any]:
    return {
        "overall_score": report.overall_score,
        "score_breakdown": {
            "accuracy": report.accuracy_score,
            "evidence": report.evidence_score,
            "reasoning": report.reasoning_score,
            "counterargument": report.counterargument_score,
            "uncertainty": report.uncertainty_score,
        },
        "verdict": report.verdict,
        "disclaimer_text": report.disclaimer_text,
        "key_findings": report.key_findings or [],
        "written_at": _iso(report.written_at),
    }


# ---------------------------------------------------------------------------
# POST /api/v1/research
# ---------------------------------------------------------------------------


@router.post(
    "/",
    status_code=202,
    summary="Create and enqueue a research analysis",
    description=(
        "Validates the company (and optional thesis version), captures an "
        "immutable research snapshot, creates the analysis row, and enqueues "
        "the Celery debate pipeline.  If the broker is unavailable and "
        "RUN_DEBATE_INLINE_FALLBACK is enabled, the pipeline runs as a FastAPI "
        "background task instead."
    ),
)
async def create_research_analysis(
    payload: ResearchAnalysisCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    company = await db.get(Company, payload.company_id)
    if company is None:
        raise HTTPException(
            status_code=404, detail=f"Company {payload.company_id} not found"
        )

    if payload.thesis_version_id is not None:
        version = await db.get(ThesisVersion, payload.thesis_version_id)
        if version is None:
            raise HTTPException(
                status_code=404,
                detail=f"Thesis version {payload.thesis_version_id} not found",
            )
        thesis = await db.get(Thesis, version.thesis_id)
        if thesis is None or thesis.company_id != payload.company_id:
            raise HTTPException(
                status_code=400,
                detail="Thesis version does not belong to the supplied company",
            )

    model_version = (
        payload.model_version
        or default_model_for_provider(resolve_provider())
    ).strip()
    prompt_version = (payload.prompt_version or "v1.0").strip()

    try:
        snapshot = await build_research_snapshot(
            db=db,
            company_id=payload.company_id,
            model_version=model_version,
            prompt_version=prompt_version,
            as_of=payload.as_of,
        )
    except Exception as exc:  # noqa: BLE001 - surface a useful 422/500 to the caller
        logger.exception("Failed to build research snapshot")
        raise HTTPException(
            status_code=500, detail=f"Could not build research snapshot: {exc}"
        ) from exc

    analysis = ResearchAnalysis(
        id=uuid.uuid4(),
        company_id=payload.company_id,
        thesis_version_id=payload.thesis_version_id,
        status="queued",
        model_version=model_version,
        prompt_version=prompt_version,
        data_version=snapshot.data_version,
        snapshot_id=snapshot.snapshot_id,
        debate_config={
            "rounds": 3,
            "agents": ["bull", "bear", "auditor", "judge"],
            "as_of": payload.as_of.isoformat() if payload.as_of else None,
        },
    )
    db.add(analysis)

    # Commit before enqueueing so a worker can never race the insert.
    await db.commit()

    from config import settings

    enqueue_error: Exception | None = None
    enqueue_mode = "celery"

    # A reachable broker does not imply an active worker: tasks would sit in
    # the queue indefinitely.  Probe for a worker first and fall back to an
    # in-process background run when none answers.
    workers = await asyncio.to_thread(celery_worker_count, 1.0)
    if workers > 0:
        try:
            from debate.tasks import run_debate

            run_debate.delay(str(analysis.id))
        except Exception as exc:  # noqa: BLE001 - broker/network failure
            enqueue_error = exc
    else:
        enqueue_error = RuntimeError("No Celery worker is connected")

    if enqueue_error is not None:
        logger.warning("Could not enqueue run_debate: %s", enqueue_error)

        if not settings.RUN_DEBATE_INLINE_FALLBACK:
            analysis.status = "failed"
            analysis.error_message = (
                f"Could not enqueue debate task: {enqueue_error}"
            )
            await db.commit()
            raise HTTPException(
                status_code=503,
                detail="Debate queue is unavailable; please retry shortly.",
            ) from enqueue_error

        from debate.orchestrator import run_debate_pipeline

        background_tasks.add_task(run_debate_pipeline, str(analysis.id))
        enqueue_mode = "inline"

    return {
        "analysis_id": str(analysis.id),
        "company_id": str(analysis.company_id),
        "snapshot_id": str(analysis.snapshot_id),
        "status": analysis.status,
        "model_version": analysis.model_version,
        "prompt_version": analysis.prompt_version,
        "as_of": payload.as_of.isoformat() if payload.as_of else None,
        "enqueue_mode": enqueue_mode,
        "status_url": f"/api/v1/research/{analysis.id}",
        "stream_url": f"/api/v1/research/{analysis.id}/stream",
    }


# ---------------------------------------------------------------------------
# POST /api/v1/research/{analysis_id}/run
# ---------------------------------------------------------------------------


@router.post(
    "/{analysis_id}/run",
    status_code=202,
    summary="Run or retry an analysis",
    description=(
        "Queues the debate on the Celery worker when one is connected and "
        "falls back to running in-process otherwise. Useful when the Celery "
        "queue is unavailable or a previous attempt failed. Completed "
        "analyses are left untouched unless ``force=true``."
    ),
)
async def run_research_analysis(
    analysis_id: str,
    background_tasks: BackgroundTasks,
    force: bool = Query(False, description="Re-run even if already completed"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    analysis = await _get_analysis(db, analysis_id)

    if analysis.status == "running" and not force:
        return {
            "analysis_id": str(analysis.id),
            "status": "running",
            "mode": "inline",
            "message": "Analysis is already running.",
        }
    if analysis.status == "completed" and not force:
        return {
            "analysis_id": str(analysis.id),
            "status": "completed",
            "mode": "inline",
            "message": "Analysis already completed; pass force=true to re-run.",
        }

    analysis.status = "queued"
    analysis.error_message = None
    analysis.started_at = None
    analysis.completed_at = None
    await db.commit()

    from debate.orchestrator import run_debate_pipeline

    # Prefer the supervised Celery worker when it is alive so a long debate
    # does not occupy the web process (and survive a web restart).  Fall back
    # to the in-process runner when the queue is unavailable.
    mode = "inline"
    workers = await asyncio.to_thread(celery_worker_count, 1.0)
    if workers > 0:
        try:
            from debate.tasks import run_debate

            run_debate.delay(str(analysis.id))
            mode = "celery"
        except Exception as exc:  # noqa: BLE001 - broker/network failure
            logger.warning(
                "Could not queue manual debate run for %s: %s", analysis.id, exc
            )

    if mode == "inline":
        background_tasks.add_task(run_debate_pipeline, str(analysis.id))
        logger.info("Manual inline debate run requested for %s", analysis.id)

    return {
        "analysis_id": str(analysis.id),
        "status": "queued",
        "mode": mode,
        "status_url": f"/api/v1/research/{analysis.id}",
    }


# ---------------------------------------------------------------------------
# GET /api/v1/research  (list)
# ---------------------------------------------------------------------------


@router.get("/", summary="List research analyses")
async def list_research_analyses(
    company_id: Optional[uuid.UUID] = None,
    status: Optional[str] = None,
    limit: int = 25,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return analyses newest-first with their latest judge verdict."""
    stmt = select(ResearchAnalysis).order_by(ResearchAnalysis.created_at.desc())
    if company_id:
        stmt = stmt.where(ResearchAnalysis.company_id == company_id)
    if status:
        stmt = stmt.where(ResearchAnalysis.status == status)

    analyses = (
        await db.execute(stmt.offset(max(0, offset)).limit(min(100, max(1, limit))))
    ).scalars().all()

    items: list[dict[str, Any]] = []
    for analysis in analyses:
        report = (
            await db.execute(
                select(JudgeReport)
                .where(JudgeReport.analysis_id == analysis.id)
                .order_by(JudgeReport.written_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        assessment = analysis.assessment or {}
        company = analysis.company
        items.append(
            {
                "analysis_id": str(analysis.id),
                "company_id": str(analysis.company_id),
                "company_name": company.name if company else None,
                "cik": company.cik if company else None,
                "status": analysis.status,
                "model_version": analysis.model_version,
                "verdict": report.verdict if report else assessment.get("verdict"),
                "overall_score": (
                    report.overall_score if report else assessment.get("overall_score")
                ),
                "error_message": analysis.error_message,
                "created_at": _iso(analysis.created_at),
                "completed_at": _iso(analysis.completed_at),
            }
        )

    return {"analyses": items, "total": len(items)}


# ---------------------------------------------------------------------------
# GET /api/v1/research/{id}
# ---------------------------------------------------------------------------


@router.get("/{analysis_id}", summary="Get research analysis status and report")
async def get_research_analysis(
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    analysis = await _get_analysis(db, analysis_id)

    runs = (
        await db.execute(
            select(AgentRun)
            .where(AgentRun.analysis_id == analysis.id)
            .order_by(AgentRun.started_at.asc())
        )
    ).scalars().all()

    report = (
        await db.execute(
            select(JudgeReport)
            .where(JudgeReport.analysis_id == analysis.id)
            .order_by(JudgeReport.written_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    claim_count = (
        await db.execute(
            select(func.count(Claim.id)).where(Claim.analysis_id == analysis.id)
        )
    ).scalar_one()
    message_count = (
        await db.execute(
            select(func.count(DebateMessage.id)).where(
                DebateMessage.analysis_id == analysis.id
            )
        )
    ).scalar_one()

    assessment = analysis.assessment or {}
    return {
        "analysis_id": str(analysis.id),
        "company_id": str(analysis.company_id),
        "thesis_version_id": (
            str(analysis.thesis_version_id) if analysis.thesis_version_id else None
        ),
        "snapshot_id": str(analysis.snapshot_id) if analysis.snapshot_id else None,
        "status": analysis.status,
        "model_version": analysis.model_version,
        "prompt_version": analysis.prompt_version,
        "data_version": analysis.data_version,
        "as_of": (analysis.debate_config or {}).get("as_of"),
        "error_message": analysis.error_message,
        "created_at": _iso(analysis.created_at),
        "started_at": _iso(analysis.started_at),
        "completed_at": _iso(analysis.completed_at),
        "claim_count": claim_count,
        "debate_message_count": message_count,
        "agent_runs": [_run_payload(run) for run in runs],
        "assessment": assessment,
        "judge_report": _report_payload(report) if report else None,
        "verdict": report.verdict if report else assessment.get("verdict"),
        "overall_score": (
            report.overall_score
            if report
            else assessment.get("overall_score")
        ),
        "key_findings": (
            report.key_findings if report else assessment.get("key_findings", [])
        ),
        "disclaimer_text": (
            report.disclaimer_text
            if report
            else assessment.get("disclaimer_text")
        ),
    }


# ---------------------------------------------------------------------------
# GET /api/v1/research/{id}/messages
# ---------------------------------------------------------------------------


@router.get(
    "/{analysis_id}/messages",
    summary="Get the full debate transcript",
    description=(
        "Returns every Bull/Bear opening, rebuttal and closing exactly as it "
        "was persisted by the debate pipeline.  The structured JSON lets the "
        "UI render the complete argument, not just the judge's summary."
    ),
)
async def get_debate_messages(
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    analysis = await _get_analysis(db, analysis_id)

    rows = (
        await db.execute(
            select(DebateMessage)
            .where(DebateMessage.analysis_id == analysis.id)
            .order_by(
                DebateMessage.round_index.asc(),
                DebateMessage.created_at.asc(),
                DebateMessage.agent_type.asc(),
            )
        )
    ).scalars().all()

    stage_counts: dict[str, int] = {}
    messages: list[dict[str, Any]] = []
    for message in rows:
        stage_counts[message.stage] = stage_counts.get(message.stage, 0) + 1
        messages.append(
            {
                "id": str(message.id),
                "stage": message.stage,
                "round_index": message.round_index,
                "agent_type": message.agent_type,
                "agent_name": message.agent_name,
                "role": message.role,
                "content": message.content_json or {},
                "created_at": _iso(message.created_at),
            }
        )

    return {
        "analysis_id": str(analysis.id),
        "messages": messages,
        "total": len(messages),
        "stage_counts": stage_counts,
    }


# ---------------------------------------------------------------------------
# GET /api/v1/research/{id}/claims
# ---------------------------------------------------------------------------


@router.get("/{analysis_id}/claims", summary="Get the Claim Ledger")
async def get_research_claims(
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    analysis = await _get_analysis(db, analysis_id)

    claims = (
        await db.execute(
            select(Claim)
            .where(Claim.analysis_id == analysis.id)
            .options(
                selectinload(Claim.evidence),
                selectinload(Claim.verification_results),
            )
            .order_by(Claim.created_at.asc(), Claim.claim_id.asc())
        )
    ).scalars().all()

    counts = {status: 0 for status in ClaimStatus.ALL}
    payload: list[dict[str, Any]] = []
    for claim in claims:
        counts[claim.verification_status] = (
            counts.get(claim.verification_status, 0) + 1
        )
        latest = max(
            claim.verification_results,
            key=lambda result: result.checked_at or datetime.min,
            default=None,
        )
        payload.append(
            {
                "id": str(claim.id),
                "claim_id": claim.claim_id,
                "category": claim.category,
                "statement": claim.statement,
                "position": claim.position,
                "verification_status": claim.verification_status,
                "auditor_run_id": (
                    str(claim.auditor_run_id) if claim.auditor_run_id else None
                ),
                "judge_score": claim.judge_score,
                "judge_disclaimer": claim.judge_disclaimer,
                "created_at": _iso(claim.created_at),
                "evidence": [
                    {
                        "accession_number": evidence.accession_number,
                        "filing_id": (
                            str(evidence.filing_id) if evidence.filing_id else None
                        ),
                        "section_name": evidence.section_name,
                        "item_number": evidence.item_number,
                        "source_url": evidence.source_url,
                        "excerpt": evidence.excerpt,
                        "evidence_type": evidence.evidence_type,
                        "extracted_value": (
                            float(evidence.extracted_value)
                            if evidence.extracted_value is not None
                            else None
                        ),
                    }
                    for evidence in claim.evidence
                ],
                "verification": (
                    {
                        "result": latest.result,
                        "justification": latest.justification,
                        "period_check": latest.period_check,
                        "context_check": latest.context_check,
                        "checked_at": _iso(latest.checked_at),
                    }
                    if latest
                    else None
                ),
            }
        )

    return {
        "analysis_id": str(analysis.id),
        "claims": payload,
        "total": len(payload),
        "status_counts": counts,
    }


# ---------------------------------------------------------------------------
# GET /api/v1/research/{id}/verification
# ---------------------------------------------------------------------------


@router.get(
    "/{analysis_id}/verification",
    summary="Get Auditor verification results",
)
async def get_verification_results(
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    analysis = await _get_analysis(db, analysis_id)

    claims = (
        await db.execute(
            select(Claim)
            .where(Claim.analysis_id == analysis.id)
            .options(selectinload(Claim.verification_results))
            .order_by(Claim.claim_id.asc())
        )
    ).scalars().all()

    results: dict[str, dict[str, Any]] = {}
    counts = {status: 0 for status in ClaimStatus.ALL}
    for claim in claims:
        latest = max(
            claim.verification_results,
            key=lambda result: result.checked_at or datetime.min,
            default=None,
        )
        status = latest.result if latest else claim.verification_status
        counts[status] = counts.get(status, 0) + 1
        results[claim.claim_id] = {
            "status": status,
            "justification": latest.justification if latest else None,
            "period_check": latest.period_check if latest else None,
            "context_check": latest.context_check if latest else None,
            "contradictions": latest.contradictions if latest else None,
            "checked_at": _iso(latest.checked_at) if latest else None,
        }

    return {
        "analysis_id": str(analysis.id),
        "status": analysis.status,
        "verification_results": results,
        "verification_summary": counts,
        "total_claims": len(results),
    }


# ---------------------------------------------------------------------------
# GET /api/v1/research/{id}/judge
# ---------------------------------------------------------------------------


@router.get("/{analysis_id}/judge", summary="Get the Judge report")
async def get_judge_report(
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    analysis = await _get_analysis(db, analysis_id)

    report = (
        await db.execute(
            select(JudgeReport)
            .where(JudgeReport.analysis_id == analysis.id)
            .order_by(JudgeReport.written_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if report is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Judge report is not available yet "
                f"(analysis status: {analysis.status})"
            ),
        )

    payload = _report_payload(report)
    assessment = analysis.assessment or {}
    detail = assessment.get("judge_detail")
    if isinstance(detail, dict):
        # Extended judge output persisted by the orchestrator (strongest
        # arguments, unsupported/contradicted claims, unresolved questions,
        # financial risks, limitations).  Core report fields win.
        for key, value in detail.items():
            payload.setdefault(key, value)
    payload.update(
        {
            "analysis_id": str(analysis.id),
            "company_id": str(analysis.company_id),
            "model_version": analysis.model_version,
            "prompt_version": analysis.prompt_version,
            "analysis_completed_at": _iso(analysis.completed_at),
            "verification_summary": assessment.get("verification_summary"),
            "claim_count": assessment.get("claim_count"),
            "judge_fallback": assessment.get("judge_fallback", False),
        }
    )
    return payload


# ---------------------------------------------------------------------------
# GET /api/v1/research/{id}/stream
# ---------------------------------------------------------------------------


@router.get("/{analysis_id}/stream", summary="SSE live analysis progress")
async def research_analysis_stream(
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    analysis = await _get_analysis(db, analysis_id)

    async def event_generator():
        last_payload: Optional[str] = None
        idle_ticks = 0

        while True:
            try:
                async with AsyncSessionLocal() as session:
                    current = await session.get(ResearchAnalysis, analysis.id)
                    if current is None:
                        yield (
                            "data: "
                            + json.dumps(
                                {
                                    "type": "error",
                                    "analysis_id": analysis_id,
                                    "message": "Analysis no longer exists.",
                                }
                            )
                            + "\n\n"
                        )
                        return

                    claim_count = (
                        await session.execute(
                            select(func.count(Claim.id)).where(
                                Claim.analysis_id == analysis.id
                            )
                        )
                    ).scalar_one()
                    latest_report = (
                        await session.execute(
                            select(JudgeReport)
                            .where(JudgeReport.analysis_id == analysis.id)
                            .order_by(JudgeReport.written_at.desc())
                            .limit(1)
                        )
                    ).scalar_one_or_none()

                    terminal = current.status in ("completed", "failed")
                    payload = {
                        "type": "complete" if terminal else "status",
                        "analysis_id": str(current.id),
                        "status": current.status,
                        "claim_count": claim_count,
                        "verdict": latest_report.verdict if latest_report else None,
                        "overall_score": (
                            latest_report.overall_score if latest_report else None
                        ),
                        "error_message": current.error_message,
                        "updated_at": _iso(current.completed_at or current.started_at),
                    }

                encoded = json.dumps(jsonable_encoder(payload))
                if encoded != last_payload:
                    yield f"data: {encoded}\n\n"
                    last_payload = encoded
                    idle_ticks = 0
                else:
                    idle_ticks += 1
                    if idle_ticks >= 8:
                        yield ": keepalive\n\n"
                        idle_ticks = 0

                if terminal:
                    return
                await asyncio.sleep(2.0)
            except asyncio.CancelledError:
                return

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
