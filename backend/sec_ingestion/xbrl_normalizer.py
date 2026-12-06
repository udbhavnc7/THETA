"""
XBRL Facts Normalizer.

Converts the raw EDGAR XBRL company facts JSON into a list of dicts that map
directly to rows in the ``financial_facts`` table.

Requirements
------------
- 6.2  Every ingested Financial Fact must include: company identifier,
       metric name, original XBRL taxonomy tag, value, unit, reporting period
       start, reporting period end, fiscal year, fiscal quarter, filing
       accession number, source document URL, and publication timestamp.
- 6.5  Company-specific extension taxonomy tags must NOT be discarded.
       The full ``{namespace}/{concept}`` string is stored as ``xbrl_tag`` so
       that extension concepts are preserved alongside standard us-gaap tags.

Design notes
------------
The normalizer is a pure-Python class with no I/O side-effects so that it can
be used both by Celery tasks (``sec_ingestion/tasks.py``) and in unit tests
without a live database or network connection.

``normalize_company_facts`` returns a list of :class:`FinancialFactDict`
instances (a TypedDict) that callers can pass directly to a bulk-insert
operation or to the SQLAlchemy ``add()`` cycle.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import date, datetime, timezone
from typing import Any, TypedDict

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Fiscal-period string → quarter integer mapping used by EDGAR.
# "FY" (full year) maps to None — no quarter.
_FP_TO_QUARTER: dict[str, int | None] = {
    "FY": None,
    "Q1": 1,
    "Q2": 2,
    "Q3": 3,
    "Q4": 4,
}

# EDGAR Archives base URL for constructing source_url from an accession number.
_ARCHIVES_BASE = "https://www.sec.gov/Archives/edgar/data"


# ---------------------------------------------------------------------------
# TypedDict — mirrors all columns in financial_facts
# ---------------------------------------------------------------------------


class FinancialFactDict(TypedDict):
    """
    A single financial fact row ready for bulk insert into ``financial_facts``.

    All fields correspond directly to columns in the ORM model
    :class:`~financial_data.models.FinancialFact`.  The ``id`` field is
    intentionally omitted — PostgreSQL generates a UUID server-side.
    """

    # Required by Requirement 6.2
    company_id: str                       # UUID string
    metric_name: str                      # human-readable concept label
    xbrl_tag: str                         # "{namespace}/{concept}" (Req 6.5)
    value: float | int                    # numeric value from EDGAR
    unit: str                             # e.g. "USD", "shares", "pure"
    period_start: date                    # start of reporting period (or period_end for instant facts)
    period_end: date                      # end of reporting period
    fiscal_year: int | None               # fy field from EDGAR entry
    fiscal_quarter: int | None            # 1–4, or None for full-year / instant facts
    source_url: str | None                # constructed from accession number and CIK
    publication_timestamp: datetime | None  # filed date from EDGAR, as UTC datetime
    retrieval_timestamp: datetime         # time this record was normalized (Req 6.6)


# ---------------------------------------------------------------------------
# Public class
# ---------------------------------------------------------------------------


class XBRLNormalizer:
    """
    Normalizes raw EDGAR XBRL company facts JSON into ``FinancialFactDict`` rows.

    Usage::

        normalizer = XBRLNormalizer()
        rows = normalizer.normalize_company_facts(raw_facts, company_id, retrieval_ts)
        # rows is a list[FinancialFactDict]

    The normalizer handles:

    * Standard ``us-gaap`` taxonomy tags.
    * ``dei`` (Document and Entity Information) tags.
    * Company-specific extension taxonomy tags (any namespace other than
      ``us-gaap`` or ``dei``). These are stored verbatim to satisfy
      Requirement 6.5.
    * Multiple unit types per concept (USD, shares, pure, etc.).
    * Both duration facts (which carry ``start`` and ``end`` dates) and
      instant facts (which carry only ``end``).
    * Numeric and string-encoded values for ``val``.
    * Missing or null ``val`` entries — these are silently skipped.
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def normalize_company_facts(
        self,
        raw_facts: dict[str, Any],
        company_id: str,
        retrieval_timestamp: datetime,
    ) -> list[FinancialFactDict]:
        """
        Parse EDGAR XBRL company facts JSON into normalized ``FinancialFactDict`` rows.

        Parameters
        ----------
        raw_facts:
            The raw JSON dict returned by the EDGAR XBRL company facts endpoint.
            Expected top-level keys: ``"cik"``, ``"entityName"``, ``"facts"``.
        company_id:
            UUID string identifying the company row in the ``companies`` table.
        retrieval_timestamp:
            The moment this data was retrieved; stored on every row for
            Requirement 6.6.

        Returns
        -------
        list[FinancialFactDict]
            One entry per individual fact / unit / period combination.
            Facts with a null or missing ``val`` are excluded.
        """
        cik_raw: int | str | None = raw_facts.get("cik")
        cik_str: str = str(cik_raw).strip() if cik_raw is not None else ""

        facts_by_ns: dict[str, Any] = raw_facts.get("facts", {})
        if not isinstance(facts_by_ns, dict):
            logger.warning("XBRL facts JSON has unexpected 'facts' structure; skipping.")
            return []

        rows: list[FinancialFactDict] = []

        for taxonomy_ns, concepts in facts_by_ns.items():
            if not isinstance(concepts, dict):
                logger.debug("Skipping non-dict namespace %r in XBRL facts.", taxonomy_ns)
                continue

            for concept_name, concept_data in concepts.items():
                if not isinstance(concept_data, dict):
                    continue

                # Build the full XBRL tag that includes the namespace so that
                # extension tags are never silently discarded (Requirement 6.5).
                xbrl_tag = f"{taxonomy_ns}/{concept_name}"

                # Prefer the concept's own label; fall back to the concept name.
                metric_name: str = concept_data.get("label") or concept_name

                units_map: dict[str, Any] = concept_data.get("units", {})
                if not isinstance(units_map, dict):
                    continue

                for unit_str, unit_entries in units_map.items():
                    if not isinstance(unit_entries, list):
                        continue

                    for entry in unit_entries:
                        row = self._normalize_entry(
                            entry=entry,
                            company_id=company_id,
                            cik_str=cik_str,
                            xbrl_tag=xbrl_tag,
                            metric_name=metric_name,
                            unit_str=unit_str,
                            retrieval_timestamp=retrieval_timestamp,
                        )
                        if row is not None:
                            rows.append(row)

        logger.debug(
            "XBRLNormalizer: normalized %d facts for company_id=%s",
            len(rows),
            company_id,
        )
        return rows

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _normalize_entry(
        self,
        entry: Any,
        company_id: str,
        cik_str: str,
        xbrl_tag: str,
        metric_name: str,
        unit_str: str,
        retrieval_timestamp: datetime,
    ) -> FinancialFactDict | None:
        """
        Convert a single EDGAR unit-entry dict to a ``FinancialFactDict``.

        Returns ``None`` for entries that should be skipped (null value,
        missing ``end`` date, non-dict entry).
        """
        if not isinstance(entry, dict):
            return None

        # -----------------------------------------------------------------
        # 1. Value — required; skip if absent or null.
        # -----------------------------------------------------------------
        val_raw = entry.get("val")
        if val_raw is None:
            return None

        try:
            # EDGAR normally sends numeric values, but guard against string
            # representations (e.g. "12345.67") to be safe.
            value: float | int = float(val_raw) if isinstance(val_raw, str) else val_raw
        except (ValueError, TypeError):
            logger.debug("Skipping entry with non-numeric val=%r for %s", val_raw, xbrl_tag)
            return None

        # -----------------------------------------------------------------
        # 2. Dates — period_end is required; period_start is optional.
        # -----------------------------------------------------------------
        end_str: str | None = entry.get("end")
        period_end = _parse_date(end_str)
        if period_end is None:
            # Cannot build a meaningful fact row without a period end.
            return None

        start_str: str | None = entry.get("start")
        period_start = _parse_date(start_str)

        # Instant facts (balance sheet items) have no "start"; use period_end.
        if period_start is None:
            period_start = period_end

        # -----------------------------------------------------------------
        # 3. Fiscal period metadata.
        # -----------------------------------------------------------------
        fiscal_year: int | None = entry.get("fy")
        if fiscal_year is not None:
            try:
                fiscal_year = int(fiscal_year)
            except (ValueError, TypeError):
                fiscal_year = None

        fp_raw = entry.get("fp")
        fiscal_quarter: int | None = self._map_fiscal_quarter(fp_raw)

        # -----------------------------------------------------------------
        # 4. Accession number and source URL.
        # -----------------------------------------------------------------
        accession_raw: str | None = entry.get("accn")
        source_url: str | None = None
        if accession_raw and cik_str:
            accession_nodash = accession_raw.replace("-", "")
            source_url = f"{_ARCHIVES_BASE}/{cik_str}/{accession_nodash}/"

        # -----------------------------------------------------------------
        # 5. Publication timestamp — the EDGAR "filed" date.
        # -----------------------------------------------------------------
        filed_str: str | None = entry.get("filed")
        publication_timestamp: datetime | None = _parse_filed_date(filed_str)

        return FinancialFactDict(
            company_id=company_id,
            metric_name=metric_name,
            xbrl_tag=xbrl_tag,
            value=value,
            unit=unit_str,
            period_start=period_start,
            period_end=period_end,
            fiscal_year=fiscal_year,
            fiscal_quarter=fiscal_quarter,
            source_url=source_url,
            publication_timestamp=publication_timestamp,
            retrieval_timestamp=retrieval_timestamp,
        )

    @staticmethod
    def _map_fiscal_quarter(fp_raw: Any) -> int | None:
        """
        Convert an EDGAR fiscal-period string to a quarter integer (1–4) or None.

        EDGAR uses:
        - ``"FY"``  — full fiscal year          → ``None``
        - ``"Q1"``  — first fiscal quarter       → ``1``
        - ``"Q2"``  — second fiscal quarter      → ``2``
        - ``"Q3"``  — third fiscal quarter       → ``3``
        - ``"Q4"``  — fourth fiscal quarter      → ``4``
        - ``None``  — not present                → ``None``
        - Anything else                          → ``None`` (with a debug log)
        """
        if fp_raw is None:
            return None
        if not isinstance(fp_raw, str):
            logger.debug("Unexpected non-string fp value: %r", fp_raw)
            return None
        result = _FP_TO_QUARTER.get(fp_raw.strip().upper())
        if result is None and fp_raw.strip().upper() not in _FP_TO_QUARTER:
            logger.debug("Unknown EDGAR fiscal period code %r; treating as None.", fp_raw)
        return result


# ---------------------------------------------------------------------------
# Module-level helpers (pure functions)
# ---------------------------------------------------------------------------


def _parse_date(date_str: str | None) -> date | None:
    """
    Parse an ISO-8601 date string (``YYYY-MM-DD``) into a :class:`~datetime.date`.

    Returns ``None`` for empty, ``None``, or malformed inputs.
    """
    if not date_str:
        return None
    try:
        return date.fromisoformat(date_str[:10])
    except (ValueError, TypeError):
        return None


def _parse_filed_date(filed_str: str | None) -> datetime | None:
    """
    Convert an EDGAR ``filed`` date string into a UTC-aware :class:`~datetime.datetime`.

    EDGAR returns dates as ``"YYYY-MM-DD"``.  The returned datetime is set to
    midnight UTC on that date so that it can be stored in a timezone-aware
    ``TIMESTAMP WITH TIME ZONE`` column.

    Returns ``None`` for empty, ``None``, or malformed inputs.
    """
    parsed = _parse_date(filed_str)
    if parsed is None:
        return None
    return datetime(parsed.year, parsed.month, parsed.day, tzinfo=timezone.utc)
