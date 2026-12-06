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
from sec_ingestion.edgar_client import EdgarAPIError

from database import get_sync_db
from sqlalchemy import select, and_, or_, func

logger = logging.getLogger(__name__)

# Maximum concurrent EDGAR requests (respect SEC rate limits)
_MAX_CONCURRENCY = 10


# ---------------------------------------------------------------------------
# Helper — run async EDGAR client calls from sync context
# ---------------------------------------------------------------------------

def _run_async(coro):
    """Execute an awaitable in a fresh event loop and return its result."""
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Helper: fetch all filings for a company from EDGAR submissions JSON
# ---------------------------------------------------------------------------

async def _fetch_company_filings_from_edgar(cik: str) -> list[dict[str, Any]]:
    """Fetch the full filing list for a company from EDGAR submissions.

    Returns a list of dicts with keys: accession_number, form_type,
    filing_date, document_url, description.
    """
    filings: list[dict[str, Any]] = []
    padded_cik = cik.strip().lstrip("0").zfill(10)

    async with EdgarClient() as client:
        try:
            submissions = await client.get_submissions(cik)
            recent = submissions.get("filings", {}).get("recent", {})
            accession_numbers = recent.get("accessionNumber", [])
            filing_dates = recent.get("filingDate", [])
            forms = recent.get("form", [])
            primary_documents = recent.get("primaryDocument", [])

            for acc, fdate, frm, doc in zip(
                accession_numbers, filing_dates, forms, primary_documents
            ):
                accession_nodash = acc.replace("-", "")
                doc_url = (
                    f"https://www.sec.gov/Archives/edgar/data/{cik.strip()}/{acc_nodash}/"
                    + doc
                )

                filings.append(
                    {
                        "accession_number": acc,
                        "form_type": frm,
                        "filing_date": fdate,
                        "document_url": doc_url,
                        "description": "",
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

    filings.sort(key=lambda f: f.get("filing_date", ""), reverse=True)
    return filings


# ---------------------------------------------------------------------------
# Helper: check a single company for new filings (async)
# ---------------------------------------------------------------------------

async def _check_company_filings_async(
    company_id: str, cik: str | None, last_accession: str | None
) -> list[dict[str, Any]]:
    """Async version: check if a company has new SEC filings since last_accession_number."""
    new_filings: list[dict[str, Any]] = []

    if not cik:
        logger.debug("No CIK available for company %s, skipping EDGAR check", company_id)
        return new_filings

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

    # EDGAR submissions are newest-first by filing_date.
    if last_accession and current_filings[0]["accession_number"] == last_accession:
        return new_filings  # no new filings since last check

    # Determine new accession numbers
    new_accessions: set = set()
    if last_accession:
        for f in current_filings:
            if f["accession_number"] == last_accession:
                break
            new_accessions.add(f["accession_number"])
        if last_accession not in (f["accession_number"] for f in current_filings):
            new_accessions = set(f["accession_number"] for f in current_filings)
    else:
        new_accessions = set(f["accession_number"] for f in current_filings)

    for f in current_filings:
        if f["accession_number"] in new_accessions:
            new_filings.append(f)

    return new_filings


def _check_company_filings(
    company_id: str, cik: str | None, last_accession: str | None
) -> list[dict[str, Any]]:
    """Sync wrapper: run the async checker via asyncio.run()."""
    return _run_async(_check_company_filings_async(company_id, cik, last_accession))


# ---------------------------------------------------------------------------
# Redis pub/sub helper for alert broadcasting
# ---------------------------------------------------------------------------

async def _publish_alert_redis(alert_data: dict, redis_url: str):
    """Publish an alert to Redis channel for real-time frontend consumption."""
    import redis

    try:
        r = redis.from_url(redis_url, decode_responses=True)
        channel = "theta:alerts"
        await r.publish(channel, json.dumps(alert_data))
        await r.aclose()
    except Exception as exc:
        logger.warning("Failed to publish alert via Redis: %s", exc)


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
    3. Queries SEC EDGAR for current filings
    4. If new filings are found, creates user_alerts entries
    5. Updates filing_trackers with the latest accession numbers
    6. Publishes alert via Redis pub/sub for frontend real-time display
    """
    logger.info("Starting filing check for user %s", user_id)

    from redis import Redis  # lazy import

    redis_client = Redis.from_url(settings.REDIS_URL, decode_responses=True) if settings.REDIS_URL else None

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

                # CIK lookup from the companies table
                company_query = select("companies").where("companies.c.id" == company_id)
                company_result = db.execute(company_query)
                db_company = company_result.fetchone()

                if db_company is None:
                    logger.warning("Company %s not found in companies table", company_id)
                    continue

                cik = db_company.cik

                # Check for new filings (sync wrapper around async EDGAR calls)
                new_filings = _check_company_filings(company_id, cik, last_accession)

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
                        now_dt = datetime.now()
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

                        # Publish via Redis pub/sub for real-time frontend
                        if redis_client:
                            alert_payload = {
                                "alert_id": alert_id,
                                "user_id": user_id,
                                "type": "new_filing",
                                "title": f"New {filing['form_type']} filing for {company_id}",
                                "message": f"Company {company_id} has a new "
                                f"{filing['form_type']} filing with accession number "
                                f"{filing['accession_number']} filed on {filing['filing_date']}.",
                                "created_at": now_dt.isoformat(),
                                "is_read": False,
                            }
                            try:
                                asyncio.create_task(
                                    _publish_alert_redis(alert_payload, settings.REDIS_URL or "")
                                )
                            except Exception:
                                pass  # Redis not critical; alert still stored in DB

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
    return {"user_id": user_id, "status": "completed"}