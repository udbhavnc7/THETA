"""
Celery tasks for SEC EDGAR data ingestion.

Requirements
------------
6.1  On company resolution, background job retrieves submission history,
     filing metadata, and XBRL company facts.
6.5  XBRL extension taxonomy tags are stored as-is in ``xbrl_tag`` alongside
     any standard taxonomy mapping.
6.6  ``retrieval_timestamp`` is recorded as ``datetime.utcnow()`` on every
     ingested record.

Design
------
Tasks are synchronous (Celery workers run in ordinary Python threads).
Database access uses the synchronous SQLAlchemy session from ``database.py``.
EDGAR API calls use ``asyncio.run()`` to execute the async ``EdgarClient``
methods from within a sync context.

Retry strategy: exponential backoff via ``self.retry(countdown=2**retries)``,
giving delays of 1 s → 2 s → 4 s for retries 0, 1, 2 (Requirement 6.3 /
Requirement 18.3).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, date, timedelta, timezone
from typing import Any

from celery import Task

from celery_app import celery_app
from database import get_sync_db
from companies.models import Company, Security
from filings.models import Filing, FilingSection
from financial_data.models import FinancialFact
from sec_ingestion.edgar_client import EdgarAPIError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Filing form types tracked by the Filing Explorer (Requirement 5.2).
_TRACKED_FORM_TYPES = {
    "10-K", "10-K/A",
    "10-Q", "10-Q/A",
    "8-K",  "8-K/A",
    "20-F", "20-F/A",
}

# Eagerly parsed filings per ingest.  Older filings are fetched on demand by
# the Filing Explorer, so ingesting a company with decades of history does not
# flood the queue with hundreds of EDGAR downloads.
_AUTO_PARSE_LIMIT = 12
_HISTORICAL_PARSE_CUTOFF_DAYS = 365 * 3

# Only narrative reports contain useful sections.  Routine ownership forms
# (Form 4, Form 144, …) otherwise filled the parse queue and produced no
# evidence for the research agents.
_SECTION_FORM_TYPES = {
    "10-K", "10-K/A",
    "10-Q", "10-Q/A",
    "20-F", "20-F/A",
    "8-K", "8-K/A",
}

# Quotas keep the newest annual/quarterly reports from being crowded out by a
# burst of 8-K current reports.
_PARSE_FORM_QUOTAS = (
    ("10-K", 2),
    ("10-Q", 3),
    ("20-F", 2),
    ("8-K", 2),
)


def _select_filings_for_parsing(
    filings: list[Filing], limit: int = _AUTO_PARSE_LIMIT
) -> list[Filing]:
    """Pick the most informative recent filings for eager section parsing."""
    selected: list[Filing] = []
    for prefix, quota in _PARSE_FORM_QUOTAS:
        count = 0
        for filing in filings:
            form_type = (filing.form_type or "").upper()
            if not form_type.startswith(prefix):
                continue
            if filing not in selected:
                selected.append(filing)
                count += 1
            if count >= quota:
                break

    for filing in filings:
        if len(selected) >= limit:
            break
        if filing not in selected:
            selected.append(filing)
    return selected[:limit]


# ---------------------------------------------------------------------------
# Helper — run async EDGAR client calls from sync context
# ---------------------------------------------------------------------------


def _run_async(coro):  # type: ignore[no-untyped-def]
    """Execute an awaitable in a fresh event loop and return its result."""
    return asyncio.run(coro)


def _record_ingestion_failure(company_id: str, error: BaseException) -> None:
    """Persist a failed ingestion in a fresh session (the task's rolled back)."""
    try:
        with get_sync_db() as db:
            company = (
                db.query(Company)
                .filter(Company.id == uuid.UUID(str(company_id)))
                .first()
            )
            if company is None:
                return
            company.ingestion_status = "failed"
            company.ingestion_error = f"{type(error).__name__}: {error}"[:2_000]
    except Exception:  # noqa: BLE001 - diagnostics must not mask the real error
        logger.exception("Could not record ingestion failure for %s", company_id)


# ---------------------------------------------------------------------------
# Task 1: ingest_company
# ---------------------------------------------------------------------------


@celery_app.task(bind=True, max_retries=3, name="sec_ingestion.tasks.ingest_company")
def ingest_company(self: Task, company_id: str) -> dict:
    """
    Ingest all EDGAR data for a company that has already been persisted.

    Steps
    -----
    1. Load the company row (raises if not found).
    2. Fetch the submissions JSON → update company profile fields that may
       have been absent at search time (sector, industry, hq, exchange) and
       persist all filing metadata rows to the ``filings`` table.
    3. Fetch the XBRL company facts JSON → persist all ``financial_facts``
       rows, preserving extension taxonomy tags as-is (Requirement 6.5).
    4. For each filing that is newly ingested (``ingested_at`` is NULL before
       this run), enqueue a ``parse_filing_sections`` subtask.

    Parameters
    ----------
    company_id:
        UUID string of the company row in the ``companies`` table.

    Returns
    -------
    dict
        ``{"company_id": ..., "filings_ingested": N, "facts_ingested": N}``
    """
    logger.info("ingest_company started for company_id=%s", company_id)

    try:
        from sec_ingestion.edgar_client import EdgarClient

        with get_sync_db() as db:
            # ----------------------------------------------------------------
            # 1. Load the company row.
            # ----------------------------------------------------------------
            company = db.query(Company).filter(Company.id == uuid.UUID(company_id)).first()
            if company is None:
                raise ValueError(f"Company {company_id!r} not found in database.")

            company.ingestion_status = "running"
            company.ingestion_error = None
            # Commit early so the UI can see the running state while EDGAR
            # data is downloaded.
            db.commit()

            cik: str = company.cik
            logger.info("Fetching EDGAR data for CIK=%s (company_id=%s)", cik, company_id)

            # ----------------------------------------------------------------
            # 2. Fetch submissions JSON.
            # ----------------------------------------------------------------
            async def _fetch_submissions() -> dict:
                async with EdgarClient() as client:
                    return await client.get_submissions(cik)

            submissions: dict[str, Any] = _run_async(_fetch_submissions())

            # Update company profile fields from submissions metadata.
            _update_company_from_submissions(db, company, submissions)

            # Persist / update all filing metadata rows.
            filings_ingested = _persist_filings(db, company, submissions)

            # ----------------------------------------------------------------
            # 3. Fetch XBRL company facts.
            # ----------------------------------------------------------------
            async def _fetch_facts() -> dict:
                async with EdgarClient() as client:
                    return await client.get_company_facts(cik)

            facts_data: dict[str, Any] = _run_async(_fetch_facts())
            facts_ingested = _persist_financial_facts(db, company, facts_data)

            # ----------------------------------------------------------------
            # 4. Enqueue section parsing for newly ingested filings.
            # ----------------------------------------------------------------
            new_filings = (
                db.query(Filing)
                .filter(
                    Filing.company_id == company.id,
                    Filing.ingested_at.is_(None),
                    Filing.form_type.in_(_SECTION_FORM_TYPES),
                    Filing.filing_date
                    >= date.today() - timedelta(days=_HISTORICAL_PARSE_CUTOFF_DAYS),
                )
                .order_by(Filing.filing_date.desc())
                .limit(_AUTO_PARSE_LIMIT * 6)
                .all()
            )
            new_filings = _select_filings_for_parsing(new_filings)
            for filing in new_filings:
                # Mark as ingested before dispatching to avoid double-dispatch
                # if the worker is interrupted after enqueuing.
                filing.ingested_at = datetime.utcnow()

            db.flush()

            for filing in new_filings:
                parse_filing_sections.delay(str(filing.id))
                logger.debug("Enqueued parse_filing_sections for filing_id=%s", filing.id)

            company.ingestion_status = "completed"
            company.ingestion_error = None
            company.last_ingested_at = datetime.utcnow()

        logger.info(
            "ingest_company done: company_id=%s filings=%d facts=%d",
            company_id,
            filings_ingested,
            facts_ingested,
        )
        return {
            "company_id": company_id,
            "filings_ingested": filings_ingested,
            "facts_ingested": facts_ingested,
        }

    except (ValueError, KeyError) as exc:
        # Non-retryable application errors — log and fail immediately.
        logger.error("ingest_company non-retryable error for %s: %s", company_id, exc)
        _record_ingestion_failure(company_id, exc)
        raise

    except Exception as exc:
        logger.warning(
            "ingest_company transient error (attempt %d/4) for %s: %s",
            self.request.retries + 1,
            company_id,
            exc,
        )
        _record_ingestion_failure(company_id, exc)
        raise self.retry(exc=exc, countdown=2 ** self.request.retries)


# ---------------------------------------------------------------------------
# Task 2: parse_filing_sections
# ---------------------------------------------------------------------------


@celery_app.task(
    bind=True, max_retries=3, name="sec_ingestion.tasks.parse_filing_sections"
)
def parse_filing_sections(self: Task, filing_id: str, force: bool = False) -> dict:
    """
    Download the primary document for a filing and parse its sections.

    The parsed sections (MD&A, Risk Factors, etc.) are written to the
    ``filing_sections`` table.  Existing sections for this filing are
    deleted and replaced so that re-ingestion produces a clean slate.

    Parameters
    ----------
    filing_id:
        UUID string of the filing row in the ``filings`` table.
    force:
        Parse even when the filing is older than the historical cutoff.

    Returns
    -------
    dict
        ``{"filing_id": ..., "sections_parsed": N}``
    """
    logger.info("parse_filing_sections started for filing_id=%s", filing_id)

    try:
        # Import here to avoid circular imports at module level.
        from filings.section_parser import parse_filing_document
        from sec_ingestion.edgar_client import EdgarClient

        with get_sync_db() as db:
            filing = db.query(Filing).filter(Filing.id == uuid.UUID(filing_id)).first()
            if filing is None:
                raise ValueError(f"Filing {filing_id!r} not found in database.")

            cutoff = date.today() - timedelta(days=_HISTORICAL_PARSE_CUTOFF_DAYS)
            if not force and filing.filing_date is not None and filing.filing_date < cutoff:
                logger.info(
                    "Skipping historical filing_id=%s filed %s",
                    filing_id,
                    filing.filing_date,
                )
                return {
                    "filing_id": filing_id,
                    "sections_parsed": 0,
                    "skipped": "historical",
                }

            if not filing.document_url:
                logger.warning(
                    "No document_url for filing_id=%s; skipping section parse.",
                    filing_id,
                )
                return {"filing_id": filing_id, "sections_parsed": 0}

            form_type = (filing.form_type or "").upper()
            if not force and form_type not in _SECTION_FORM_TYPES:
                logger.info(
                    "Skipping filing_id=%s form %s — not a narrative report",
                    filing_id,
                    form_type or "unknown",
                )
                return {
                    "filing_id": filing_id,
                    "sections_parsed": 0,
                    "skipped": "not_a_report",
                }

            # Fetch the raw filing document.
            async def _fetch_doc() -> str:
                async with EdgarClient() as client:
                    return await client.get_filing_document(filing.document_url)

            raw_text: str = _run_async(_fetch_doc())

            # Parse sections.  The parser returns ParsedSection objects (in
            # older revisions the tasks code incorrectly assumed a mapping,
            # which made every parse attempt fail).
            sections = parse_filing_document(raw_text, form_type)

            # Remove any previously parsed sections for a clean re-ingest.
            db.query(FilingSection).filter(FilingSection.filing_id == filing.id).delete()

            retrieval_ts = datetime.utcnow()
            for section in sections:
                text = section.text or ""
                db.add(
                    FilingSection(
                        filing_id=filing.id,
                        section_name=section.section_name,
                        section_text=text,
                        word_count=section.word_count or len(text.split()),
                    )
                )

            # Update retrieval timestamp on the filing row (Requirement 6.6).
            filing.retrieval_timestamp = retrieval_ts

        sections_count = len(sections)
        logger.info(
            "parse_filing_sections done: filing_id=%s sections=%d",
            filing_id,
            sections_count,
        )
        return {"filing_id": filing_id, "sections_parsed": sections_count}

    except ImportError as exc:
        # section_parser is implemented in task 1.11; log and return gracefully
        # so the worker does not fail noisily before that task is complete.
        logger.warning(
            "parse_filing_sections skipped for %s — section_parser not yet "
            "available: %s",
            filing_id,
            exc,
        )
        return {"filing_id": filing_id, "sections_parsed": 0}

    except ValueError as exc:
        logger.error(
            "parse_filing_sections non-retryable error for %s: %s", filing_id, exc
        )
        raise

    except Exception as exc:
        logger.warning(
            "parse_filing_sections transient error (attempt %d/4) for %s: %s",
            self.request.retries + 1,
            filing_id,
            exc,
        )
        raise self.retry(exc=exc, countdown=2 ** self.request.retries)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _update_company_from_submissions(
    db, company: Company, submissions: dict[str, Any]
) -> None:
    """
    Update ``Company`` profile fields from EDGAR submissions JSON.

    Only overwrites fields that are currently NULL so that manually curated
    data is not discarded.
    """
    # EDGAR submissions JSON top-level keys of interest:
    # name, sic, sicDescription, stateOfIncorporation, addresses, tickers, exchanges

    if company.name is None or company.name == "":
        company.name = submissions.get("name", company.name) or company.name

    if company.sector is None:
        company.sector = submissions.get("sicDescription") or None

    if company.industry is None:
        # SIC code as a text fallback for industry when sicDescription missing.
        sic = submissions.get("sic")
        company.industry = str(sic) if sic and company.industry is None else company.industry

    if company.hq is None:
        addresses = submissions.get("addresses", {})
        biz = addresses.get("business", {})
        city = biz.get("city", "")
        state = biz.get("stateOrCountryDescription", biz.get("stateOrCountry", ""))
        if city or state:
            company.hq = f"{city}, {state}".strip(", ")

    if company.exchange is None:
        exchanges: list = submissions.get("exchanges", [])
        if exchanges:
            company.exchange = exchanges[0] if isinstance(exchanges[0], str) else str(exchanges[0])

    company.updated_at = datetime.utcnow()


def _persist_filings(
    db, company: Company, submissions: dict[str, Any]
) -> int:
    """
    Upsert filing metadata rows from the EDGAR submissions JSON.

    Returns the count of rows inserted or updated.
    """
    retrieval_ts = datetime.utcnow()
    filings_data = submissions.get("filings", {})
    recent = filings_data.get("recent", {})

    accessions: list[str] = recent.get("accessionNumber", [])
    form_types: list[str] = recent.get("form", [])
    filing_dates: list[str] = recent.get("filingDate", [])
    report_dates: list[str] = recent.get("reportDate", [])
    primary_docs: list[str] = recent.get("primaryDocument", [])

    # Load existing rows once instead of issuing a SELECT per filing.
    existing_by_accession = {
        row.accession_number: row
        for row in db.query(Filing).filter(Filing.company_id == company.id).all()
    }

    count = 0
    for i, accession_raw in enumerate(accessions):
        # Normalise to dashed format, e.g. "0001234567-23-000001"
        accession = _format_accession(accession_raw)
        form_type = form_types[i] if i < len(form_types) else ""
        filing_date_str = filing_dates[i] if i < len(filing_dates) else None
        report_date_str = report_dates[i] if i < len(report_dates) else None
        primary_doc = primary_docs[i] if i < len(primary_docs) else ""

        filing_date = _parse_date(filing_date_str)
        if filing_date is None:
            continue  # skip records with no date

        period_of_report = _parse_date(report_date_str)

        # Build the primary document URL.
        accession_nodash = accession.replace("-", "")
        cik_str = company.cik.lstrip("0") or "0"
        document_url: str | None = None
        if primary_doc:
            document_url = (
                f"https://www.sec.gov/Archives/edgar/data"
                f"/{cik_str}/{accession_nodash}/{primary_doc}"
            )

        existing = existing_by_accession.get(accession)
        if existing is None:
            filing = Filing(
                company_id=company.id,
                accession_number=accession,
                form_type=form_type,
                filing_date=filing_date,
                period_of_report=period_of_report,
                document_url=document_url,
                retrieval_timestamp=retrieval_ts,
                # ingested_at left NULL until parse_filing_sections runs
            )
            db.add(filing)
            existing_by_accession[accession] = filing
            count += 1
        else:
            # Refresh retrieval timestamp and fill missing fields (Req 6.6).
            existing.retrieval_timestamp = retrieval_ts
            if existing.document_url is None and document_url:
                existing.document_url = document_url
            if existing.period_of_report is None and period_of_report:
                existing.period_of_report = period_of_report

    return count


def _persist_financial_facts(
    db, company: Company, facts_data: dict[str, Any]
) -> int:
    """
    Insert new ``FinancialFact`` rows from the EDGAR XBRL company facts JSON.

    Extension taxonomy tags are stored verbatim in ``xbrl_tag`` alongside
    the standard ``metric_name`` mapping (Requirement 6.5).

    Duplicate facts (same company + xbrl_tag + period_start + period_end +
    unit + value) are silently skipped to keep the operation idempotent.

    Returns the count of newly inserted rows.
    """
    retrieval_ts = datetime.now(timezone.utc)
    count = 0

    # EDGAR company facts JSON structure:
    # {
    #   "cik": 320193,
    #   "entityName": "Apple Inc.",
    #   "facts": {
    #     "us-gaap": { "Revenues": { "label": "...", "units": { "USD": [ {...} ] } } },
    #     "dei":    { ... },
    #     "<custom-ns>": { ... }   ← extension tags (Req 6.5)
    #   }
    # }

    facts_by_ns: dict[str, dict] = facts_data.get("facts", {})

    # Idempotency without one SELECT per fact: load the existing keys once.
    # Large issuers have 100k+ fact entries, so per-row queries dominated
    # ingestion time (minutes per company).
    existing: set[tuple] = set(
        db.query(
            FinancialFact.xbrl_tag,
            FinancialFact.period_start,
            FinancialFact.period_end,
            FinancialFact.unit,
        )
        .filter(FinancialFact.company_id == company.id)
        .all()
    )

    pending: list[dict[str, Any]] = []

    def _flush_pending() -> None:
        nonlocal count
        if not pending:
            return
        db.bulk_insert_mappings(FinancialFact, pending)
        db.flush()
        count += len(pending)
        pending.clear()

    for taxonomy_ns, concepts in facts_by_ns.items():
        if not isinstance(concepts, dict):
            continue
        for concept_name, concept_data in concepts.items():
            if not isinstance(concept_data, dict):
                continue

            # The raw XBRL tag includes the namespace, e.g. "us-gaap/Revenues"
            # or the extension namespace for custom tags (Requirement 6.5).
            xbrl_tag = f"{taxonomy_ns}/{concept_name}"
            metric_name = concept_name  # human-readable label fallback

            units_map: dict[str, list] = concept_data.get("units", {})
            for unit_str, unit_entries in units_map.items():
                if not isinstance(unit_entries, list):
                    continue
                for entry in unit_entries:
                    if not isinstance(entry, dict):
                        continue

                    val = entry.get("val")
                    if val is None:
                        continue

                    start_str = entry.get("start")
                    end_str = entry.get("end")

                    period_start = _parse_date(start_str)
                    period_end = _parse_date(end_str)

                    if period_end is None:
                        # Instant-type facts use "end" only; skip if still missing.
                        continue

                    # For instant facts (no start), use period_end as period_start.
                    if period_start is None:
                        period_start = period_end

                    key = (xbrl_tag, period_start, period_end, unit_str)
                    if key in existing:
                        continue
                    existing.add(key)

                    fiscal_year: int | None = entry.get("fy")
                    fiscal_quarter: int | None = entry.get("fp")
                    if isinstance(fiscal_quarter, str):
                        # EDGAR uses "Q1"–"Q4" or "FY" for fiscal period
                        fp_map = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4, "FY": None}
                        fiscal_quarter = fp_map.get(fiscal_quarter, None)

                    # ``filed`` is the EDGAR acceptance timestamp.
                    filed_str: str | None = entry.get("filed")
                    publication_ts: datetime | None = None
                    if filed_str:
                        try:
                            publication_ts = datetime.fromisoformat(filed_str)
                        except (ValueError, TypeError):
                            publication_ts = None

                    pending.append(
                        {
                            "company_id": company.id,
                            "metric_name": metric_name,
                            "xbrl_tag": xbrl_tag,  # original tag, may be extension (Req 6.5)
                            "value": val,
                            "unit": unit_str,
                            "period_start": period_start,
                            "period_end": period_end,
                            "fiscal_year": fiscal_year,
                            "fiscal_quarter": fiscal_quarter,
                            "source_url": None,  # set when filing document URL is known
                            "publication_timestamp": publication_ts,
                            "retrieval_timestamp": retrieval_ts,  # Requirement 6.6
                        }
                    )

                    # Flush in chunks to keep the transaction manageable.
                    if len(pending) >= 1_000:
                        _flush_pending()

    _flush_pending()
    return count


# ---------------------------------------------------------------------------
# Date / accession number utilities
# ---------------------------------------------------------------------------


def _parse_date(date_str: str | None) -> date | None:
    """Parse an ISO-8601 date string (``YYYY-MM-DD``) into a ``date`` object."""
    if not date_str:
        return None
    try:
        return date.fromisoformat(date_str[:10])
    except (ValueError, TypeError):
        return None


def _format_accession(raw: str) -> str:
    """
    Normalise an EDGAR accession number to dashed format.

    EDGAR may return ``"0001234567-23-000001"`` (already dashed) or
    ``"000123456723000001"`` (dash-free).  Both are accepted; the
    canonical dashed form is returned.
    """
    nodash = raw.replace("-", "").strip()
    if len(nodash) == 18:
        return f"{nodash[:10]}-{nodash[10:12]}-{nodash[12:]}"
    return raw.strip()
