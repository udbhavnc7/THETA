"""
ORM models for the ``financial_facts`` and ``financial_calculations`` tables.

Requirements
------------
- 3.3  Financial value records include metric name, XBRL tag, value, unit, period,
       accession number, and source document (Requirement 3.3).
- 4.5  Each Financial Calculation stored with formula ID, input fact references,
       computed value, unit, and timestamp (Requirement 4.5).
- 6.2  All ingested Financial Facts include the full set of metadata fields
       required by Requirement 6.2.
- 6.6  Retrieval timestamp recorded for every ingested document.
"""

import uuid

from sqlalchemy import Boolean, Date, ForeignKey, Integer, Numeric, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func
from sqlalchemy.types import TIMESTAMP

from database import Base


class FinancialFact(Base):
    """
    A single reported financial value extracted from an XBRL filing.

    Every field required by Requirement 6.2 is included.  The ``restated``
    flag is set when a later filing supersedes this value.
    """

    __tablename__ = "financial_facts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
        default=uuid.uuid4,
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id"),
        nullable=False,
        index=True,
    )
    # Human-readable metric name, e.g. "Revenue"
    metric_name: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    # Original XBRL taxonomy tag, e.g. "us-gaap/Revenues" (Requirement 6.5)
    xbrl_tag: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[Numeric] = mapped_column(Numeric, nullable=False)
    # Unit string, e.g. "USD", "shares"
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    # Reporting period (Requirement 6.2)
    period_start: Mapped[Date] = mapped_column(Date, nullable=False)
    period_end: Mapped[Date] = mapped_column(Date, nullable=False)
    fiscal_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fiscal_quarter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Source filing (nullable — some facts may come from standalone XBRL submissions)
    filing_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("filings.id"),
        nullable=True,
        index=True,
    )
    # Direct URL to the source EDGAR document (Requirement 6.2)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    # When EDGAR published this fact (Requirement 6.2)
    publication_timestamp: Mapped[TIMESTAMP | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    # When this platform retrieved the fact (Requirement 6.6)
    retrieval_timestamp: Mapped[TIMESTAMP] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    # True when a later filing restates this value (Requirement 3.4)
    restated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", default=False
    )

    def __repr__(self) -> str:
        return (
            f"<FinancialFact id={self.id} metric={self.metric_name!r}"
            f" period_end={self.period_end} value={self.value}>"
        )


class FinancialCalculation(Base):
    """
    A derived financial metric computed deterministically from FinancialFacts.

    Stores the formula identifier, the IDs of every input fact used, the
    computed result (or NULL if the calculation could not be performed), and
    the error code explaining why (Requirement 4.3, 4.4, 4.5).
    """

    __tablename__ = "financial_calculations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
        default=uuid.uuid4,
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id"),
        nullable=False,
        index=True,
    )
    # Human-readable metric name, e.g. "Gross Margin"
    metric_name: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    # Stable formula identifier, e.g. "gross_margin_v1" (Requirement 4.5)
    formula_id: Mapped[str] = mapped_column(Text, nullable=False)
    # NULL when the calculation could not be performed (Requirement 4.3)
    result: Mapped[Numeric | None] = mapped_column(Numeric, nullable=True)
    unit: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Period covered by this calculation
    period_start: Mapped[Date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[Date | None] = mapped_column(Date, nullable=True)
    # JSON array of FinancialFact UUIDs used as inputs (Requirement 4.2, 4.5)
    input_fact_ids: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    computed_at: Mapped[TIMESTAMP] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    # Optional link to the most recent relevant filing
    filing_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("filings.id"),
        nullable=True,
        index=True,
    )
    # Error code when result is NULL: DIV_ZERO | MISSING_INPUT | PERIOD_MISMATCH
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<FinancialCalculation id={self.id} metric={self.metric_name!r}"
            f" period_end={self.period_end} result={self.result}"
            f" error_code={self.error_code!r}>"
        )
