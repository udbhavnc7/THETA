"""Celery tasks for the Phase 3 research debate pipeline."""

from __future__ import annotations

import logging

from celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="run_debate", bind=True)
def run_debate(self, analysis_id: str) -> dict:
    """Execute the Bull/Bear → Auditor → Judge pipeline for one analysis."""
    from debate.orchestrator import run_debate_pipeline

    logger.info("run_debate started for analysis %s (task %s)", analysis_id, self.request.id)
    return run_debate_pipeline(analysis_id)


__all__ = ["run_debate"]
