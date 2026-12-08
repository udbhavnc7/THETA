"""End-to-end Bull/Bear → Auditor → Judge debate pipeline.

The pipeline is intentionally synchronous because it runs inside a Celery
worker, where the rest of the platform uses the synchronous SQLAlchemy session
factory.  LLM calls are async (they use ``httpx``), so each agent stage runs in
its own ``asyncio.run`` scope.  Every stage is persisted as it completes, which
keeps the SSE endpoint and the Claim Ledger useful while the debate is running.

Stage order (Requirement 8.2/8.5):
  1. Bull and Bear openings (parallel)
  2. Bull and Bear rebuttals (parallel)
  3. Bull and Bear closings (parallel)
  4. Deterministic claim extraction
  5. Evidence Auditor verification
  6. Independent Judge report
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import select

from agents.bear_agent import run_bear_analyst
from agents.bull_agent import run_bull_analyst
from agents.claim_extractor import (
    claim_to_dict,
    collect_claim_seeds,
)
from agents.claude_client import LLMClient, normalize_model_name, resolve_provider
from agents.debate_turns import run_closing, run_rebuttal
from agents.schemas import ClaimStatus
from database import get_sync_db
from judging.judge_agent import (
    DEFAULT_DISCLAIMER,
    fallback_judge_output,
    run_judge_render,
)
from research.models import (
    AgentRun,
    Claim,
    DebateMessage,
    JudgeReport,
    ResearchAnalysis,
    ResearchSnapshot,
    VerificationResult,
)
from research.snapshot_builder import (
    format_filing_references,
    format_filing_sections,
    format_financial_facts,
)
from theses.models import Thesis, ThesisVersion
from verification.auditor_agent import (
    fallback_verification_results,
    run_auditor_verify,
)

logger = logging.getLogger(__name__)

# Prompt budgets are sized for Groq's 8K tokens-per-minute free tier: a single
# request must include the prompt and its completion, so the whole debate keeps
# each call under roughly 6K tokens.
_PROMPT_FACTS_CHARS = 6_000
_PROMPT_FILINGS_CHARS = 10_000


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _json_safe(value: Any) -> Any:
    """Round-trip a value through JSON so it can be stored in a JSONB column."""
    return json.loads(json.dumps(value, default=str))


@dataclass(frozen=True)
class DebateContext:
    analysis_id: uuid.UUID
    company_id: uuid.UUID
    snapshot_id: uuid.UUID
    company_name: str
    ticker: str
    cik: str
    model_version: str
    prompt_version: str
    data_version: str | None
    financial_facts_text: str
    filing_sections_text: str
    filing_references: str
    thesis_text: str = ""


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------


def _start_agent_runs(
    analysis_id: uuid.UUID,
    specs: Sequence[tuple[str, str, Dict[str, Any]]],
    *,
    model_version: str,
    prompt_version: str,
) -> Dict[str, uuid.UUID]:
    """Create ``agent_runs`` rows in the running state and return their IDs."""
    ids: Dict[str, uuid.UUID] = {}
    with get_sync_db() as db:
        for agent_type, agent_name, prompt in specs:
            run = AgentRun(
                id=uuid.uuid4(),
                analysis_id=analysis_id,
                agent_type=agent_type,
                agent_name=agent_name,
                status="running",
                model_version=model_version,
                prompt_version=prompt_version,
                started_at=_utcnow(),
                prompt_json=_json_safe(prompt),
            )
            db.add(run)
            db.flush()
            ids[agent_name] = run.id
    return ids


def _finish_agent_run(
    run_id: uuid.UUID,
    *,
    output: Optional[Dict[str, Any]] = None,
    error: Optional[str] = None,
) -> None:
    with get_sync_db() as db:
        run = db.get(AgentRun, run_id)
        if run is None:
            return
        run.status = "failed" if error else "completed"
        run.completed_at = _utcnow()
        run.exit_code = "1" if error else "0"
        run.error_message = error[:4_000] if error else None
        if output is not None:
            run.output_json = _json_safe(output)


def _add_messages(
    analysis_id: uuid.UUID,
    *,
    stage: str,
    round_index: int,
    entries: Sequence[tuple[str, str, Dict[str, Any]]],
) -> None:
    with get_sync_db() as db:
        for agent_type, role, content in entries:
            db.add(
                DebateMessage(
                    id=uuid.uuid4(),
                    analysis_id=analysis_id,
                    stage=stage,
                    round_index=round_index,
                    agent_type=agent_type,
                    agent_name=f"{agent_type}_{stage}",
                    role=role,
                    content_json=_json_safe(content),
                )
            )


def _persist_claims(
    context: DebateContext,
    seeds: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    with get_sync_db() as db:
        existing_rows = (
            db.execute(select(Claim).where(Claim.analysis_id == context.analysis_id))
            .scalars()
            .all()
        )
        existing = {claim.claim_id: claim for claim in existing_rows}
        before = len(existing)

        ledger: List[Claim] = []
        for seed in seeds:
            claim = existing.get(seed["claim_id"])
            if claim is None:
                claim = Claim(
                    id=uuid.uuid4(),
                    analysis_id=context.analysis_id,
                    claim_id=seed["claim_id"],
                    category=seed["category"],
                    statement=seed["statement"],
                    position=seed["position"],
                    support_evidence_json=seed["support_evidence_json"],
                    verification_status=ClaimStatus.pending,
                )
                db.add(claim)
                existing[claim.claim_id] = claim
            ledger.append(claim)

        db.flush()
        logger.info(
            "Claim Ledger for analysis %s: %d claims (%d newly added)",
            context.analysis_id,
            len(ledger),
            len(ledger) - before,
        )
        return [claim_to_dict(claim) for claim in ledger]


def _persist_audit(
    analysis_id: uuid.UUID,
    *,
    auditor_run_id: uuid.UUID,
    verification_results: Dict[str, Dict[str, Any]],
) -> None:
    with get_sync_db() as db:
        claims = (
            db.execute(select(Claim).where(Claim.analysis_id == analysis_id))
            .scalars()
            .all()
        )
        for claim in claims:
            result = verification_results.get(claim.claim_id)
            if not result:
                result = {
                    "status": ClaimStatus.unverified,
                    "justification": "The auditor returned no result for this claim.",
                }

            status = str(result.get("status") or ClaimStatus.inconclusive)
            if status not in ClaimStatus.ALL:
                status = ClaimStatus.inconclusive

            claim.verification_status = status
            claim.auditor_run_id = auditor_run_id

            contradictions = result.get("contradictions")
            db.add(
                VerificationResult(
                    id=uuid.uuid4(),
                    claim_id=claim.id,
                    auditor_run_id=auditor_run_id,
                    verified_against="filing_section",
                    period_check=result.get("period_check"),
                    context_check=result.get("context_check"),
                    contradictions=contradictions if isinstance(contradictions, list) else None,
                    result=status,
                    justification=result.get("justification"),
                    checked_at=_utcnow(),
                )
            )


def _persist_judge(
    context: DebateContext,
    *,
    judge_run_id: uuid.UUID,
    judge_result: Dict[str, Any],
    verification_summary: Dict[str, int],
    claim_count: int,
    judge_fallback: bool,
) -> None:
    breakdown = judge_result.get("score_breakdown") or {}
    with get_sync_db() as db:
        analysis = db.get(ResearchAnalysis, context.analysis_id)
        if analysis is None:
            raise ValueError(f"Analysis {context.analysis_id} disappeared")

        report = JudgeReport(
            id=uuid.uuid4(),
            analysis_id=context.analysis_id,
            judge_run_id=judge_run_id,
            overall_score=int(judge_result.get("overall_score") or 0),
            accuracy_score=breakdown.get("accuracy"),
            evidence_score=breakdown.get("evidence"),
            reasoning_score=breakdown.get("reasoning"),
            counterargument_score=breakdown.get("counterargument"),
            uncertainty_score=breakdown.get("uncertainty"),
            verdict=judge_result.get("verdict") or "inconclusive",
            disclaimer_text=judge_result.get("disclaimer_text") or DEFAULT_DISCLAIMER,
            key_findings=list(judge_result.get("key_findings") or []),
            written_at=_utcnow(),
        )
        db.add(report)

        claims = (
            db.execute(select(Claim).where(Claim.analysis_id == context.analysis_id))
            .scalars()
            .all()
        )
        for claim in claims:
            claim.judge_disclaimer = report.disclaimer_text

        analysis.status = "completed"
        analysis.completed_at = _utcnow()
        analysis.error_message = None
        analysis.assessment = _json_safe(
            {
                "overall_score": report.overall_score,
                "score_breakdown": breakdown,
                "verdict": report.verdict,
                "key_findings": report.key_findings,
                "disclaimer_text": report.disclaimer_text,
                "verification_summary": verification_summary,
                "claim_count": claim_count,
                "judge_fallback": judge_fallback,
                "model_version": context.model_version,
                "prompt_version": context.prompt_version,
                # Full judge output (strongest arguments, unsupported claims,
                # unresolved questions, risks, limitations) for the report UI.
                "judge_detail": _json_safe(judge_result),
            }
        )


def _mark_failed(analysis_id: uuid.UUID, error: str) -> None:
    with get_sync_db() as db:
        analysis = db.get(ResearchAnalysis, analysis_id)
        if analysis is not None:
            analysis.status = "failed"
            analysis.error_message = error[:4_000]
            analysis.completed_at = _utcnow()

        running = (
            db.execute(
                select(AgentRun).where(
                    AgentRun.analysis_id == analysis_id,
                    AgentRun.status == "running",
                )
            )
            .scalars()
            .all()
        )
        for run in running:
            run.status = "failed"
            run.completed_at = _utcnow()
            run.exit_code = "1"
            run.error_message = error[:4_000]


# ---------------------------------------------------------------------------
# Context loading
# ---------------------------------------------------------------------------


def _prepare_context(analysis_id: uuid.UUID) -> Optional[DebateContext]:
    """Load snapshot inputs and mark the analysis as running.

    Returns ``None`` when the analysis has already completed, making the
    Celery task idempotent.
    """
    with get_sync_db() as db:
        analysis = db.get(ResearchAnalysis, analysis_id)
        if analysis is None:
            raise ValueError(f"Research analysis {analysis_id} not found")
        if analysis.status == "completed":
            logger.info("Analysis %s is already completed; skipping", analysis_id)
            return None
        if analysis.status == "running":
            logger.info("Analysis %s is already running; skipping duplicate", analysis_id)
            return None

        snapshot = (
            db.get(ResearchSnapshot, analysis.snapshot_id)
            if analysis.snapshot_id
            else None
        )
        if snapshot is None:
            raise ValueError(
                f"Analysis {analysis_id} has no research snapshot to debate"
            )

        profile = snapshot.company_profile_json or {}

        # When the analysis was started from a thesis ("Debate this thesis"),
        # include that version's text so the committee argues the investor's
        # actual case rather than the company in general.
        thesis_text = ""
        if analysis.thesis_version_id:
            version = db.get(ThesisVersion, analysis.thesis_version_id)
            if version is not None:
                thesis = db.get(Thesis, version.thesis_id)
                title = thesis.title if thesis is not None else "Investor thesis"
                assumptions = [
                    str(item).strip()
                    for item in (version.assumptions or [])
                    if str(item).strip()
                ]
                parts = [f"Title: {title}", f"Thesis: {version.content}"]
                if assumptions:
                    parts.append(
                        "Assumptions:\n"
                        + "\n".join(f"- {item}" for item in assumptions)
                    )
                thesis_text = "\n".join(parts)

        normalized_model = normalize_model_name(
            resolve_provider(), analysis.model_version
        )
        if normalized_model != analysis.model_version:
            logger.info(
                "Upgrading analysis %s model from %s to %s",
                analysis_id,
                analysis.model_version,
                normalized_model,
            )
            analysis.model_version = normalized_model

        context = DebateContext(
            analysis_id=analysis.id,
            company_id=analysis.company_id,
            snapshot_id=snapshot.snapshot_id,
            company_name=str(profile.get("name") or "Unknown company"),
            ticker=str(profile.get("ticker") or ""),
            cik=str(profile.get("cik") or ""),
            model_version=normalized_model,
            prompt_version=analysis.prompt_version,
            data_version=snapshot.data_version,
            financial_facts_text=format_financial_facts(
                snapshot, max_chars=_PROMPT_FACTS_CHARS
            ),
            filing_sections_text=format_filing_sections(
                snapshot, max_chars=_PROMPT_FILINGS_CHARS
            ),
            filing_references=format_filing_references(snapshot),
            thesis_text=thesis_text,
        )

        # A retry starts from a clean slate: duplicate messages, claims and
        # reports from a failed attempt would otherwise confuse the next
        # debate and inflate the judge's ledger.
        db.query(VerificationResult).filter(
            VerificationResult.claim_id.in_(
                select(Claim.id).where(Claim.analysis_id == analysis.id)
            )
        ).delete(synchronize_session=False)
        db.query(DebateMessage).filter(
            DebateMessage.analysis_id == analysis.id
        ).delete(synchronize_session=False)
        db.query(Claim).filter(Claim.analysis_id == analysis.id).delete(
            synchronize_session=False
        )
        db.query(JudgeReport).filter(
            JudgeReport.analysis_id == analysis.id
        ).delete(synchronize_session=False)

        analysis.status = "running"
        analysis.started_at = _utcnow()
        analysis.completed_at = None
        analysis.error_message = None
        analysis.assessment = None
        analysis.data_version = snapshot.data_version

        # If a previous attempt died mid-stage, close its orphaned runs before
        # starting a fresh set.
        orphaned = (
            db.execute(
                select(AgentRun).where(
                    AgentRun.analysis_id == analysis_id,
                    AgentRun.status == "running",
                )
            )
            .scalars()
            .all()
        )
        for run in orphaned:
            run.status = "failed"
            run.completed_at = _utcnow()
            run.exit_code = "1"
            run.error_message = "Interrupted by a new analysis attempt."

    return context


# ---------------------------------------------------------------------------
# LLM stage execution
# ---------------------------------------------------------------------------


def _run_openings(
    context: DebateContext,
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    async def _execute() -> tuple[Dict[str, Any], Dict[str, Any]]:
        async with LLMClient() as bull_client, LLMClient() as bear_client:
            return await asyncio.gather(
                run_bull_analyst(
                    client=bull_client,
                    company_name=context.company_name,
                    ticker=context.ticker,
                    cik=context.cik,
                    financial_facts_text=context.financial_facts_text,
                    filing_sections_text=context.filing_sections_text,
                    thesis_text=context.thesis_text,
                    model_version=context.model_version,
                    prompt_version=context.prompt_version,
                ),
                run_bear_analyst(
                    client=bear_client,
                    company_name=context.company_name,
                    ticker=context.ticker,
                    cik=context.cik,
                    financial_facts_text=context.financial_facts_text,
                    filing_sections_text=context.filing_sections_text,
                    thesis_text=context.thesis_text,
                    model_version=context.model_version,
                    prompt_version=context.prompt_version,
                ),
            )

    return asyncio.run(_execute())


def _run_rebuttals(
    context: DebateContext,
    bull_opening: Dict[str, Any],
    bear_opening: Dict[str, Any],
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    async def _execute() -> tuple[Dict[str, Any], Dict[str, Any]]:
        async with LLMClient() as bull_client, LLMClient() as bear_client:
            return await asyncio.gather(
                run_rebuttal(
                    client=bull_client,
                    side="bull",
                    company_name=context.company_name,
                    ticker=context.ticker,
                    own_opening=bull_opening,
                    opponent_opening=bear_opening,
                    model_version=context.model_version,
                    prompt_version=context.prompt_version,
                ),
                run_rebuttal(
                    client=bear_client,
                    side="bear",
                    company_name=context.company_name,
                    ticker=context.ticker,
                    own_opening=bear_opening,
                    opponent_opening=bull_opening,
                    model_version=context.model_version,
                    prompt_version=context.prompt_version,
                ),
            )

    return asyncio.run(_execute())


def _run_closings(
    context: DebateContext,
    *,
    bull_opening: Dict[str, Any],
    bear_opening: Dict[str, Any],
    bull_rebuttal: Dict[str, Any],
    bear_rebuttal: Dict[str, Any],
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    async def _execute() -> tuple[Dict[str, Any], Dict[str, Any]]:
        async with LLMClient() as bull_client, LLMClient() as bear_client:
            return await asyncio.gather(
                run_closing(
                    client=bull_client,
                    side="bull",
                    company_name=context.company_name,
                    ticker=context.ticker,
                    own_opening=bull_opening,
                    opponent_opening=bear_opening,
                    own_rebuttal=bull_rebuttal,
                    opponent_rebuttal=bear_rebuttal,
                    model_version=context.model_version,
                    prompt_version=context.prompt_version,
                ),
                run_closing(
                    client=bear_client,
                    side="bear",
                    company_name=context.company_name,
                    ticker=context.ticker,
                    own_opening=bear_opening,
                    opponent_opening=bull_opening,
                    own_rebuttal=bear_rebuttal,
                    opponent_rebuttal=bull_rebuttal,
                    model_version=context.model_version,
                    prompt_version=context.prompt_version,
                ),
            )

    return asyncio.run(_execute())


def _run_auditor(
    context: DebateContext,
    claims: List[Dict[str, Any]],
) -> Dict[str, Any]:
    async def _execute() -> Dict[str, Any]:
        async with LLMClient() as client:
            return await run_auditor_verify(
                client=client,
                claims=claims,
                filing_references=(
                    "Financial facts from SEC XBRL (canonical numeric evidence):\n"
                    f"{context.financial_facts_text[:6000]}\n\n"
                    "Filing excerpt:\n"
                    f"{context.filing_sections_text[:4000]}\n\n"
                    "Available filing references:\n"
                    f"{context.filing_references[:1200]}"
                ),
                model_version=context.model_version,
                prompt_version=context.prompt_version,
            )

    return asyncio.run(_execute())


def _run_judge(
    context: DebateContext,
    *,
    bull_opening: Dict[str, Any],
    bear_opening: Dict[str, Any],
    bull_rebuttal: Dict[str, Any],
    bear_rebuttal: Dict[str, Any],
    bull_closing: Dict[str, Any],
    bear_closing: Dict[str, Any],
    verification_results: Dict[str, Dict[str, Any]],
    claim_ledger: List[Dict[str, Any]],
) -> Dict[str, Any]:
    analysis_summary = json.dumps(
        {
            "company": context.company_name,
            "ticker": context.ticker,
            "cik": context.cik,
            "bull_opening": bull_opening,
            "bear_opening": bear_opening,
            "bull_rebuttal": bull_rebuttal,
            "bear_rebuttal": bear_rebuttal,
            "bull_closing": bull_closing,
            "bear_closing": bear_closing,
        },
        ensure_ascii=False,
        default=str,
    )[:6_000]

    async def _execute() -> Dict[str, Any]:
        async with LLMClient() as client:
            return await run_judge_render(
                client=client,
                analysis_summary=analysis_summary,
                verification_results=verification_results,
                claim_ledger=claim_ledger,
                model_version=context.model_version,
                prompt_version=context.prompt_version,
            )

    return asyncio.run(_execute())


# ---------------------------------------------------------------------------
# Public pipeline
# ---------------------------------------------------------------------------


def run_debate_pipeline(analysis_id: str | uuid.UUID) -> Dict[str, Any]:
    """Run the complete research committee for *analysis_id*.

    The function is safe to call from a Celery task or FastAPI BackgroundTasks
    fallback.  It never returns partial ORM objects; the returned dictionary is
    JSON-serialisable and suitable for a Celery result backend.
    """
    analysis_uuid = uuid.UUID(str(analysis_id))
    context = _prepare_context(analysis_uuid)
    if context is None:
        return {
            "analysis_id": str(analysis_uuid),
            "status": "completed",
            "already_completed": True,
        }

    run_ids: Dict[str, uuid.UUID] = {}
    try:
        run_ids = _start_agent_runs(
            context.analysis_id,
            [
                ("bull", "bull", {"stage": "bull_debate"}),
                ("bear", "bear", {"stage": "bear_debate"}),
            ],
            model_version=context.model_version,
            prompt_version=context.prompt_version,
        )

        bull_opening, bear_opening = _run_openings(context)
        _add_messages(
            context.analysis_id,
            stage="opening",
            round_index=1,
            entries=[
                ("bull", "opening", bull_opening),
                ("bear", "opening", bear_opening),
            ],
        )

        bull_rebuttal, bear_rebuttal = _run_rebuttals(
            context, bull_opening, bear_opening
        )
        _add_messages(
            context.analysis_id,
            stage="rebuttal",
            round_index=2,
            entries=[
                ("bull", "rebuttal", bull_rebuttal),
                ("bear", "rebuttal", bear_rebuttal),
            ],
        )

        bull_closing, bear_closing = _run_closings(
            context,
            bull_opening=bull_opening,
            bear_opening=bear_opening,
            bull_rebuttal=bull_rebuttal,
            bear_rebuttal=bear_rebuttal,
        )
        _add_messages(
            context.analysis_id,
            stage="closing",
            round_index=3,
            entries=[
                ("bull", "closing", bull_closing),
                ("bear", "closing", bear_closing),
            ],
        )

        _finish_agent_run(
            run_ids["bull"],
            output={
                "opening": bull_opening,
                "rebuttal": bull_rebuttal,
                "closing": bull_closing,
            },
        )
        _finish_agent_run(
            run_ids["bear"],
            output={
                "opening": bear_opening,
                "rebuttal": bear_rebuttal,
                "closing": bear_closing,
            },
        )

        seeds = collect_claim_seeds(
            bull_opening,
            bear_opening,
            debate_statements=[
                {
                    "side": "bull",
                    "stage": "rebuttal",
                    "position": "positive",
                    "statements": bull_rebuttal.get("rebuttal_points", []),
                },
                {
                    "side": "bear",
                    "stage": "rebuttal",
                    "position": "negative",
                    "statements": bear_rebuttal.get("rebuttal_points", []),
                },
                {
                    "side": "bull",
                    "stage": "closing",
                    "position": "positive",
                    "statements": [bull_closing.get("closing_statement")]
                    + list(bull_closing.get("strongest_points") or []),
                },
                {
                    "side": "bear",
                    "stage": "closing",
                    "position": "negative",
                    "statements": [bear_closing.get("closing_statement")]
                    + list(bear_closing.get("strongest_points") or []),
                },
            ],
        )
        claim_ledger = _persist_claims(context, seeds)

        audit_run_id = _start_agent_runs(
            context.analysis_id,
            [("auditor", "auditor", {"stage": "audit", "claim_count": len(claim_ledger)})],
            model_version=context.model_version,
            prompt_version=context.prompt_version,
        )["auditor"]

        judge_fallback = False
        try:
            auditor_result = _run_auditor(context, claim_ledger)
            _finish_agent_run(audit_run_id, output=auditor_result)
        except Exception as exc:  # noqa: BLE001 - audit failure must not kill the debate
            logger.warning("Auditor unavailable; persisting fallback results: %s", exc)
            auditor_result = fallback_verification_results(
                claim_ledger, reason=str(exc)
            )
            _finish_agent_run(audit_run_id, error=str(exc))

        verification_results = auditor_result.get("verification_results") or {}
        _persist_audit(
            context.analysis_id,
            auditor_run_id=audit_run_id,
            verification_results=verification_results,
        )

        judge_run_id = _start_agent_runs(
            context.analysis_id,
            [("judge", "judge", {"stage": "judge", "claim_count": len(claim_ledger)})],
            model_version=context.model_version,
            prompt_version=context.prompt_version,
        )["judge"]

        try:
            judge_result = _run_judge(
                context,
                bull_opening=bull_opening,
                bear_opening=bear_opening,
                bull_rebuttal=bull_rebuttal,
                bear_rebuttal=bear_rebuttal,
                bull_closing=bull_closing,
                bear_closing=bear_closing,
                verification_results=verification_results,
                claim_ledger=claim_ledger,
            )
            _finish_agent_run(judge_run_id, output=judge_result)
        except Exception as exc:  # noqa: BLE001 - fallback keeps the report available
            logger.warning("Judge unavailable; persisting fallback report: %s", exc)
            judge_result = fallback_judge_output(
                reason=str(exc), verification_results=verification_results
            )
            judge_fallback = True
            _finish_agent_run(judge_run_id, error=str(exc))

        _persist_judge(
            context,
            judge_run_id=judge_run_id,
            judge_result=judge_result,
            verification_summary=auditor_result.get("verification_summary") or {},
            claim_count=len(claim_ledger),
            judge_fallback=judge_fallback,
        )

        logger.info(
            "Completed debate for analysis %s: %d claims, verdict=%s, score=%s",
            context.analysis_id,
            len(claim_ledger),
            judge_result.get("verdict"),
            judge_result.get("overall_score"),
        )
        return {
            "analysis_id": str(context.analysis_id),
            "status": "completed",
            "claim_count": len(claim_ledger),
            "verification_summary": auditor_result.get("verification_summary") or {},
            "overall_score": judge_result.get("overall_score"),
            "verdict": judge_result.get("verdict"),
            "judge_fallback": judge_fallback,
        }

    except Exception as exc:  # noqa: BLE001 - propagate after recording failure
        logger.exception("Debate pipeline failed for analysis %s", analysis_uuid)
        _mark_failed(analysis_uuid, str(exc))
        raise


__all__ = ["DebateContext", "run_debate_pipeline"]
