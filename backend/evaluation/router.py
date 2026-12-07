"""Evaluation API router (Phase 6).

Endpoints
---------
POST /api/v1/evaluation/scenarios              create a replay scenario
POST /api/v1/evaluation/scenarios/{id}/run     execute it and persist a run
GET  /api/v1/evaluation/metrics                aggregated performance metrics

A scenario's ``config_json`` holds ``analysis_ids`` (required) and may hold
``expected_verdicts`` (``{analysis_id: supports|contradicts|draw|inconclusive}``)
used to score the replayed analyses against their recorded judge verdicts.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import get_optional_user
from auth.models import User
from database import get_db
from evaluation.models import EvaluationRun, EvaluationScenario, ModelEvaluationMetric
from research.models import JudgeReport, ResearchAnalysis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/evaluation", tags=["evaluation"])

_POSITIVE_VERDICT = "supports"


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class ScenarioCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = None
    config: Dict[str, Any] = Field(
        ...,
        description=(
            "Replay config. Required: analysis_ids (list of UUIDs). Optional: "
            "expected_verdicts ({analysis_id: verdict})."
        ),
    )


def _validate_config(config: Dict[str, Any]) -> List[str]:
    analysis_ids = config.get("analysis_ids")
    if not isinstance(analysis_ids, list) or not analysis_ids:
        raise HTTPException(
            status_code=400,
            detail="Invalid scenario config: 'analysis_ids' must be a non-empty list",
        )
    parsed: List[str] = []
    for value in analysis_ids:
        try:
            parsed.append(str(uuid.UUID(str(value))))
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid analysis id {value!r} in config",
            ) from exc
    return parsed


def _round(value: Optional[Decimal | float]) -> Optional[float]:
    if value is None:
        return None
    return round(float(value), 2)


# ---------------------------------------------------------------------------
# POST /api/v1/evaluation/scenarios
# ---------------------------------------------------------------------------


@router.post("/scenarios", status_code=201, summary="Create an evaluation scenario")
async def create_evaluation_scenario(
    payload: ScenarioCreate,
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
) -> dict:
    _validate_config(payload.config)

    scenario = EvaluationScenario(
        id=uuid.uuid4(),
        name=payload.name.strip(),
        description=payload.description,
        config_json=payload.config,
        is_active=True,
        created_by=current_user.id if current_user else None,
    )
    db.add(scenario)
    await db.commit()

    return {
        "id": str(scenario.id),
        "name": scenario.name,
        "description": scenario.description,
        "config": scenario.config_json,
        "is_active": scenario.is_active,
        "message": "Evaluation scenario created successfully.",
    }


# ---------------------------------------------------------------------------
# POST /api/v1/evaluation/scenarios/{id}/run
# ---------------------------------------------------------------------------


@router.get("/scenarios", summary="List evaluation scenarios")
async def list_evaluation_scenarios(
    db: AsyncSession = Depends(get_db),
    active_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    stmt = select(EvaluationScenario).order_by(EvaluationScenario.created_at.desc())
    if active_only:
        stmt = stmt.where(EvaluationScenario.is_active.is_(True))
    scenarios = (
        await db.execute(stmt.offset(max(0, offset)).limit(min(200, max(1, limit))))
    ).scalars().all()

    payload = [
        {
            "id": str(scenario.id),
            "name": scenario.name,
            "description": scenario.description,
            "config": scenario.config_json,
            "is_active": scenario.is_active,
            "created_at": scenario.created_at,
        }
        for scenario in scenarios
    ]
    return {"scenarios": payload, "total": len(payload)}


@router.post(
    "/scenarios/{scenario_id}/run",
    summary="Execute an evaluation replay scenario",
)
async def run_evaluation_scenario(
    scenario_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    scenario = await db.get(EvaluationScenario, scenario_id)
    if scenario is None:
        raise HTTPException(
            status_code=404, detail=f"Evaluation scenario {scenario_id} not found"
        )

    config = scenario.config_json or {}
    analysis_ids = _validate_config(config)
    expected: Dict[str, str] = {
        str(key): str(value).lower()
        for key, value in (config.get("expected_verdicts") or {}).items()
    }

    started_at = datetime.now(timezone.utc)
    actual_verdicts: Dict[str, Optional[str]] = {}
    for analysis_id in analysis_ids:
        analysis = await db.get(ResearchAnalysis, uuid.UUID(analysis_id))
        if analysis is None:
            actual_verdicts[analysis_id] = None
            continue
        report = (
            await db.execute(
                select(JudgeReport)
                .where(JudgeReport.analysis_id == analysis.id)
                .order_by(JudgeReport.written_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        actual_verdicts[analysis_id] = (
            report.verdict if report else (analysis.assessment or {}).get("verdict")
        )

    # Score only analyses that have both an expectation and an actual verdict.
    scored = [
        (expected[analysis_id], actual)
        for analysis_id, actual in actual_verdicts.items()
        if analysis_id in expected and actual
    ]

    verdict_accuracy: Optional[Decimal] = None
    precision: Optional[Decimal] = None
    recall: Optional[Decimal] = None
    false_positives = 0
    false_negatives = 0

    if scored:
        correct = sum(1 for exp, act in scored if exp == act)
        verdict_accuracy = Decimal(round(100.0 * correct / len(scored), 2))

        tp = sum(1 for exp, act in scored if exp == _POSITIVE_VERDICT and act == _POSITIVE_VERDICT)
        fp = sum(1 for exp, act in scored if exp != _POSITIVE_VERDICT and act == _POSITIVE_VERDICT)
        fn = sum(1 for exp, act in scored if exp == _POSITIVE_VERDICT and act != _POSITIVE_VERDICT)
        false_positives, false_negatives = fp, fn
        if tp + fp:
            precision = Decimal(round(100.0 * tp / (tp + fp), 2))
        if tp + fn:
            recall = Decimal(round(100.0 * tp / (tp + fn), 2))

    scenario.is_active = False
    run = EvaluationRun(
        id=uuid.uuid4(),
        scenario_id=scenario.id,
        analysis_id=None,
        status="completed",
        started_at=started_at,
        completed_at=datetime.now(timezone.utc),
        verdict_accuracy=verdict_accuracy,
        precision=precision,
        recall=recall,
        false_positives=false_positives,
        false_negatives=false_negatives,
    )
    db.add(run)
    await db.commit()

    return {
        "scenario_id": str(scenario.id),
        "run_id": str(run.id),
        "status": run.status,
        "analyses_replayed": len(analysis_ids),
        "analyses_scored": len(scored),
        "message": (
            "Evaluation scenario replay completed."
            if scored
            else (
                "Replay completed, but no analysis had both an expected and an "
                "actual verdict, so no metrics were computed. Add "
                "'expected_verdicts' to the scenario config to score it."
            )
        ),
        "metrics": {
            "verdict_accuracy": _round(verdict_accuracy),
            "precision": _round(precision),
            "recall": _round(recall),
            "false_positives": false_positives,
            "false_negatives": false_negatives,
        },
    }


# ---------------------------------------------------------------------------
# GET /api/v1/evaluation/metrics
# ---------------------------------------------------------------------------


@router.get("/metrics", summary="Evaluation metrics dashboard")
async def get_evaluation_metrics(
    db: AsyncSession = Depends(get_db),
    model_version: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> dict:
    run_filters = []
    if start_date:
        run_filters.append(EvaluationRun.completed_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        run_filters.append(EvaluationRun.completed_at <= datetime.combine(end_date, datetime.max.time()))

    totals = (
        await db.execute(
            select(
                func.count(EvaluationRun.id),
                func.avg(EvaluationRun.verdict_accuracy),
                func.avg(EvaluationRun.precision),
                func.avg(EvaluationRun.recall),
            ).where(*run_filters)
        )
    ).one()

    payload: Dict[str, Any] = {
        "total_runs": int(totals[0] or 0),
        "average_metrics": {
            "avg_verdict_accuracy": _round(totals[1]),
            "avg_precision": _round(totals[2]),
            "avg_recall": _round(totals[3]),
        },
        "model_version_filter": model_version,
        "date_range": {
            "start": start_date.isoformat() if start_date else None,
            "end": end_date.isoformat() if end_date else None,
        },
    }

    if model_version:
        try:
            model_uuid = uuid.UUID(model_version)
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=400, detail="model_version must be a UUID"
            ) from exc

        rows = (
            await db.execute(
                select(
                    ModelEvaluationMetric.metric_name,
                    func.avg(ModelEvaluationMetric.metric_value),
                )
                .where(ModelEvaluationMetric.model_version_id == model_uuid)
                .group_by(ModelEvaluationMetric.metric_name)
            )
        ).all()
        payload["model_metrics"] = {
            name: _round(value) for name, value in rows
        }

    return payload
