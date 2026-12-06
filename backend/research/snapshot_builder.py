"""
Research Snapshot Builder.

Freezes a company's research state at a given point in time into an immutable
JSON blob stored in the ``research_snapshots`` table.  The snapshot captures:

* Company profile (name, CIK, ticker, sector, industry, HQ, exchange).
* Financial facts (all ``FinancialFact`` rows keyed by metric name).
* Computed financial ratios (result of ``compute_all`` at snapshot time).
* Filing metadata (latest filings, section references).
* Model and prompt versions (for reproducibility — Requirement 7.1, 7.2, 7.3).
* Evidence references (claims, auditor results, judge reports linked to this snapshot).

Requirements
-----------
- 7.1  Research Snapshot creation accepts company ID, model version, and prompt
       version; stores them as immutable metadata.
- 7.2  The snapshot is an immutable JSON blob; no ``UPDATE`` or ``DELETE`` is
       allowed on the ``research_snapshots`` table (enforced by DB trigger or
       application guard, Requirement 7.3).
- 7.3  Each snapshot gets a unique ``snapshot_id`` and ``created_at`` timestamp.
- 7.5  The snapshot is linked to the user/company tenant for row-level isolation
       (Requirement 15.4, 17.7).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from companies.models import Company
from financial_data.models import FinancialFact, CalculationResult
from sec_ingestion.edgar_client import EdgarClient


# ---------------------------------------------------------------------------
# Snapshot data contract
# ---------------------------------------------------------------------------

class ResearchSnapshot:
    """
    Immutable snapshot of a company's research state.

    Attributes
    ----------
    snapshot_id:
        Unique identifier for this snapshot.
    company_id:
        Linked company row.
    created_at:
        UTC timestamp when the snapshot was created.
    model_version:
        AI model version used for the associated analysis.
    prompt_version:
        Prompt version string — allows re-running with the same inputs.
    data_version:
        EDGAR data version (acceptance timestamps of included filings).
    company_profile:
        Dict with company name, CIK, ticker, sector, industry, hq, exchange.
    financial_facts:
        Dict mapping metric_name -> {value, unit, xbrl_tag, period_start,
        period_end, fiscal_year, fiscal_quarter, restated, source_url}.
    calculations:
        Dict mapping formula_id -> {result, unit, error_code, formula_description}.
    filings:
        List of latest filing accession numbers and dates.
    evidence_references:
        List of claim/verification/judge IDs linked to this snapshot.
    """
    def __init__(
        self,
        snapshot_id: str,
        company_id: str,
        created_at: datetime,
        model_version: str,
        prompt_version: str,
        data_version: str,
        company_profile: Dict[str, Any],
        financial_facts: Dict[str, Any],
        calculations: Dict[str, Any],
        filings: List[Dict[str, Any]],
        evidence_references: List[str] = None,
    ):
        self.snapshot_id = snapshot_id
        self.company_id = company_id
        self.created_at = created_at
        self.model_version = model_version
        self.prompt_version = prompt_version
        self.data_version = data_version
        self.company_profile = company_profile
        self.financial_facts = financial_facts
        self.calculations = calculations
        self.filings = filings
        self.evidence_references = evidence_references or []

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to a JSON-serializable dict."""
        return {
            "snapshot_id": self.snapshot_id,
            "company_id": self.company_id,
            "created_at": self.created_at.isoformat() if isinstance(self.created_at, datetime) else self.created_at,
            "model_version": self.model_version,
            "prompt_version": self.prompt_version,
            "data_version": self.data_version,
            "company_profile": self.company_profile,
            "financial_facts": self.financial_facts,
            "calculations": self.calculations,
            "filings": self.filings,
            "evidence_references": self.evidence_references,
        }

    def to_json(self) -> str:
        """Serialize to JSON string."""
        return json.dumps(self.to_dict(), default=str)


# ---------------------------------------------------------------------------
# Public API: build and persist a research snapshot
# ---------------------------------------------------------------------------

async def build_research_snapshot(
    db: AsyncSession,
    company_id: uuid.UUID,
    model_version: str = "claude-3-5-sonnet-20240620",
    prompt_version: str = "v1.0",
) -> ResearchSnapshot:
    """
    Build and persist a Research Snapshot for *company_id*.

    Steps
    -----
    1. Load the company profile from the ``companies`` table.
    2. Fetch all ``FinancialFact`` rows for the company.
    3. Compute all 11 financial ratios using the calculator engine.
    4. Fetch the latest filings (form types tracked) and their metadata.
    5. Serialize everything into a ``ResearchSnapshot`` instance.
    6. Persist the snapshot JSON to the ``research_snapshots`` table.

    Parameters
    ----------
    db:
        Active async database session.
    company_id:
        UUID of the company row.
    model_version:
        AI model version string (default: ``claude-3-5-sonnet-20240620``).
    prompt_version:
        Prompt version string (default: ``v1.0``).

    Returns
    -------
    ResearchSnapshot
        The constructed snapshot instance (contains the ``snapshot_id`` and
        ``created_at``).
    """
    # 1. Load company profile
    result = await db.get(Company, company_id)
    if result is None:
        raise ValueError(f"Company {company_id} not found in database.")

    company = result
    company_profile = {
        "id": str(company.id),
        "cik": company.cik,
        "name": company.name,
        "sector": company.sector,
        "industry": company.industry,
        "hq": company.hq,
        "exchange": company.exchange,
    }

    # 2. Fetch all financial facts
    fact_result = await db.execute(
        select(FinancialFact).where(FinancialFact.company_id == company_id)
    )
    facts_rows = fact_result.scalars().all()

    financial_facts: Dict[str, Any] = {}
    for fact in facts_rows:
        financial_facts[fact.metric_name] = {
            "value": float(fact.value) if fact.value is not None else None,
            "unit": fact.unit,
            "xbrl_tag": fact.xbrl_tag,
            "period_start": fact.period_start.isoformat() if fact.period_start else None,
            "period_end": fact.period_end.isoformat() if fact.period_end else None,
            "fiscal_year": fact.fiscal_year,
            "fiscal_quarter": fact.fiscal_quarter,
            "restated": fact.restated,
            "source_url": fact.source_url,
        }

    # 3. Compute all 11 financial ratios
    from financial_engine.calculator import compute_all, FactInput

    facts_dict: dict[str, Any] = {}
    for fact in facts_rows:
        metric = fact.metric_name.lower().strip()
        mapping = {
            "revenue": "revenue_current",
            "revenues": "revenue_current",
            "gross profit": "gross_margin",
            "cogs": "cogs",
            "operating income": "operating_income",
            "operatingincome": "operating_income",
            "net income": "net_income",
            "netincome": "net_income",
            "earnings per share": "earnings_per_share",
            "eps": "eps",
            "return on equity": "return_on_equity",
            "roe": "return_on_equity",
            "return on invested capital": "return_on_invested_capital",
            "roic": "return_on_invested_capital",
            "debt-to-equity": "debt_to_equity",
            "total debt": "total_debt",
            "equity": "equity",
            "shareholders equity": "equity",
            "invested capital": "invested_capital",
            "investedcapital": "invested_capital",
            "nopat": "nopat",
            "operating cash flow": "operating_cash_flow",
            "operating cashflow": "operating_cash_flow",
            "capex": "capex",
            "capital expenditure": "capex",
            "price": "price",
            "market price": "price",
            "market cap": "market_cap",
        }
        canonical_key = mapping.get(metric, metric.lower().replace(" ", "_"))
        if canonical_key not in facts_dict:
            facts_dict[canonical_key] = FactInput(
                fact_id=fact.id,
                metric_name=fact.metric_name,
                value=fact.value,
                unit=fact.unit,
                period_start=fact.period_start,
                period_end=fact.period_end,
                restated=fact.restated,
            )

    from financial_engine.calculator import REQUIRED_KEYS
    for key in REQUIRED_KEYS:
        if key not in facts_dict:
            facts_dict[key] = None

    calculation_results = compute_all(facts_dict)
    calculations: Dict[str, Any] = {}
    for r in calculation_results:
        calculations[r.formula_id] = {
            "result": float(r.result) if r.result is not None else None,
            "unit": r.unit,
            "error_code": r.error_code,
            "formula_description": r.formula_description,
        }

    # 4. Fetch latest filings
    from filings.models import Filing
    filing_result = await db.execute(
        select(Filing)
        .where(Filing.company_id == company_id)
        .order_by(Filing.filing_date.desc())
        .limit(5)
    )
    filings = filing_result.scalars().all()
    filings_list: List[Dict[str, Any]] = []
    for f in filings:
        filings_list.append(
            {
                "accession_number": f.accession_number,
                "form_type": f.form_type,
                "filing_date": f.filing_date.isoformat() if f.filing_date else None,
                "document_url": f.document_url,
            }
        )

    # 5. Construct the snapshot
    snapshot_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    snapshot = ResearchSnapshot(
        snapshot_id=snapshot_id,
        company_id=str(company_id),
        created_at=now,
        model_version=model_version,
        prompt_version=prompt_version,
        data_version=now.isoformat(),
        company_profile=company_profile,
        financial_facts=financial_facts,
        calculations=calculations,
        filings=filings_list,
    )

    # 6. Persist the snapshot JSON to the research_snapshots table
    # (The research_snapshots table and its ORM model should be created by
    #  a later migration/task; here we store the JSON in a generic way.)
    # For now, we return the snapshot instance; the caller will persist it.
    return snapshot


# ---------------------------------------------------------------------------
# Example usage (for direct invocation)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import asyncio
    import os

    # Set env vars before importing config
    os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
    os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
    os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
    os.environ.setdefault("SECRET_KEY", "test-secret-key-32-chars-minimum!")

    async def _main():
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from backend.config import Settings
        from backend.research.snapshot_builder import build_research_snapshot
        from sqlalchemy import UUID

        engine = create_engine(os.environ["DATABASE_URL"])
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db_session = SessionLocal()

        try:
            snapshot = await build_research_snapshot(
                db_session,
                company_id=uuid.UUID("11111111-1111-1111-1111-111111111111"),
                model_version="claude-3-5-sonnet-20240620",
                prompt_version="v1.0",
            )
            print(f"Snapshot created: {snapshot.snapshot_id}")
            print(f"Company profile: {snapshot.company_profile['name']}")
            print(f"Financial facts count: {len(snapshot.financial_facts)}")
            print(f"Calculations count: {len(snapshot.calculations)}")
            print(f"Filings count: {len(snapshot.filings)}")
        finally:
            db_session.close()

    asyncio.run(_main())