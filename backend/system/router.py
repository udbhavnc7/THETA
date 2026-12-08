"""System health router (Phase 7).

GET /api/v1/system/health  comprehensive dependency health check
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/system", tags=["ops"])


async def _check_redis() -> str:
    try:
        import redis.asyncio as redis

        client = redis.from_url(
            settings.REDIS_URL or "redis://localhost:6379/0",
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        try:
            await client.ping()
            return "ok"
        finally:
            await client.aclose()
    except Exception as exc:  # noqa: BLE001 - health checks must not raise
        logger.warning("Redis health check failed: %s", exc)
        return "error"


def _celery_ping() -> int:
    from celery_app import celery_worker_count

    return celery_worker_count(timeout=1.0)


async def _check_celery() -> dict[str, Any]:
    """Report whether any Celery worker answered the broker broadcast.

    Ingestion and the debate pipeline also have inline fallbacks, so a missing
    worker is informational rather than a hard dependency failure.
    """
    try:
        workers = await asyncio.to_thread(_celery_ping)
        return {"status": "ok" if workers else "no_worker", "workers": workers}
    except Exception as exc:  # noqa: BLE001 - health checks must not raise
        logger.warning("Celery health check failed: %s", exc)
        return {
            "status": "error",
            "workers": 0,
            "detail": f"{type(exc).__name__}: {exc}"[:500],
        }


def _worker_process_count() -> int:
    """Count live Celery worker processes via /proc (Linux/Render only)."""
    try:
        entries = os.listdir("/proc")
    except OSError:
        return 0

    count = 0
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/cmdline", "rb") as handle:
                cmdline = handle.read().replace(b"\0", b" ").decode(
                    "utf-8", "replace"
                )
        except OSError:
            continue
        if "celery" in cmdline and "worker" in cmdline:
            count += 1
    return count


def _worker_log_stats() -> dict[str, Any]:
    """Size and age of the worker log, useful when the log has no errors."""
    try:
        stat = os.stat("/tmp/theta-worker.log")
    except OSError:
        return {"exists": False}
    return {
        "exists": True,
        "bytes": stat.st_size,
        "age_seconds": int(time.time() - stat.st_mtime),
    }


def _worker_log_tail(limit: int = 5) -> list[str]:
    """Return redacted error lines from the background worker log.

    ``start.sh`` tees worker output to /tmp.  Surfacing only the last few
    error-shaped lines keeps the public health endpoint useful for debugging
    without dumping environment details.
    """
    try:
        with open(
            "/tmp/theta-worker.log", "r", encoding="utf-8", errors="replace"
        ) as handle:
            lines = handle.readlines()[-400:]
    except OSError:
        return []

    markers = (
        "error",
        "traceback",
        "importerror",
        "modulenotfound",
        "versionmismatch",
        "operationalerror",
        "exited",
    )
    interesting: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not any(marker in line.lower() for marker in markers):
            continue
        line = re.sub(r"://[^@\s]+@", "://***@", line)
        line = re.sub(r"(gsk_|sk-)[A-Za-z0-9_-]+", "***", line)
        interesting.append(line[:400])
    return interesting[-limit:]


_LLM_MODEL_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


@router.get(
    "/llm/models",
    summary="List models available to the configured LLM provider",
)
async def list_llm_models() -> dict[str, Any]:
    """Return the provider's live model catalog for the configured API key."""
    from agents.claude_client import default_model_for_provider, resolve_provider

    provider = resolve_provider()
    configured = default_model_for_provider(provider)

    if provider == "mock":
        return {
            "provider": provider,
            "configured_model": configured,
            "models": ["mock-v1"],
        }
    if provider == "anthropic":
        return {
            "provider": provider,
            "configured_model": configured,
            "models": [configured],
            "note": "Anthropic does not expose an OpenAI-compatible model list.",
        }

    if provider == "groq":
        url = f"{settings.GROQ_BASE_URL.rstrip('/')}/models"
        api_key = settings.GROQ_API_KEY
    elif provider == "gemini":
        url = f"{settings.GEMINI_BASE_URL.rstrip('/')}/models"
        api_key = settings.GEMINI_API_KEY
    else:
        return {
            "provider": provider,
            "configured_model": configured,
            "models": [],
            "error": f"Unsupported provider {provider!r}",
        }

    if not api_key:
        return {
            "provider": provider,
            "configured_model": configured,
            "models": [],
            "error": "API key is not configured",
        }

    cache_key = f"{provider}:{configured}"
    cached = _LLM_MODEL_CACHE.get(cache_key)
    if cached and time.time() - cached[0] < 300:
        return cached[1]

    import httpx

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                url,
                headers={"Authorization": f"Bearer {api_key}"},
            )
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:  # noqa: BLE001 - diagnostics must not raise
        logger.warning("Could not list %s models: %s", provider, exc)
        return {
            "provider": provider,
            "configured_model": configured,
            "models": [],
            "error": f"{type(exc).__name__}: {exc}"[:400],
        }

    models = sorted(
        {
            str(item["id"])
            for item in payload.get("data", [])
            if isinstance(item, dict) and item.get("id")
        }
    )
    result = {
        "provider": provider,
        "configured_model": configured,
        "models": models,
    }
    _LLM_MODEL_CACHE[cache_key] = (time.time(), result)
    return result


@router.get("/health", summary="Comprehensive system health")
async def system_health(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Return the health of every dependency the API relies on."""
    try:
        await db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception as exc:  # noqa: BLE001 - report, never raise
        logger.warning("Database health check failed: %s", exc)
        db_status = "error"

    redis_status = await _check_redis()
    celery_status = await _check_celery()
    worker_processes = await asyncio.to_thread(_worker_process_count)
    if celery_status.get("status") == "no_worker" and worker_processes > 0:
        # The solo pool cannot answer ping while executing a task, so a live
        # process with no ping reply means busy, not dead.
        celery_status["status"] = "busy"
    celery_status["processes"] = worker_processes

    dependencies = {
        "database": db_status,
        "redis": redis_status,
    }
    overall = "ok" if all(value == "ok" for value in dependencies.values()) else "degraded"

    return {
        "status": overall,
        "version": "1.0.0",
        "environment": settings.ENVIRONMENT,
        "dependencies": dependencies,
        "celery": celery_status,
        "runtime": {
            "start_script": bool(os.environ.get("THETA_START_SCRIPT")),
            "worker_disabled": os.environ.get("DISABLE_CELERY_WORKER") == "1",
            "worker_log": _worker_log_tail(),
            "worker_log_stats": _worker_log_stats(),
        },
        "llm_provider": settings.LLM_PROVIDER,
        "edgar_user_agent_configured": bool(settings.EDGAR_USER_AGENT),
        "timestamp": int(time.time()),
    }


__all__ = ["router"]
