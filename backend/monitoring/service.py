"""Filing-change detection for watched companies.

Shared by the Celery task (``monitoring.tasks``) and the on-demand API
endpoint so the behaviour is identical whether a check is scheduled or
triggered by the user.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import distinct, select
from sqlalchemy.ext.asyncio import AsyncSession

from companies.models import Company
from monitoring.models import FilingTracker, UserAlert, Watchlist, WatchlistItem
from sec_ingestion.edgar_client import EdgarClient

logger = logging.getLogger(__name__)

_MAX_NEW_FILINGS = 10


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


async def check_company_filings(
    db: AsyncSession,
    company_id: uuid.UUID,
) -> dict[str, Any]:
    """Compare EDGAR's latest filing with the stored tracker for a company.

    Creates one ``new_filing`` alert per watching user for every filing newer
    than the last seen accession, then advances the tracker.  The caller owns
    the transaction (this function commits only when something changed).
    """
    company = await db.get(Company, company_id)
    if company is None:
        return {"company_id": str(company_id), "status": "company_not_found"}

    async with EdgarClient() as client:
        submissions = await client.get_submissions(company.cik)

    recent = (submissions.get("filings") or {}).get("recent") or {}
    accessions: list[str] = recent.get("accessionNumber") or []
    forms: list[str] = recent.get("form") or []
    filing_dates: list[str] = recent.get("filingDate") or []

    if not accessions:
        return {"company_id": str(company_id), "status": "no_filings_on_edgar"}

    latest_accession = accessions[0]
    tracker = (
        await db.execute(
            select(FilingTracker).where(FilingTracker.company_id == company.id)
        )
    ).scalar_one_or_none()
    previous_accession = tracker.last_accession_number if tracker else None

    if previous_accession == latest_accession:
        if tracker is not None:
            tracker.last_check_at = datetime.now(timezone.utc)
        return {
            "company_id": str(company_id),
            "status": "unchanged",
            "latest_accession": latest_accession,
        }

    new_filings: list[dict[str, str]] = []
    for index, accession in enumerate(accessions):
        if accession == previous_accession:
            break
        new_filings.append(
            {
                "accession_number": accession,
                "form_type": forms[index] if index < len(forms) else "filing",
                "filing_date": filing_dates[index] if index < len(filing_dates) else "",
            }
        )
        if len(new_filings) >= _MAX_NEW_FILINGS:
            break

    watcher_ids = (
        await db.execute(
            select(distinct(Watchlist.user_id))
            .join(WatchlistItem, WatchlistItem.watchlist_id == Watchlist.id)
            .where(
                WatchlistItem.company_id == company.id,
                Watchlist.user_id.is_not(None),
            )
        )
    ).scalars().all()

    alerts_created = 0
    for user_id in watcher_ids:
        for filing in new_filings:
            db.add(
                UserAlert(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    type="new_filing",
                    title=(
                        f"New {filing['form_type']} for {company.name}"
                    ),
                    message=(
                        f"Accession {filing['accession_number']} was filed "
                        f"{filing['filing_date'] or 'recently'}. Open the company "
                        "page to review it."
                    ),
                    related_id=company.id,
                    related_type="company",
                )
            )
            alerts_created += 1

    if tracker is None:
        tracker = FilingTracker(id=uuid.uuid4(), company_id=company.id)
        db.add(tracker)
    tracker.last_accession_number = latest_accession
    tracker.last_form_type = forms[0] if forms else None
    tracker.last_filing_date = _parse_date(filing_dates[0] if filing_dates else None)
    tracker.last_check_at = datetime.now(timezone.utc)

    if alerts_created:
        await db.commit()

    logger.info(
        "Filing check for %s: %d new filing(s), %d alert(s)",
        company.name,
        len(new_filings),
        alerts_created,
    )
    return {
        "company_id": str(company_id),
        "status": "new_filings",
        "new_filings": len(new_filings),
        "alerts_created": alerts_created,
        "latest_accession": latest_accession,
    }
