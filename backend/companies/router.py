"""
FastAPI router for the ``/companies`` resource.

Currently implements:
  GET  /companies/search?q={query}
  POST /companies/resolve
  GET  /companies/{id}        — company profile (Req 2.1)
  GET  /companies/{id}/financials  — financial facts (Req 2.2)
  GET  /companies/{id}/calculations  — computed ratios (Req 4.1, 4.2)
  GET  /companies/{id}/filings  — filing list (Req 5.1, 5.2)
  GET  /filings/{id}/sections  — parsed sections (Req 5.3, 5.4)

Requirements satisfied
-------------------------
- 1.1  Queries SEC EDGAR's full-text search API; returns CIK, name, ticker, exchange.
- 1.2  Returns HTTP 200 with an empty list and explanatory message when no matches found.
- 1.3  On first select, persists CIK, ticker, exchange, and official name to the
       ``companies`` and ``securities`` tables.
- 1.4  Multi-match disambiguation is handled on the frontend; resolve accepts a
       single fully-identified company (CIK must be provided).
- 1.5  Normalises ticker symbols to uppercase before querying EDGAR.
- 2.1  Company profile endpoint with labeled placeholder for missing EDGAR fields.
- 2.2  Financial facts endpoint with full metadata.
- 2.3  Restatement detection surface via financial_facts.restated flag.
- 2.4  Financial ratios endpoint with formula ID, input fact references.
- 2.5  Filings listing with type, accession number, filing date, reporting period.
- 2.6  Filing sections endpoint with section name and text, supporting search.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_

from celery_app import celery_worker_count

from database import get_db
from companies.models import Company, Security
from financial_data.analysis import (
    build_annual_series,
    build_company_brief,
    serialise_series,
)
from financial_data.fact_selection import calculator_inputs
from financial_data.models import FinancialFact
from companies.service import get_or_create_company, get_primary_ticker
from filings.section_parser import parse_filing_document, parse_sections_from_text
from sec_ingestion.edgar_client import EdgarAPIError, EdgarClient

from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pydantic response models
# ---------------------------------------------------------------------------

class CompanyResponse(BaseModel):
    id: str
    cik: str
    name: str
    sector: str | None
    industry: str | None
    hq: str | None
    exchange: str | None
    ticker: str | None
    created_at: datetime
    ingestion_status: str = "pending"
    ingestion_error: str | None = None
    last_ingested_at: datetime | None = None


class ResolveCompanyRequest(BaseModel):
    """Payload for selecting a company from EDGAR search results."""

    cik: str = Field(..., min_length=1, description="SEC Central Index Key")
    name: str = Field(..., min_length=1, description="Official EDGAR entity name")
    ticker: str | None = Field(None, description="Primary ticker, if listed")
    exchange: str | None = Field(None, description="Primary exchange, if listed")


router = APIRouter(prefix="/companies", tags=["companies"])


# ---------------------------------------------------------------------------
# Helper: get company or 404
# ---------------------------------------------------------------------------

async def get_company_or_404(db: AsyncSession, company_id: uuid.UUID) -> Company:
    from sqlalchemy import select
    result = await db.execute(select(Company).where(Company.id == company_id))
    company = result.scalar_one_or_none()
    if company is None:
        raise HTTPException(status_code=404, detail=f"Company {company_id} not found")
    return company


# ---------------------------------------------------------------------------
# 1.1 Company search (must be declared before /{company_id})
# ---------------------------------------------------------------------------

@router.get(
    "/search",
    summary="Search SEC EDGAR for companies",
    description=(
        "Searches SEC EDGAR by company name or ticker and returns ranked "
        "candidates for disambiguation.  Exact ticker matches are surfaced "
        "first.  An empty result set is a normal HTTP 200 response with an "
        "explanatory message (Requirement 1.2)."
    ),
)
async def search_companies(
    q: str = Query(..., min_length=1, description="Company name or ticker"),
) -> dict[str, Any]:
    query = q.strip().upper()
    if not query:
        raise HTTPException(status_code=422, detail="Query must not be blank")

    try:
        async with EdgarClient() as client:
            hits = await client.search_companies(query)
    except EdgarAPIError as exc:
        logger.warning("EDGAR company search failed for %r: %s", query, exc)
        raise HTTPException(
            status_code=502,
            detail=f"EDGAR company search failed: {exc}",
        ) from exc
    except Exception as exc:  # noqa: BLE001 - network failures must not 500
        logger.exception("Unexpected EDGAR company search failure for %r", query)
        raise HTTPException(
            status_code=502,
            detail=f"EDGAR company search failed: {exc}",
        ) from exc

    results: list[dict[str, Any]] = []
    for hit in hits:
        tickers = [str(t).strip().upper() for t in (hit.get("tickers") or []) if str(t).strip()]
        exchanges = [str(e).strip() for e in (hit.get("exchanges") or []) if str(e).strip()]
        ticker = tickers[0] if tickers else None
        exchange = exchanges[0] if exchanges else None
        results.append(
            {
                "cik": str(hit.get("cik") or ""),
                "name": str(hit.get("entity_name") or ""),
                "ticker": ticker,
                "exchange": exchange,
                "tickers": tickers,
                "exchanges": exchanges,
                "is_exact_ticker_match": ticker is not None and ticker == query,
            }
        )

    # Stable sort by relevance: exact ticker, then name/ticker prefix, then
    # substring matches, preserving EDGAR order inside each group.
    query_upper = query.strip().upper()

    def _rank(item: dict[str, Any]) -> tuple[int, int]:
        name = (item["name"] or "").upper()
        tickers = [str(t).upper() for t in (item.get("tickers") or [])]
        if item["is_exact_ticker_match"]:
            group = 0
        elif name == query_upper:
            group = 1
        elif name.startswith(query_upper) or any(
            ticker.startswith(query_upper) for ticker in tickers
        ):
            group = 2
        elif query_upper in name or any(query_upper in t for t in tickers):
            group = 3
        else:
            group = 4
        return (group, len(name))

    results.sort(key=lambda item: _rank(item))

    return {
        "query": query,
        "total": len(results),
        "results": results,
        "message": (
            None
            if results
            else (
                f"No companies matched {query!r}. Try a different name or "
                "ticker symbol."
            )
        ),
    }


# ---------------------------------------------------------------------------
# 1.3 Company resolution (must be declared before /{company_id})
# ---------------------------------------------------------------------------

async def _company_has_sec_data(db: AsyncSession, company_id: uuid.UUID) -> bool:
    """Return True when the company already has ingested financial facts."""
    from sqlalchemy import func

    fact_count = (
        await db.execute(
            select(func.count(FinancialFact.id)).where(
                FinancialFact.company_id == company_id
            )
        )
    ).scalar_one()
    return int(fact_count) > 0


@router.post(
    "/resolve",
    response_model=CompanyResponse,
    summary="Persist a selected EDGAR company",
    description=(
        "Persists the CIK, official name, ticker, and exchange for a company "
        "the user selected from search results.  Resolution is idempotent: a "
        "second call with the same CIK returns the existing record and does "
        "not enqueue a duplicate ingestion job once SEC data is present.  If "
        "the company has no SEC data yet, ingestion is retried."
    ),
)
async def resolve_company(
    payload: ResolveCompanyRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> CompanyResponse:
    company, created = await get_or_create_company(
        db=db,
        cik=payload.cik,
        name=payload.name,
        ticker=payload.ticker,
        exchange=payload.exchange,
    )

    # An existing row may still be empty: it was created earlier while the
    # worker was unavailable, so re-selecting the stock must retry ingestion.
    has_facts = False
    if not created:
        has_facts = await _company_has_sec_data(db, company.id)

    if created or not has_facts:
        # Queue the work when a worker is actually consuming; otherwise fetch
        # EDGAR data in-process so the company is never left empty.
        company.ingestion_status = "queued"
        company.ingestion_error = None
        workers = await asyncio.to_thread(celery_worker_count, 1.0)
        enqueued = False
        if workers > 0:
            try:
                from sec_ingestion.tasks import ingest_company

                ingest_company.delay(str(company.id))
                enqueued = True
            except Exception as exc:  # noqa: BLE001 - broker outages must not fail resolve
                logger.warning(
                    "Company %s resolved but ingestion could not be enqueued: %s",
                    company.id,
                    exc,
                )
        if not enqueued:
            logger.info(
                "No Celery worker available; ingesting company %s inline",
                company.id,
            )
            background_tasks.add_task(_run_ingestion, str(company.id))
        await db.commit()

    primary_ticker = await get_primary_ticker(db, company.id)
    return CompanyResponse(
        id=str(company.id),
        cik=company.cik,
        name=company.name,
        sector=company.sector,
        industry=company.industry,
        hq=company.hq,
        exchange=company.exchange,
        ticker=primary_ticker,
        created_at=company.created_at,
        ingestion_status=company.ingestion_status,
        ingestion_error=company.ingestion_error,
        last_ingested_at=company.last_ingested_at,
    )


# ---------------------------------------------------------------------------
# 2.1b On-demand SEC ingestion
# ---------------------------------------------------------------------------


def _run_ingestion(company_id: str) -> dict[str, Any]:
    """Run EDGAR ingestion inline and return a diagnostic payload.

    Render's free tier only guarantees a web service, so a background worker
    can be absent even though the API is healthy.  ``Task.apply`` executes the
    task body eagerly with a proper request context, which keeps this path
    functionally identical to the queued worker path.
    """
    from sec_ingestion.tasks import ingest_company

    try:
        result = ingest_company.apply(args=[company_id])
        value = result.result
        if result.status == "FAILURE":
            return {
                "status": "error",
                "error": f"{type(value).__name__}: {value}",
                "traceback": (result.traceback or "")[-4_000:],
            }
        if not isinstance(value, dict):
            return {"status": "ok", "result": str(value)}
        return {"status": "ok", **value}
    except Exception as exc:  # noqa: BLE001 - background failures must not crash the API
        logger.exception("Inline ingestion failed for company %s", company_id)
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}


@router.post(
    "/{company_id}/ingest",
    status_code=202,
    summary="Ingest SEC filings and XBRL facts now",
    description=(
        "Fetches the company's EDGAR submissions and company facts and persists "
        "them in the background. Safe to call when the Celery worker is "
        "unavailable; existing facts are de-duplicated. Returns 409 when both "
        "filings and facts are already present. Pass ``wait=true`` to run "
        "ingestion inline and receive the diagnostic result. Pass ``force=true`` "
        "to re-ingest and schedule section parsing for newly prioritised filings."
    ),
)
async def ingest_company_now(
    company_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    wait: bool = Query(False, description="Run inline and return the result"),
    force: bool = Query(
        False,
        description="Re-run ingestion even when filings and facts already exist",
    ),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    from sqlalchemy import func

    from filings.models import Filing

    company = await get_company_or_404(db, company_id)
    fact_count = int(
        (
            await db.execute(
                select(func.count(FinancialFact.id)).where(
                    FinancialFact.company_id == company.id
                )
            )
        ).scalar_one()
    )
    filing_count = int(
        (
            await db.execute(
                select(func.count(Filing.id)).where(Filing.company_id == company.id)
            )
        ).scalar_one()
    )

    if fact_count > 0 and filing_count > 0 and not force:
        return {
            "company_id": str(company.id),
            "status": "already_ingested",
            "facts": fact_count,
            "filings": filing_count,
            "message": "SEC data is already present for this company.",
        }

    if wait:
        from starlette.concurrency import run_in_threadpool

        result = await run_in_threadpool(_run_ingestion, str(company.id))
        return {"company_id": str(company.id), **result}

    company.ingestion_status = "queued"
    company.ingestion_error = None
    await db.commit()
    background_tasks.add_task(_run_ingestion, str(company.id))
    return {
        "company_id": str(company.id),
        "status": "queued",
        "facts": fact_count,
        "filings": filing_count,
        "message": (
            "Ingestion started. EDGAR data usually appears within 30 seconds; "
            "refresh this page afterwards."
        ),
    }


# ---------------------------------------------------------------------------
# 2.1 Company profile endpoint
# ---------------------------------------------------------------------------

@router.get(
    "/{company_id}",
    response_model=CompanyResponse,
    summary="Get company profile by ID",
    description=(
        "Returns the company profile for the given company ID.  EDGAR fields "
        "that are absent are returned as None -- never fabricated.  The "
        "ticker field reflects the primary ticker from the ``securities`` "
        "table, or None when none is registered."
    ),
)
async def get_company_profile(
    company_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> CompanyResponse:
    """
    Return the company profile for *company_id*.

    Profile fields come from the ``companies`` table (populated on first select
    via the ``/resolve`` endpoint).  Missing fields are returned as ``None``
    rather than being fabricated.

    The primary ticker is fetched from the ``securities`` table via a JOIN.
    """
    company = await get_company_or_404(db, company_id)

    primary_ticker = await get_primary_ticker(db, company.id)

    return CompanyResponse(
        id=str(company.id),
        cik=company.cik,
        name=company.name,
        sector=company.sector,
        industry=company.industry,
        hq=company.hq,
        exchange=company.exchange,
        ticker=primary_ticker,
        created_at=company.created_at,
        ingestion_status=company.ingestion_status,
        ingestion_error=company.ingestion_error,
        last_ingested_at=company.last_ingested_at,
    )


# ---------------------------------------------------------------------------
# 2.2 Financial facts endpoint
# ---------------------------------------------------------------------------

@router.get(
    "/{company_id}/financials",
    summary="Get financial facts for a company",
    description=(
        "Returns financial facts with full metadata for the given company.  "
        "Supports annual / quarterly toggle via the period_type query "
        "parameter.  Each fact includes: metric name, XBRL tag, value, unit, "
        "reporting period start/end, fiscal year/quarter, accession number, "
        "and source URL."
    ),
)
async def get_company_financials(
    company_id: uuid.UUID,
    period_type: str = "annual",
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Return financial facts for *company_id*.

    Parameters
    ----------
    period_type:
        ``annual`` returns facts with ``fiscal_year`` set (duration facts);
        ``quarterly`` returns facts with a fiscal quarter (Q1--Q4).

    Returns
    -------
    A dict with ``facts`` (list) and ``total`` count.
    """
    from sqlalchemy import func

    # Build the base query
    query = select(FinancialFact).where(FinancialFact.company_id == company_id)

    # Filter by period type
    if period_type == "annual":
        query = query.where(FinancialFact.fiscal_year.is_not(None))
    elif period_type == "quarterly":
        query = query.where(FinancialFact.fiscal_quarter.is_not(None))

    # Execute and get total count
    count_result = await db.execute(query.with_only_columns(func.count()))
    total = count_result.scalar()

    query = query.order_by(FinancialFact.fiscal_year.desc(), FinancialFact.fiscal_quarter.desc())

    # Execute and fetch results
    result = await db.execute(query)
    facts = result.scalars().all()

    # Format facts for response
    facts_list = []
    for fact in facts:
        facts_list.append(
            {
                "metric_name": fact.metric_name,
                "xbrl_tag": fact.xbrl_tag,
                "value": float(fact.value) if fact.value is not None else None,
                "unit": fact.unit,
                "period_start": fact.period_start.isoformat() if fact.period_start else None,
                "period_end": fact.period_end.isoformat() if fact.period_end else None,
                "fiscal_year": fact.fiscal_year,
                "fiscal_quarter": fact.fiscal_quarter,
                "restated": fact.restated,
                "source_url": fact.source_url,
            }
        )

    return {"facts": facts_list, "total": total}


# ---------------------------------------------------------------------------
# 2.4 Financial calculations endpoint
# ---------------------------------------------------------------------------

@router.get(
    "/{company_id}/calculations",
    summary="Compute financial ratios for a company",
    description=(
        "Returns all 11 computed financial ratios for the given company.  "
        "Each result includes the formula ID, metric name, computed value (or "
        "null with an error code), unit, period dates, input fact references, "
        "and a formula description for UI tooltips / audit trail."
    ),
)
async def get_company_calculations(
    company_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Compute and return all 11 financial ratios for *company_id*.

    This endpoint queries the ``financial_facts`` table for the company's
    reported facts and passes them to the financial calculation engine.
    Missing inputs are handled gracefully (returns ``MISSING_INPUT`` error
    code); zero/negative denominators return ``DIV_ZERO``.
    """
    from financial_engine.calculator import compute_all

    # Fetch all financial facts for this company.  The shared selector picks
    # annual periods and the right XBRL tag for each concept.
    result = await db.execute(
        select(FinancialFact).where(FinancialFact.company_id == company_id)
    )
    facts_rows = result.scalars().all()

    if not facts_rows:
        raise HTTPException(
            status_code=404,
            detail=f"No financial facts found for company {company_id}. "
            "Run ingestion first.",
        )

    results = compute_all(calculator_inputs(facts_rows))

    # Format results for response
    results_list = []
    for r in results:
        results_list.append(
            {
                "formula_id": r.formula_id,
                "metric_name": r.metric_name,
                "result": float(r.result) if r.result is not None else None,
                "unit": r.unit,
                "period_start": r.period_start.isoformat() if r.period_start else None,
                "period_end": r.period_end.isoformat() if r.period_end else None,
                "error_code": r.error_code,
                "formula_description": r.formula_description,
                "inputs_used": r.inputs_used,
                "input_fact_ids": r.input_fact_ids,
            }
        )

    return {"calculations": results_list, "total": len(results_list)}


# ---------------------------------------------------------------------------
# 2.4b Fundamentals + deterministic brief
# ---------------------------------------------------------------------------


@router.get(
    "/{company_id}/fundamentals",
    summary="Annual fundamentals, selected ratios and a deterministic brief",
    description=(
        "Returns a clean annual time series (revenue, margins, cash flow, "
        "balance sheet), the 11 deterministic ratios, and a plain-language "
        "brief. Every statement is derived from reported SEC facts; missing "
        "values are exposed instead of estimated."
    ),
)
async def get_company_fundamentals(
    company_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    from sqlalchemy import func

    from financial_engine.calculator import compute_all
    from filings.models import Filing

    company = await get_company_or_404(db, company_id)
    primary_ticker = await get_primary_ticker(db, company.id)

    facts = (
        await db.execute(
            select(FinancialFact)
            .where(FinancialFact.company_id == company.id)
            .order_by(
                FinancialFact.period_end.desc(),
                FinancialFact.publication_timestamp.desc(),
            )
        )
    ).scalars().all()

    fact_count = len(facts)
    filing_count = int(
        (
            await db.execute(
                select(func.count(Filing.id)).where(Filing.company_id == company.id)
            )
        ).scalar_one()
    )

    series = build_annual_series(facts)
    ratio_results: list[dict[str, Any]] = []
    if facts:
        for result in compute_all(calculator_inputs(facts)):
            ratio_results.append(
                {
                    "formula_id": result.formula_id,
                    "metric_name": result.metric_name,
                    "result": float(result.result) if result.result is not None else None,
                    "unit": result.unit,
                    "period_start": (
                        result.period_start.isoformat() if result.period_start else None
                    ),
                    "period_end": result.period_end.isoformat() if result.period_end else None,
                    "error_code": result.error_code,
                    "formula_description": result.formula_description,
                    "inputs_used": result.inputs_used,
                    "input_fact_ids": result.input_fact_ids,
                }
            )

    brief = build_company_brief(
        company_name=company.name,
        ticker=primary_ticker,
        series=series,
        ratio_results=ratio_results,
        fact_count=fact_count,
        filing_count=filing_count,
    )

    return {
        "company": {
            "id": str(company.id),
            "cik": company.cik,
            "name": company.name,
            "ticker": primary_ticker,
            "exchange": company.exchange,
            "sector": company.sector,
            "industry": company.industry,
            "hq": company.hq,
        },
        "series": serialise_series(series),
        "ratios": ratio_results,
        "brief": brief,
        "coverage": {
            "facts": fact_count,
            "filings": filing_count,
            "annual_periods": len(series),
        },
    }


# ---------------------------------------------------------------------------
# 2.5 Filings listing endpoint
# ---------------------------------------------------------------------------

@router.get(
    "/{company_id}/filings",
    summary="List filings for a company",
    description=(
        "Returns a list of filings for the given company, including the type, "
        "accession number, filing date, and reporting period.  Results are "
        "ordered by filing date, most recent first."
    ),
)
async def get_company_filings(
    company_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Return filings for *company_id*.

    Returns filing metadata ordered by filing date (newest first).
    """
    from filings.models import Filing

    result = await db.execute(
        select(Filing)
        .where(Filing.company_id == company_id)
        .order_by(Filing.filing_date.desc())
    )
    filings = result.scalars().all()

    filing_list = []
    for f in filings:
        filing_list.append(
            {
                "id": str(f.id),
                "accession_number": f.accession_number,
                "form_type": f.form_type,
                "filing_date": f.filing_date.isoformat() if f.filing_date else None,
                "period_of_report": (
                    f.period_of_report.isoformat() if f.period_of_report else None
                ),
                "document_url": f.document_url,
                "retrieval_timestamp": (
                    f.retrieval_timestamp.isoformat() if f.retrieval_timestamp else None
                ),
            }
        )

    return {"filings": filing_list, "total": len(filing_list)}


# ---------------------------------------------------------------------------
# 2.6 Filing sections endpoint
# ---------------------------------------------------------------------------

@router.get(
    "/filings/{filing_id}/sections",
    summary="Get parsed filing sections",
    description=(
        "Returns the named sections (MD&A, Risk Factors, Financial Statements, "
        "etc.) extracted from the filing document.  Sections are identified by "
        "their SEC Item number (e.g. Item 1A for Risk Factors).  Plain-text / "
        "SGML input is supported as a fallback."
    ),
)
async def get_filing_sections(
    filing_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Return parsed sections for *filing_id*.

    The filing is first located in the database; its ``document_url`` is used
    to fetch the raw filing text, which is then passed to the section parser.
    If the document cannot be retrieved or no sections are found, the full
    cleaned text is returned as a single unnamed section.
    """
    from filings.models import Filing

    filing = await db.get(Filing, filing_id)
    if filing is None:
        raise HTTPException(status_code=404, detail=f"Filing {filing_id} not found")

    # Try to parse sections from the filing document
    try:
        # Fetch the raw document text
        from sec_ingestion.edgar_client import EdgarClient

        async with EdgarClient() as client:
            document_text = await client.get_filing_document(filing.document_url)
    except Exception as exc:
        logger.warning(
            "Could not fetch filing document for %s: %s", filing_id, exc
        )
        document_text = ""

    # Parse sections using the shared parser
    try:
        sections = parse_filing_document(document_text, filing.form_type or "10-K")
    except Exception as exc:
        logger.warning(
            "Section parsing failed for %s: %s", filing_id, exc
        )
        # Fallback: return the full text as one section
        from filings.section_parser import _collapse_whitespace, _strip_html_tags

        text = _collapse_whitespace(_strip_html_tags(document_text))
        class _Section:
            section_name = "Document"
            item_number = ""
            text = text
            word_count = len(text.split()) if text else 0
            start_position = 0
        sections = [_Section()]

    # Format sections for response
    section_list = []
    for s in sections:
        section_list.append(
            {
                "section_name": s.section_name,
                "item_number": s.item_number,
                "text": s.text[:2000] if s.text else "",  # truncate for API response
                "word_count": s.word_count,
                "start_position": s.start_position,
            }
        )

    return {"sections": section_list, "total": len(section_list)}


@router.post(
    "/filings/{filing_id}/parse",
    summary="Parse and persist filing sections",
    description=(
        "Downloads the filing's primary document, extracts narrative sections "
        "and stores them for research snapshots. Runs inline so it works even "
        "when the Celery queue is busy or unavailable."
    ),
)
async def parse_filing_now(
    filing_id: uuid.UUID,
    force: bool = Query(
        True, description="Parse even when the filing is outside the historical window"
    ),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    from filings.models import Filing, FilingSection
    from sec_ingestion.tasks import parse_filing_sections
    from sqlalchemy import func
    from starlette.concurrency import run_in_threadpool

    filing = await db.get(Filing, filing_id)
    if filing is None:
        raise HTTPException(status_code=404, detail=f"Filing {filing_id} not found")

    result = await run_in_threadpool(
        parse_filing_sections.apply,
        args=[str(filing.id)],
        kwargs={"force": force},
    )
    if result.failed():
        raise HTTPException(
            status_code=502,
            detail=f"Filing parsing failed: {(result.traceback or '')[-800:]}",
        )

    stored = int(
        (
            await db.execute(
                select(func.count(FilingSection.id)).where(
                    FilingSection.filing_id == filing.id
                )
            )
        ).scalar_one()
    )
    return {
        "filing_id": str(filing.id),
        "accession_number": filing.accession_number,
        "form_type": filing.form_type,
        "sections_stored": stored,
        "result": result.result,
    }
