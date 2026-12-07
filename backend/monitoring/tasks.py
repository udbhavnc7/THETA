"""Celery tasks for continuous monitoring (Phase 5)."""

from __future__ import annotations

import asyncio
import logging
import uuid

from sqlalchemy import distinct, select

from celery_app import celery_app
from database import AsyncSessionLocal, get_sync_db
from monitoring.models import WatchlistItem
from monitoring.service import check_company_filings

logger = logging.getLogger(__name__)


async def _check_all_company_filings(company_ids: list[uuid.UUID]) -> dict[str, str]:
    results: dict[str, str] = {}
    async with AsyncSessionLocal() as db:
        for company_id in company_ids:
            try:
                result = await check_company_filings(db, company_id)
                results[str(company_id)] = str(result.get("status"))
            except Exception as exc:  # noqa: BLE001 - one company must not stop the sweep
                logger.warning("Filing check failed for %s: %s", company_id, exc)
                await db.rollback()
                results[str(company_id)] = f"error: {exc}"
    return results


@celery_app.task(name="check_watched_filings")
def check_watched_filings() -> dict[str, str]:
    """Poll EDGAR for every company on any watchlist and raise alerts."""
    with get_sync_db() as db:
        company_ids = [
            uuid.UUID(str(row))
            for row in db.execute(select(distinct(WatchlistItem.company_id))).scalars().all()
        ]

    if not company_ids:
        return {}

    logger.info("Checking EDGAR filings for %d watched companies", len(company_ids))
    return asyncio.run(_check_all_company_filings(company_ids))


__all__ = ["check_watched_filings"]
