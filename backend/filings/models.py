"""
ORM models for the ``filings`` and ``filing_sections`` tables.

Requirements
------------
- 5.1  Filings listed with type, accession number, filing date, and reporting period.
- 5.3  Filing sections persisted with section name and text.
- 5.4  EDGAR accession number and filing date preserved for every document.
- 6.6  Retrieval timestamp recorded for every ingested document.
"""

import uuid

from sqlalchemy import Date, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func
from sqlalchemy.types import String, TIMESTAMP

from database import Base


class Filing(Base):
    """An official document submitted to the SEC (10-K, 10-Q, 8-K, etc.)."""

    __tablename__ = "filings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
        default=uuid.uuid4,
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # EDGAR accession number, e.g. "0000320193-23-000106"
    accession_number: Mapped[str] = mapped_column(
        String(25), unique=True, nullable=False, index=True
    )
    # Form type: 10-K, 10-Q, 8-K, 20-F, or amendment variants
    form_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    filing_date: Mapped[Date] = mapped_column(Date, nullable=False)
    period_of_report: Mapped[Date | None] = mapped_column(Date, nullable=True)
    document_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Timestamp when this filing was ingested into the platform
    ingested_at: Mapped[TIMESTAMP | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    # Timestamp when this record was last retrieved from EDGAR (Requirement 6.6)
    retrieval_timestamp: Mapped[TIMESTAMP] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    sections: Mapped[list["FilingSection"]] = relationship(
        "FilingSection", back_populates="filing", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return (
            f"<Filing id={self.id} accession={self.accession_number!r}"
            f" form={self.form_type!r}>"
        )


class FilingSection(Base):
    """
    A named section extracted from a filing document.

    Sections include MD&A, Risk Factors, Financial Statements, etc.
    """

    __tablename__ = "filing_sections"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
        default=uuid.uuid4,
    )
    filing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("filings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    section_name: Mapped[str] = mapped_column(Text, nullable=False)
    section_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    word_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Relationships
    filing: Mapped["Filing"] = relationship("Filing", back_populates="sections")

    def __repr__(self) -> str:
        return (
            f"<FilingSection id={self.id} name={self.section_name!r}"
            f" words={self.word_count}>"
        )
