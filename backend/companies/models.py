"""
ORM models for the ``companies`` and ``securities`` tables.

Requirements
------------
- 1.3  Company CIK, ticker, exchange, and official name persisted on first select.
- 2.1  Company profile sourced from SEC EDGAR submissions data.
- 6.2  All ingested records include required metadata fields.
"""

import uuid

from sqlalchemy import (
    Boolean,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func
from sqlalchemy.types import TIMESTAMP

from database import Base


class Company(Base):
    """A publicly traded entity identified by a CIK and one or more tickers."""

    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
        default=uuid.uuid4,
    )
    cik: Mapped[str] = mapped_column(String(10), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    sector: Mapped[str | None] = mapped_column(Text, nullable=True)
    industry: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Headquarters location string (e.g. "Cupertino, CA")
    hq: Mapped[str | None] = mapped_column(Text, nullable=True)
    exchange: Mapped[str | None] = mapped_column(Text, nullable=True)
    # SEC ingestion lifecycle, surfaced by the company API so the UI can show
    # why a stock has no data instead of an empty page.
    ingestion_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="pending", default="pending"
    )
    ingestion_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_ingested_at: Mapped[TIMESTAMP | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[TIMESTAMP] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[TIMESTAMP] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    securities: Mapped[list["Security"]] = relationship(
        "Security", back_populates="company", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Company id={self.id} cik={self.cik} name={self.name!r}>"


class Security(Base):
    """A single ticker/exchange listing for a Company."""

    __tablename__ = "securities"
    __table_args__ = (
        UniqueConstraint("ticker", "exchange", name="uq_securities_ticker_exchange"),
    )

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
    ticker: Mapped[str] = mapped_column(String(20), nullable=False)
    exchange: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false", default=False)

    # Relationships
    company: Mapped["Company"] = relationship("Company", back_populates="securities")

    def __repr__(self) -> str:
        return f"<Security id={self.id} ticker={self.ticker} exchange={self.exchange}>"
