"""
Pydantic request/response schemas for the ``companies`` API.

Requirements
------------
- 1.1  Search results include CIK, name, ticker, and exchange.
- 1.2  When no results are found, return a message; never raise an error.
- 1.3  Company CIK, ticker, exchange, and official name persisted on first select.
- 1.4  Multi-match disambiguation is handled on the frontend; resolve accepts a
       single fully-identified company (CIK must be provided).
- 1.5  Ticker symbols are normalised to uppercase before querying EDGAR.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CompanySearchResult(BaseModel):
    """A single company match returned by the search endpoint."""

    cik: str
    name: str
    ticker: str | None
    exchange: str | None
    is_exact_ticker_match: bool


class CompanySearchResponse(BaseModel):
    """Envelope wrapping a list of company search results.

    ``message`` is populated only when there are no results (Req 1.2).
    ``total`` reflects the number of results returned.
    """

    results: list[CompanySearchResult]
    total: int
    message: str | None = None


# ---------------------------------------------------------------------------
# Company resolution request / response (Req 1.3, 1.4)
# ---------------------------------------------------------------------------


class ResolveCompanyRequest(BaseModel):
    """
    Request body for ``POST /companies/resolve``.

    CIK must be supplied (the user has already selected a unique company from
    the search results, handling the multi-match case on the frontend — Req 1.4).
    ``ticker`` and ``exchange`` are optional but should be provided when the
    user selected a specific listing.
    """

    cik: str
    name: str
    ticker: str | None = None
    exchange: str | None = None


class CompanyResponse(BaseModel):
    """
    Full company representation returned by resolve and profile endpoints.

    ``ticker`` is the primary ticker symbol (from the ``securities`` table)
    when one exists; ``None`` otherwise.
    """

    model_config = ConfigDict(from_attributes=True)

    id: str          # UUID as string
    cik: str
    name: str
    sector: str | None
    industry: str | None
    hq: str | None
    exchange: str | None
    ticker: str | None   # primary ticker, populated from securities join
    created_at: datetime
