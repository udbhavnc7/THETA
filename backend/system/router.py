"""System health router (Phase 7).

GET /api/v1/system/health  comprehensive dependency health check
"""

from __future__ import annotations

import asyncio
import logging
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
        "llm_provider": settings.LLM_PROVIDER,
        "edgar_user_agent_configured": bool(settings.EDGAR_USER_AGENT),
        "timestamp": int(time.time()),
    }


__all__ = ["router"]
