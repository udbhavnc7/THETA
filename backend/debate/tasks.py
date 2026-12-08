"""Celery tasks for the Phase 3 research debate pipeline."""

from __future__ import annotations

import logging
import uuid

from celery_app import celery_app

logger = logging.getLogger(__name__)

# A debate that has been "running" for this long is assumed orphaned: the
# worker crashed or was restarted and acks_late redelivery hit the duplicate
# guard.  Reaping lets the user retry instead of waiting forever.
STALE_ANALYSIS_AFTER_MINUTES = 60


def _mark_analysis_failed(analysis_id: str, error: BaseException) -> None:
    """Record an unexpected pipeline crash so the analysis is not stuck."""
    from datetime import datetime, timezone

    from database import get_sync_db
    from research.models import ResearchAnalysis

    try:
        with get_sync_db() as db:
            analysis = db.get(ResearchAnalysis, uuid.UUID(str(analysis_id)))
            if analysis is None or analysis.status not in ("queued", "running"):
                return
            analysis.status = "failed"
            analysis.completed_at = datetime.now(timezone.utc)
            analysis.error_message = f"{type(error).__name__}: {error}"[:2_000]
    except Exception:  # noqa: BLE001 - never mask the original failure
        logger.exception("Could not mark analysis %s as failed", analysis_id)


@celery_app.task(name="run_debate", bind=True)
def run_debate(self, analysis_id: str) -> dict:
    """Execute the Bull/Bear → Auditor → Judge pipeline for one analysis."""
    logger.info("run_debate started for analysis %s (task %s)", analysis_id, self.request.id)
    return run_debate_safely(analysis_id)


def run_debate_safely(analysis_id: str) -> dict:
    """Run the pipeline, recording unexpected crashes on the analysis row."""
    from debate.orchestrator import run_debate_pipeline

    try:
        return run_debate_pipeline(analysis_id)
    except Exception as exc:
        _mark_analysis_failed(analysis_id, exc)
        raise


@celery_app.task(name="reap_stale_analyses")
def reap_stale_analyses() -> dict:
    """Mark analyses stuck in ``running`` as failed so they can be retried."""
    from datetime import datetime, timedelta, timezone

    from database import get_sync_db
    from research.models import AgentRun, ResearchAnalysis

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=STALE_ANALYSIS_AFTER_MINUTES)
    reaped: list[str] = []

    with get_sync_db() as db:
        stale = (
            db.query(ResearchAnalysis)
            .filter(
                ResearchAnalysis.status == "running",
                ResearchAnalysis.started_at.isnot(None),
                ResearchAnalysis.started_at < cutoff,
            )
            .all()
        )
        for analysis in stale:
            analysis.status = "failed"
            analysis.completed_at = now
            analysis.error_message = (
                "Analysis timed out after "
                f"{STALE_ANALYSIS_AFTER_MINUTES} minutes without completing. "
                "The worker may have restarted; run the analysis again."
            )
            reaped.append(str(analysis.id))

            runs = (
                db.query(AgentRun)
                .filter(AgentRun.analysis_id == analysis.id, AgentRun.status == "running")
                .all()
            )
            for run in runs:
                run.status = "failed"
                run.completed_at = now
                run.exit_code = "1"
                run.error_message = "Interrupted: analysis was reaped after timeout."

    if reaped:
        logger.warning("Reaped %d stale analyses: %s", len(reaped), ", ".join(reaped))
    return {"reaped": reaped}


__all__ = ["run_debate", "reap_stale_analyses"]
