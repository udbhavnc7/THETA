"""
Business-logic service for company resolution and persistence.

Requirements
------------
- 1.3  On first select, resolve and persist CIK, ticker, exchange, and official
       name to ``companies`` and ``securities`` tables.
- 1.4  Multi-match disambiguation is a frontend concern; ``get_or_create_company``
       accepts a single, fully-identified company (CIK is the primary key).
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from companies.models import Company, Security

logger = logging.getLogger(__name__)


async def get_or_create_company(
    db: AsyncSession,
    cik: str,
    name: str,
    ticker: str | None,
    exchange: str | None,
) -> tuple[Company, bool]:
    """
    Return an existing ``Company`` for *cik*, or create a new one.

    Parameters
    ----------
    db:
        Active async database session (commit is *not* called here — that is
        the caller's responsibility, which FastAPI's ``get_db`` handles).
    cik:
        SEC Central Index Key — the unique identifier EDGAR assigns.
    name:
        Official company name as returned by the EDGAR search API.
    ticker:
        Primary ticker symbol for the selected listing, or ``None`` when no
        ticker was associated with the search result.
    exchange:
        Exchange for the selected listing, or ``None``.

    Returns
    -------
    (company, created)
        ``created=True`` when a new row was inserted; ``False`` when an
        existing row was returned.

    Notes
    -----
    * CIK is normalised (stripped + zero-padded to 10 digits) before the
      look-up so that "320193" and "0000320193" resolve to the same record.
    * When *ticker* is provided, a ``Security`` row is created with
      ``is_primary=True`` unless one already exists for this company.
    * No EDGAR HTTP calls are made here; that is left to the ``ingest_company``
      Celery task that the caller enqueues after this function returns.
    """
    # Normalise CIK to 10-digit zero-padded string (matches edgar_client convention).
    normalised_cik = cik.strip().lstrip("0").zfill(10)

    # ------------------------------------------------------------------
    # 1. Look up an existing company by CIK.
    # ------------------------------------------------------------------
    result = await db.execute(
        select(Company).where(Company.cik == normalised_cik)
    )
    existing = result.scalar_one_or_none()

    if existing is not None:
        logger.debug(
            "get_or_create_company: existing company found cik=%s id=%s",
            normalised_cik,
            existing.id,
        )
        return existing, False

    # ------------------------------------------------------------------
    # 2. Create new Company row.
    # ------------------------------------------------------------------
    logger.info(
        "get_or_create_company: creating new company cik=%s name=%r",
        normalised_cik,
        name,
    )
    company = Company(
        id=uuid.uuid4(),
        cik=normalised_cik,
        name=name,
        # sector, industry, hq will be populated by ingest_company Celery task.
        sector=None,
        industry=None,
        hq=None,
        exchange=exchange,
    )
    db.add(company)
    # Flush to get the auto-generated id available for the Security FK.
    await db.flush()

    # ------------------------------------------------------------------
    # 3. Create Security row when a ticker was provided.
    # ------------------------------------------------------------------
    if ticker:
        # Normalise ticker to uppercase (Requirement 1.5).
        normalised_ticker = ticker.strip().upper()
        security = Security(
            id=uuid.uuid4(),
            company_id=company.id,
            ticker=normalised_ticker,
            exchange=exchange,
            is_primary=True,
        )
        db.add(security)
        logger.debug(
            "get_or_create_company: created Security ticker=%s exchange=%s company_id=%s",
            normalised_ticker,
            exchange,
            company.id,
        )

    logger.info(
        "get_or_create_company: created company id=%s cik=%s",
        company.id,
        normalised_cik,
    )
    return company, True


async def get_primary_ticker(db: AsyncSession, company_id: uuid.UUID) -> str | None:
    """
    Return the primary ticker for *company_id*, or ``None`` when absent.

    Used by the resolve endpoint to populate ``CompanyResponse.ticker``.
    """
    result = await db.execute(
        select(Security.ticker)
        .where(Security.company_id == company_id, Security.is_primary.is_(True))
        .limit(1)
    )
    row = result.scalar_one_or_none()
    return row
