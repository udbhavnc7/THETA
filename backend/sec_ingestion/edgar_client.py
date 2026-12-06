"""
SEC EDGAR API client.

Implements rate limiting (≤10 req/s), compliant User-Agent header, and
exponential backoff (3 retries, 1 s → 2 s → 4 s) as required by
Requirements 6.3 and 6.4.

Usage:
    async with EdgarClient() as client:
        results = await client.search_companies("Apple")
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import date
from types import TracebackType
from typing import Any

import httpx

from config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_BASE_DATA = "https://data.sec.gov"
_BASE_EFTS = "https://efts.sec.gov"
_BASE_ARCHIVES = "https://www.sec.gov/Archives/edgar/data"

# SEC rate-limit: 10 requests per second from one IP.
_MAX_CONCURRENCY = 10          # simultaneous in-flight requests
_MIN_REQUEST_INTERVAL = 0.1   # seconds between consecutive dispatches (1/10 s)

_RETRY_DELAYS = (1.0, 2.0, 4.0)  # exponential backoff delays in seconds


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class EdgarAPIError(Exception):
    """Raised when an EDGAR API call fails after exhausting all retries."""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        self.message = message
        super().__init__(f"EDGAR API error {status_code}: {message}")


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


class EdgarClient:
    """
    Async HTTP client for the SEC EDGAR API.

    Features
    --------
    * Concurrency-limited to 10 simultaneous requests (asyncio.Semaphore).
    * Minimum 100 ms gap between consecutive request dispatches.
    * Sets `User-Agent` from ``settings.EDGAR_USER_AGENT`` on every request.
    * Retries on HTTP 429 or 5xx with 1 s → 2 s → 4 s exponential backoff.
    * Raises :exc:`EdgarAPIError` immediately on 4xx errors other than 429.
    * Usable as an async context manager.
    """

    def __init__(self) -> None:
        self._semaphore = asyncio.Semaphore(_MAX_CONCURRENCY)
        self._last_request_time: float = 0.0
        self._lock = asyncio.Lock()  # serialises the interval check
        self._client: httpx.AsyncClient | None = None

    # ------------------------------------------------------------------
    # Context-manager interface
    # ------------------------------------------------------------------

    async def __aenter__(self) -> "EdgarClient":
        self._client = httpx.AsyncClient(
            headers={"User-Agent": settings.EDGAR_USER_AGENT},
            follow_redirects=True,
            timeout=httpx.Timeout(30.0),
        )
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # Internal request helper
    # ------------------------------------------------------------------

    async def _get(self, url: str, **kwargs: Any) -> httpx.Response:
        """
        Perform a GET request with rate limiting and exponential backoff.

        Parameters
        ----------
        url:
            Fully qualified URL.
        **kwargs:
            Extra keyword arguments forwarded to ``httpx.AsyncClient.get``.

        Returns
        -------
        httpx.Response
            The successful response (2xx).

        Raises
        ------
        EdgarAPIError
            On 4xx (except 429) or after three failed retries on 429 / 5xx.
        RuntimeError
            If called outside the async context manager.
        """
        if self._client is None:
            raise RuntimeError(
                "EdgarClient must be used as an async context manager "
                "(async with EdgarClient() as client: ...)"
            )

        last_status = 0
        last_message = ""
        max_attempts = len(_RETRY_DELAYS) + 1  # 4 attempts total (1 + 3 retries)

        for attempt in range(1, max_attempts + 1):
            async with self._semaphore:
                # Enforce minimum interval between dispatches.
                async with self._lock:
                    now = time.monotonic()
                    gap = now - self._last_request_time
                    if gap < _MIN_REQUEST_INTERVAL:
                        await asyncio.sleep(_MIN_REQUEST_INTERVAL - gap)
                    self._last_request_time = time.monotonic()

                try:
                    response = await self._client.get(url, **kwargs)
                except httpx.RequestError as exc:
                    logger.warning(
                        "EDGAR request error (attempt %d/%d) for %s: %s",
                        attempt,
                        max_attempts,
                        url,
                        exc,
                    )
                    last_status = 0
                    last_message = str(exc)
                else:
                    if response.is_success:
                        return response

                    last_status = response.status_code
                    last_message = response.text[:200]

                    if response.status_code == 429 or response.status_code >= 500:
                        # Determine the sleep delay for this attempt (index 0-based).
                        retry_index = attempt - 1
                        delay = (
                            _RETRY_DELAYS[retry_index]
                            if retry_index < len(_RETRY_DELAYS)
                            else None
                        )
                        logger.warning(
                            "EDGAR %d (attempt %d/%d) for %s — will retry in %ss",
                            response.status_code,
                            attempt,
                            max_attempts,
                            url,
                            delay,
                        )
                    else:
                        # 4xx (not 429): fail immediately, no retry.
                        raise EdgarAPIError(
                            status_code=response.status_code,
                            message=last_message,
                        )

            # Sleep before the next attempt, but not after the last one.
            if attempt < max_attempts:
                sleep_delay = _RETRY_DELAYS[attempt - 1]
                await asyncio.sleep(sleep_delay)

        raise EdgarAPIError(status_code=last_status, message=last_message)

    # ------------------------------------------------------------------
    # Public API methods
    # ------------------------------------------------------------------

    @staticmethod
    def _pad_cik(cik: str) -> str:
        """Zero-pad a CIK to 10 digits."""
        return cik.strip().lstrip("0").zfill(10)

    async def search_companies(self, query: str) -> list[dict[str, Any]]:
        """
        Search EDGAR for companies matching *query* (name or ticker).

        Returns a list of dicts with keys:
        ``cik``, ``entity_name``, ``tickers``, ``exchanges``.

        The EFTS search-index endpoint returns *filing*-level hits shaped like
        ``{"ciks": ["0000320193"], "display_names": ["Apple Inc.  (AAPL)  (CIK
        0000320193)"]}``.  Hits are normalised to company-level results and
        de-duplicated by CIK.  The older ``entity_name``/``tickers`` shape is
        also supported for backwards compatibility.

        Satisfies Requirement 1.1.
        """
        today = date.today().isoformat()
        url = (
            f"{_BASE_EFTS}/LATEST/search-index"
            f"?q={query}&dateRange=custom&startdt=1993-01-01&enddt={today}&forms="
        )
        response = await self._get(url)
        data: dict[str, Any] = response.json()

        hits: list[dict[str, Any]] = data.get("hits", {}).get("hits", [])
        results: list[dict[str, Any]] = []
        seen: set[str] = set()

        for hit in hits:
            source = hit.get("_source", {})
            entity_name: str = source.get("entity_name", "") or ""
            ciks: list[str] = source.get("ciks") or []
            cik: str = str(source.get("cik") or (ciks[0] if ciks else "") or "")

            tickers: list[str] = [
                str(t).strip().upper()
                for t in (source.get("tickers") or [])
                if str(t).strip()
            ]
            exchanges: list[str] = [
                str(e).strip()
                for e in (source.get("exchanges") or [])
                if str(e).strip()
            ]

            display_names: list[str] = source.get("display_names") or []
            display = display_names[0] if display_names else ""
            if display and (not entity_name or not cik):
                # "Apple Inc.  (AAPL)  (CIK 0000320193)"
                if not entity_name:
                    entity_name = display.split("  (")[0].strip()
                for group in re.findall(r"\(([^)]+)\)", display):
                    group = group.strip()
                    if group.upper().startswith("CIK"):
                        cik = cik or group[3:].strip()
                    elif group and not tickers:
                        tickers = [group.upper()]

            if not entity_name:
                continue

            key = cik or entity_name.lower()
            if key in seen:
                continue
            seen.add(key)
            results.append(
                {
                    "cik": cik,
                    "entity_name": entity_name,
                    "tickers": tickers,
                    "exchanges": exchanges,
                }
            )

        return results

    async def get_submissions(self, cik: str) -> dict[str, Any]:
        """
        Fetch the full submissions JSON for a company from EDGAR data.sec.gov.

        Returns the raw JSON dict (see EDGAR submissions schema for structure).
        """
        padded = self._pad_cik(cik)
        url = f"{_BASE_DATA}/submissions/CIK{padded}.json"
        response = await self._get(url)
        return response.json()

    async def get_company_facts(self, cik: str) -> dict[str, Any]:
        """
        Fetch the full XBRL company facts JSON for a company.

        Returns the raw JSON dict containing all reported XBRL concepts.
        """
        padded = self._pad_cik(cik)
        url = f"{_BASE_DATA}/api/xbrl/companyfacts/CIK{padded}.json"
        response = await self._get(url)
        return response.json()

    async def get_filing_index(
        self, cik: str, accession_number: str
    ) -> list[dict[str, Any]]:
        """
        Fetch the filing document index for a specific accession number.

        *accession_number* may contain dashes (e.g. ``0001234567-23-000001``)
        or be dash-free; both formats are accepted.

        Returns a list of dicts, each with keys:
        ``name``, ``type``, ``description``, ``url``.
        """
        accession_nodash = accession_number.replace("-", "")
        url = f"{_BASE_ARCHIVES}/{cik.strip()}/{accession_nodash}/"
        response = await self._get(url)

        # The index page is HTML; parse the file table from the response text.
        return _parse_filing_index_html(response.text, cik, accession_nodash)

    async def get_filing_document(self, url: str) -> str:
        """
        Fetch the raw text content of a filing document at *url*.

        Returns the response body as a plain string.
        """
        response = await self._get(url)
        return response.text

    async def search_full_text(self, query: str) -> list[dict[str, Any]]:
        """
        Full-text EDGAR search scoped to form types.

        Returns the raw hits list from the EFTS search-index response.
        """
        url = (
            f"{_BASE_EFTS}/LATEST/search-index"
            f"?q={query}&category=form-type"
        )
        response = await self._get(url)
        data: dict[str, Any] = response.json()
        return data.get("hits", {}).get("hits", [])


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _parse_filing_index_html(
    html: str, cik: str, accession_nodash: str
) -> list[dict[str, Any]]:
    """
    Extract the file list from an EDGAR filing-index HTML page.

    EDGAR's index pages contain a table with columns:
    Document, Description, Type.  This parser is intentionally simple and
    relies only on the stdlib to avoid adding an HTML-parsing dependency.
    """
    import re

    base_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession_nodash}/"
    files: list[dict[str, Any]] = []

    # Match <a href="filename">filename</a> links inside the filing index.
    # The index page lists files as relative hrefs within the accession folder.
    for match in re.finditer(
        r'<a\s+href="([^"]+)"[^>]*>([^<]+)</a>',
        html,
        re.IGNORECASE,
    ):
        href, link_text = match.group(1), match.group(2).strip()
        # Skip parent-directory and anchor links.
        if href.startswith("..") or href.startswith("#") or not href:
            continue
        # Build an absolute URL if the href is relative.
        if href.startswith("http"):
            file_url = href
        else:
            file_url = base_url + href.lstrip("/")

        files.append(
            {
                "name": link_text,
                "type": _infer_doc_type(href),
                "description": "",
                "url": file_url,
            }
        )

    return files


def _infer_doc_type(filename: str) -> str:
    """Return a rough document type based on the file extension."""
    lower = filename.lower()
    if lower.endswith(".htm") or lower.endswith(".html"):
        return "html"
    if lower.endswith(".xml"):
        return "xml"
    if lower.endswith(".txt"):
        return "text"
    if lower.endswith(".xsd"):
        return "xsd"
    if lower.endswith(".json"):
        return "json"
    return "other"
