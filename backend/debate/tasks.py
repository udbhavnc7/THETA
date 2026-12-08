"""Celery tasks for the Phase 3 research debate pipeline."""

from __future__ import annotations

import logging

from celery_app import celery_app

logger = logging.getLogger(__name__)

# A debate that has been "running" for this long is assumed orphaned: the
# worker crashed or was restarted and acks_late redelivery hit the duplicate
# guard.  Reaping lets the user retry instead of waiting forever.
STALE_ANALYSIS_AFTER_MINUTES = 60


@celery_app.task(name="run_debate", bind=True)
def run_debate(self, analysis_id: str) -> dict:
    """Execute the Bull/Bear → Auditor → Judge pipeline for one analysis."""
    from debate.orchestrator import run_debate_pipeline

    logger.info("run_debate started for analysis %s (task %s)", analysis_id, self.request.id)
    return run_debate_pipeline(analysis_id)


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
