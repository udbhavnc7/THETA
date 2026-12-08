"""
Research Snapshot Builder.

Freezes a company's research state at a point in time into an immutable JSON
blob stored in the ``research_snapshots`` table.  The snapshot captures:

* Company profile (name, CIK, ticker, sector, industry, HQ, exchange).
* Financial facts (latest value per metric).
* Computed financial ratios (result of ``compute_all`` at snapshot time).
* Filing metadata plus parsed section text for the latest filings.
* Model and prompt versions (for reproducibility — Requirements 7.1–7.3).

The snapshot is written once and never updated.  Each analysis references the
snapshot it was produced from, so the exact evidence supplied to the agents can
always be replayed.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from companies.models import Company, Security
from filings.models import Filing, FilingSection
from financial_data.models import FinancialFact
from research.models import ResearchSnapshot

logger = logging.getLogger(__name__)

# Per-section text cap stored in a snapshot.  The orchestration layer applies
# a second, smaller cap when composing prompts.
MAX_SNAPSHOT_SECTION_CHARS = 12_000
MAX_SNAPSHOT_FILINGS = 8

# Prefer narrative reports over routine ownership forms so the debate sees
# actual filing text rather than a list of Form 4 accessions.
SNAPSHOT_FILING_FORMS = (
    "10-K", "10-K/A",
    "10-Q", "10-Q/A",
    "20-F", "20-F/A",
    "8-K", "8-K/A",
)


# ---------------------------------------------------------------------------
# Financial fact helpers
# ---------------------------------------------------------------------------

_METRIC_TO_CANONICAL = {
    "revenue": "revenue_current",
    "revenues": "revenue_current",
    "sales": "revenue_current",
    "gross profit": "gross_profit",
    "cogs": "cogs",
    "cost of revenue": "cogs",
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
    "stockholders equity": "equity",
    "invested capital": "invested_capital",
    "investedcapital": "invested_capital",
    "nopat": "nopat",
    "operating cash flow": "operating_cash_flow",
    "operating cashflow": "operating_cash_flow",
    "cash from operations": "operating_cash_flow",
    "capex": "capex",
    "capital expenditure": "capex",
    "capital expenditures": "capex",
    "price": "price",
    "market price": "price",
    "market cap": "market_cap",
}


def canonical_metric_key(metric_name: str) -> str:
    metric = (metric_name or "").lower().strip()
    return _METRIC_TO_CANONICAL.get(metric, metric.replace(" ", "_"))


def _facts_to_calculator_inputs(facts_rows: list[FinancialFact]) -> dict[str, Any]:
    """Return the dict expected by ``financial_engine.calculator.compute_all``.

    Delegates to the shared, auditable selector so the API, snapshots and
    debate pipeline all use the same annual-period and tag-priority rules.
    """
    from financial_data.fact_selection import calculator_inputs

    return calculator_inputs(facts_rows)


# ---------------------------------------------------------------------------
# Snapshot builder
# ---------------------------------------------------------------------------

async def build_research_snapshot(
    db: AsyncSession,
    company_id: uuid.UUID,
    model_version: str,
    prompt_version: str = "v1.0",
    as_of: datetime | None = None,
) -> ResearchSnapshot:
    """Build, persist (flush), and return an immutable research snapshot.

    ``as_of`` implements historical replay (Phase 6): only financial facts and
    filings that were publicly available by that cutoff are captured, so a
    replayed analysis can never silently see later information.  The cutoff is
    stored on the snapshot itself.

    The caller owns the transaction and must commit the session.
    """
    company = await db.get(Company, company_id)
    if company is None:
        raise ValueError(f"Company {company_id} not found in database.")

    ticker_result = await db.execute(
        select(Security)
        .where(Security.company_id == company_id)
        .order_by(Security.is_primary.desc(), Security.ticker.asc())
        .limit(1)
    )
    security = ticker_result.scalar_one_or_none()

    company_profile = {
        "id": str(company.id),
        "cik": company.cik,
        "name": company.name,
        "sector": company.sector,
        "industry": company.industry,
        "hq": company.hq,
        "exchange": company.exchange,
        "ticker": security.ticker if security else None,
    }

    # -- Financial facts ----------------------------------------------------
    fact_stmt = (
        select(FinancialFact)
        .where(FinancialFact.company_id == company_id)
        .order_by(FinancialFact.period_end.desc(), FinancialFact.retrieval_timestamp.desc())
    )
    if as_of is not None:
        fact_stmt = fact_stmt.where(FinancialFact.retrieval_timestamp <= as_of)
    fact_result = await db.execute(fact_stmt)
    facts_rows = list(fact_result.scalars().all())

    financial_facts: Dict[str, Any] = {}
    for fact in facts_rows:
        if fact.metric_name in financial_facts:
            continue  # keep the most recent period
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
            "filing_id": str(fact.filing_id) if fact.filing_id else None,
        }

    # -- Deterministic calculations ----------------------------------------
    calculations: Dict[str, Any] = {}
    if facts_rows:
        try:
            from financial_engine.calculator import compute_all

            for result in compute_all(_facts_to_calculator_inputs(facts_rows)):
                calculations[result.formula_id] = {
                    "metric_name": result.metric_name,
                    "result": float(result.result) if result.result is not None else None,
                    "unit": result.unit,
                    "error_code": result.error_code,
                    "formula_description": result.formula_description,
                    "period_start": result.period_start.isoformat() if result.period_start else None,
                    "period_end": result.period_end.isoformat() if result.period_end else None,
                }
        except Exception as exc:  # noqa: BLE001 - a bad ratio must not block the debate
            logger.warning("Ratio computation failed for snapshot: %s", exc, exc_info=True)

    # -- Latest filings and their parsed sections ---------------------------
    filing_stmt = (
        select(Filing)
        .where(
            Filing.company_id == company_id,
            Filing.form_type.in_(SNAPSHOT_FILING_FORMS),
        )
        .order_by(Filing.filing_date.desc())
        .limit(MAX_SNAPSHOT_FILINGS)
    )
    if as_of is not None:
        # A filing is only knowable after it was filed; use the filing date as
        # the public-availability cutoff.
        filing_stmt = filing_stmt.where(Filing.filing_date <= as_of.date())
    filing_result = await db.execute(filing_stmt)
    filings = list(filing_result.scalars().all())

    if not filings:
        # Some issuers only have foreign/other form types; fall back to the
        # newest filings so a snapshot is still produced.
        fallback_stmt = (
            select(Filing)
            .where(Filing.company_id == company_id)
            .order_by(Filing.filing_date.desc())
            .limit(MAX_SNAPSHOT_FILINGS)
        )
        if as_of is not None:
            fallback_stmt = fallback_stmt.where(Filing.filing_date <= as_of.date())
        filings = list((await db.execute(fallback_stmt)).scalars().all())

    filings_json: List[Dict[str, Any]] = []
    evidence_references: List[Dict[str, Any]] = []
    remaining_chars = 120_000  # total snapshot budget

    for filing in filings:
        section_result = await db.execute(
            select(FilingSection)
            .where(FilingSection.filing_id == filing.id)
            .order_by(FilingSection.section_name.asc())
        )
        section_rows = list(section_result.scalars().all())

        sections: List[Dict[str, Any]] = []
        for section in section_rows:
            if remaining_chars <= 0:
                break
            text = section.section_text or ""
            capped = text[: min(MAX_SNAPSHOT_SECTION_CHARS, remaining_chars)]
            remaining_chars -= len(capped)
            sections.append(
                {
                    "id": str(section.id),
                    "section_name": section.section_name,
                    "item_number": None,
                    "text": capped,
                    "word_count": section.word_count,
                    "truncated": len(capped) < len(text),
                }
            )
            evidence_references.append(
                {
                    "filing_id": str(filing.id),
                    "accession_number": filing.accession_number,
                    "form_type": filing.form_type,
                    "section_name": section.section_name,
                    "source_url": filing.document_url,
                }
            )

        filings_json.append(
            {
                "id": str(filing.id),
                "accession_number": filing.accession_number,
                "form_type": filing.form_type,
                "filing_date": filing.filing_date.isoformat() if filing.filing_date else None,
                "period_of_report": (
                    filing.period_of_report.isoformat() if filing.period_of_report else None
                ),
                "document_url": filing.document_url,
                "sections": sections,
            }
        )

    # Data version: the newest retrieval timestamp across facts and filings.
    retrieval_times = [f.retrieval_timestamp for f in facts_rows if f.retrieval_timestamp]
    retrieval_times += [f.retrieval_timestamp for f in filings if f.retrieval_timestamp]
    data_version = (
        max(retrieval_times).isoformat()
        if retrieval_times
        else datetime.now(timezone.utc).isoformat()
    )

    snapshot = ResearchSnapshot(
        snapshot_id=uuid.uuid4(),
        company_id=company_id,
        created_at=datetime.now(timezone.utc),
        model_version=model_version,
        prompt_version=prompt_version,
        data_version=data_version,
        as_of=as_of,
        company_profile_json=company_profile,
        financial_facts_json=financial_facts,
        calculations_json=calculations,
        filings_json=filings_json,
        evidence_references_json=evidence_references,
        immutability_version=1,
    )
    db.add(snapshot)
    await db.flush()

    logger.info(
        "Built research snapshot %s for company %s (%d facts, %d filings, %d sections)",
        snapshot.snapshot_id,
        company_id,
        len(financial_facts),
        len(filings_json),
        len(evidence_references),
    )
    return snapshot


# ---------------------------------------------------------------------------
# Prompt-context formatting
# ---------------------------------------------------------------------------

# Metric-name keywords that matter most to an investment debate.  Lower rank
# wins when the prompt budget can only include a subset of the reported facts.
_METRIC_PRIORITY = (
    "revenue",
    "net income",
    "gross profit",
    "operating income",
    "eps",
    "earnings per share",
    "operating cash flow",
    "cash from operations",
    "capital expenditure",
    "capex",
    "total assets",
    "total liabilities",
    "equity",
    "stockholders equity",
    "cash and cash equivalents",
    "long-term debt",
    "long term debt",
    "total debt",
)


def _metric_priority(metric: str) -> int:
    # Normalise so XBRL tags ("NetIncomeLoss") and labels ("Net income") match
    # the same keywords.
    lowered = re.sub(r"[^a-z0-9]", "", (metric or "").lower())
    for rank, keyword in enumerate(_METRIC_PRIORITY):
        if re.sub(r"[^a-z0-9]", "", keyword) in lowered:
            return rank
    return len(_METRIC_PRIORITY)


def format_financial_facts(snapshot: ResearchSnapshot, *, max_chars: int = 20_000) -> str:
    """Render the snapshot's financial facts as compact prompt text."""
    facts = snapshot.financial_facts_json or {}
    calculations = snapshot.calculations_json or {}

    if not facts and not calculations:
        return "No financial facts or calculated ratios were available in this snapshot."

    lines: List[str] = []
    ordered = sorted(
        facts.items(), key=lambda item: (_metric_priority(item[0]), item[0])
    )
    for metric, payload in ordered[:120]:
        value = payload.get("value") if isinstance(payload, dict) else None
        unit = payload.get("unit") if isinstance(payload, dict) else None
        period = payload.get("period_end") if isinstance(payload, dict) else None
        fiscal_year = payload.get("fiscal_year") if isinstance(payload, dict) else None
        suffix = []
        if period:
            suffix.append(f"period end {period}")
        if fiscal_year:
            suffix.append(f"FY{fiscal_year}")
        suffix_text = f" ({', '.join(suffix)})" if suffix else ""
        lines.append(f"- {metric}: {value} {unit or ''}{suffix_text}")

    if calculations:
        lines.append("")
        lines.append("Deterministic ratios:")
        for formula_id, payload in list(calculations.items())[:40]:
            result = payload.get("result") if isinstance(payload, dict) else None
            error = payload.get("error_code") if isinstance(payload, dict) else None
            unit = payload.get("unit") if isinstance(payload, dict) else None
            if result is None:
                lines.append(f"- {formula_id}: unavailable ({error or 'no result'})")
            else:
                lines.append(f"- {formula_id}: {result} {unit or ''}")

    text = "\n".join(lines)
    return text[:max_chars]


def format_filing_sections(snapshot: ResearchSnapshot, *, max_chars: int = 48_000) -> str:
    """Render filing sections as ``<source_document>`` blocks for the agents."""
    from agents.claude_client import wrap_in_source_document

    # Narrative sections that carry the strongest evidence for an investment
    # debate should be rendered before alphabetical also-rans.
    def _priority(name: str) -> int:
        lowered = (name or "").lower()
        if "management" in lowered and "discussion" in lowered:
            return 0
        if "financial statements" in lowered:
            return 1
        if "risk factor" in lowered:
            return 2
        if "business" in lowered:
            return 3
        return 4

    filings = snapshot.filings_json or []
    blocks: List[str] = []
    remaining = max_chars

    for filing in filings:
        sections = filing.get("sections") or []
        if not sections:
            continue
        body_parts: List[str] = []
        for section in sorted(
            sections,
            key=lambda item: (
                _priority(str(item.get("section_name") or "")),
                str(item.get("section_name") or ""),
            ),
        ):
            if remaining <= 0:
                break
            heading = section.get("section_name") or "Section"
            item = section.get("item_number")
            heading = f"{heading} (Item {item})" if item else heading
            text = section.get("text") or ""
            text = text[: max(0, remaining)]
            remaining -= len(text)
            body_parts.append(f"\n### {heading}\n{text}")
        if body_parts:
            blocks.append(
                wrap_in_source_document(
                    filing.get("accession_number") or "unknown",
                    filing.get("form_type") or "filing",
                    "".join(body_parts),
                )
            )

    if not blocks:
        return (
            "No parsed filing sections were available in this snapshot. "
            "Base the analysis only on the supplied financial facts and clearly "
            "state where evidence is insufficient."
        )
    return "\n\n".join(blocks)


def format_filing_references(snapshot: ResearchSnapshot) -> str:
    """Describe available filings/sections for the Auditor prompt."""
    filings = snapshot.filings_json or []
    if not filings:
        return "No filings were available in this snapshot."

    lines: List[str] = []
    for filing in filings:
        section_names = [
            section.get("section_name", "")
            for section in (filing.get("sections") or [])
            if section.get("section_name")
        ]
        lines.append(
            f"- Accession {filing.get('accession_number', '?')} "
            f"({filing.get('form_type', '?')}, filed {filing.get('filing_date', '?')})"
            + (f"; sections: {', '.join(section_names)}" if section_names else "")
        )
    return "\n".join(lines)


def snapshot_company(snapshot: ResearchSnapshot) -> Dict[str, Any]:
    return snapshot.company_profile_json or {}
