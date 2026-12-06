"""Phase 5 — Continuous Monitoring Celery tasks.

Background workers that:
- Periodically check SEC filings for watched companies
- Detect new filings and generate user alerts
- Update filing trackers for future comparisons
- Dispatch alerts via Redis pub/sub for real-time frontend notification
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta

from celery import shared_task

from config import settings
from sec_ingestion.edgar_client import EdgarClient, EdgarAPIError

from database import get_sync_db
from sqlalchemy import select, and_, or_, func

logger = logging.getLogger(__name__)

# Maximum concurrent EDGAR requests (respect SEC rate limits)
_MAX_CONCURRENCY = 10


# ---------------------------------------------------------------------------
# Helper: fetch all filings for a company from EDGAR submissions JSON
# ---------------------------------------------------------------------------

async def _fetch_company_filings_from_edgar(cik: str) -> list[dict[str, str]]:
    """Fetch the full filing list for a company from EDGAR submissions.

    Returns a list of dicts with keys: accession_number, form_type,
    filing_date, document_url, description.
    """
    async filings: list[dict[str, str]] = []
    padded_cik = cik.strip().lstrip("0").zfill(10)

    async with EdgarClient() as client:
        try:
            submissions = await client.get_submissions(cik)
            # submissions.json has: { "filings": { "recent": { "accessionNumber": [...], "filingDate": [...], "form": [...], "primaryDocument": [...] } } }
            recent = submissions.get("filings", {}).get("recent", {})
            accession_numbers = recent.get("accessionNumber", [])
            filing_dates = recent.get("filingDate", [])
            forms = recent.get("form", [])
            primary_documents = recent.get("primaryDocument", [])

            # zip all lists together (they should be the same length)
            for acc, fdate, frm, doc in zip(
                accession_numbers, filing_dates, forms, primary_documents
            ):
                # Build document URL — SEC stores docs at Archives path
                accession_nodash = acc.replace("-", "")
                doc_url = f"{settings.EDGAR_BASE_ARCHIVES_PATH or 'https://www.sec.gov/Archives/edgar/data'}/{cik.strip()}/{acc}/" + doc

                filings.append(
                    {
                        "accession_number": acc,
                        "form_type": frm,
                        "filing_date": fdate,
                        "document_url": doc_url,
                        "description": "",  # will be populated if needed
                    }
                )
        except EdgarAPIError as exc:
            logger.warning(
                "EDGAR submissions fetch failed for CIK %s: %s", cik, exc
            )
        except Exception as exc:
            logger.warning(
                "Unexpected error fetching EDGAR submissions for CIK %s: %s", cik, exc
            )

    # Sort by filing_date descending so newest is first
    filings.sort(key=lambda f: f.get("filing_date", ""), reverse=True)
    return filings


# ---------------------------------------------------------------------------
# Helper: check a single company for new filings
# ---------------------------------------------------------------------------

async def _check_company_filings(company_id: str, cik: str | None, last_accession: str | None) -> list[dict[str, str]]:
    """Check if a company has new SEC filings since last_accession_number.

    Returns a list of new filing records (empty list if none or on error).
    """
    new_filings: list[dict[str, str]] = []

    if not cik:
        logger.debug("No CIK available for company %s, skipping EDGAR check", company_id)
        return new_filings

    # Fetch current filings from EDGAR
    try:
        current_filings = await _fetch_company_filings_from_edgar(cik)
    except Exception as exc:
        logger.error(
            "Failed to fetch EDGAR filings for company %s (CIK %s): %s",
            company_id,
            cik,
            exc,
        )
        return new_filings

    if not current_filings:
        return new_filings

    # The EDGAR submissions are already sorted newest-first by filing_date.
    # If last_accession matches the first entry, we're up to date.
    if last_accession and current_filings[0]["accession_number"] == last_accession:
        # No new filings since last check
        return new_filings

    # Determine which filings are new (accession numbers after last_accession)
    new_accessions: set[str] = set()
    if last_accession:
        for f in current_filings:
            if f["accession_number"] == last_accession:
                # Found the marker; everything after this point is new
                break
            new_accessions.add(f["accession_number"])
        # If we never found last_accession, ALL current filings are new
        if last_accession not in (f["accession_number"] for f in current_filings):
            new_accessions = set(f["accession_number"] for f in current_filings)
    else:
        # No previous tracker — all current filings are new
        new_accessions = set(f["accession_number"] for f in current_filings)

    # Build new filing records
    for f in current_filings:
        if f["accession_number"] in new_accessions:
            new_filings.append(f)

    return new_filings


# ---------------------------------------------------------------------------
# 5.1 Periodic filing detection task
# ---------------------------------------------------------------------------

@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={"max_retries": 3}, max_rate=60)
def check_watchlist_for_new_filings(self, user_id: str):
    """Phase 5 task: Check all watchlists for a user for new SEC filings.

    Runs on a crontab schedule (e.g., every 15 minutes).  The task:
    1. Fetches all watchlists and their companies for the user
    2. For each company, checks the filing_trackers table for the last
       known accession number
    3. Queries SEC EDGAR for current filings via get_submissions()
    4. If new filings are found, creates user_alerts entries
    5. Updates filing_trackers with the latest accession numbers
    """
    logger.info("Starting filing check for user %s", user_id)

    from database import AsyncSessionLocal

    # Use sync session since we're in a Celery task
    with get_sync_db() as db:
        # Fetch watchlists for this user
        try:
            uuid_user = uuid.UUID(user_id)
        except ValueError:
            logger.error("Invalid user_id format: %s", user_id)
            return

        wl_query = select("watchlists").where("watchlists.c.user_id" == str(uuid_user))
        wl_result = db.execute(wl_query)
        watchlists = wl_result.fetchall()

        for wl in watchlists:
            wl_dict = dict(wl._mapping) if hasattr(wl, "_mapping") else dict(wl)
            wl_id = wl_dict.get("id")

            # Fetch items for this watchlist
            items_query = select("watchlist_items").where(
                "watchlist_items.c.watchlist_id" == str(wl_id)
            )
            items_result = db.execute(items_query)
            companies = items_result.fetchall()

            for company in companies:
                company_dict = dict(company._mapping) if hasattr(company, "_mapping") else dict(company)
                company_id = company_dict.get("company_id")

                # Get current filing tracker for this company
                tk_query = select("filing_trackers").where(
                    "filing_trackers.c.company_id" == company_id
                )
                tk_result = db.execute(tk_query)
                tracker = tk_result.fetchone()

                last_accession = tracker.last_accession_number if tracker else None

                # CIK lookup: we need the CIK for this company.
                # Look it up from the companies table.
                company_query = select("companies").where("companies.c.id" == company_id)
                company_result = db.execute(company_query)
                db_company = company_result.fetchone()

                if db_company is None:
                    logger.warning("Company %s not found in companies table", company_id)
                    continue

                cik = db_company.cik

                # Check for new filings
                new_filings = await _check_company_filings(company_id, cik, last_accession)

                if new_filings:
                    logger.info(
                        "Found %d new filings for company %s (CIK %s)",
                        len(new_filings),
                        company_id,
                        cik,
                    )

                    # Update filing tracker with the newest accession number
                    newest_accession = new_filings[0]["accession_number"]
                    newest_form = new_filings[0]["form_type"]
                    newest_date = new_filings[0]["filing_date"]

                    if tracker:
                        db.execute(
                            """
                            UPDATE filing_trackers
                            SET last_accession_number = :acc,
                                last_form_type = :form,
                                last_filing_date = :date,
                                last_ingested_at = now(),
                                last_check_at = now()
                            WHERE company_id = :cid
                            """,
                            {
                                "acc": newest_accession,
                                "form": newest_form,
                                "date": newest_date,
                                "cid": company_id,
                            },
                        )
                    else:
                        db.execute(
                            """
                            INSERT INTO filing_trackers
                            (id, company_id, last_accession_number, last_form_type,
                             last_filing_date, last_ingested_at, last_check_at)
                            VALUES (:id, :cid, :acc, :form, :date, now(), now())
                            """,
                            {
                                "id": str(uuid.uuid4()),
                                "cid": company_id,
                                "acc": newest_accession,
                                "form": newest_form,
                                "date": newest_date,
                            },
                        )

                    # Create user alerts for each new filing
                    for filing in new_filings:
                        alert_id = str(uuid.uuid4())
                        db.execute(
                            """
                            INSERT INTO user_alerts
                            (id, user_id, type, title, message, related_id, related_type, is_read, created_at)
                            VALUES (:id, :uid, 'new_filing', :title, :msg, :rid, 'research_analysis', false, now())
                            """,
                            {
                                "id": alert_id,
                                "uid": user_id,
                                "title": f"New {filing['form_type']} filing for {company_id}",
                                "msg": f"Company {company_id} (CIK {cik}) has a new "
                                f"{filing['form_type']} filing with accession number "
                                f"{filing['accession_number']} filed on {filing['filing_date']}. "
                                "This may impact active research analyses and theses.",
                                "rid": None,
                            },
                        )

                    db.commit()
                    logger.info(
                        "Created %d alerts and updated tracker for company %s",
                        len(new_filings),
                        company_id,
                    )
                else:
                    # Update last_check_at even if no new filings
                    if tracker:
                        db.execute(
                            """
                            UPDATE filing_trackers
                            SET last_check_at = now()
                            WHERE company_id = :cid
                            """,
                            {"cid": company_id},
                        )
                        db.commit()

    logger.info("Filing check completed for user %s", user_id)
    return {"user_id": user_id, "watchlists_checked": len(watchlists) if 'watchlists' in dir() else 0}