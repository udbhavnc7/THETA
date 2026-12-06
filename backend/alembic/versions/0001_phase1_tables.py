"""Phase 1 tables: companies, securities, filings, filing_sections,
financial_facts, financial_calculations.

Revision ID: 0001
Revises:
Create Date: 2025-01-01 00:00:00.000000

Requirements: 6.2, 3.3, 4.5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "0001"
down_revision: str | None = None
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # companies                                                           #
    # ------------------------------------------------------------------ #
    op.create_table(
        "companies",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        # CIK is the SEC's canonical company identifier — must be unique.
        sa.Column("cik", sa.String(10), unique=True, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("sector", sa.Text, nullable=True),
        sa.Column("industry", sa.Text, nullable=True),
        sa.Column("hq", sa.Text, nullable=True),
        sa.Column("exchange", sa.Text, nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_companies_cik", "companies", ["cik"], unique=True)

    # ------------------------------------------------------------------ #
    # securities                                                          #
    # ------------------------------------------------------------------ #
    op.create_table(
        "securities",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ticker", sa.String(20), nullable=False),
        sa.Column("exchange", sa.Text, nullable=True),
        sa.Column(
            "is_primary",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.UniqueConstraint("ticker", "exchange", name="uq_securities_ticker_exchange"),
    )
    op.create_index("ix_securities_company_id", "securities", ["company_id"])
    # Support fast ticker lookups (e.g. Requirement 1.5 — uppercase ticker search)
    op.create_index("ix_securities_ticker", "securities", ["ticker"])

    # ------------------------------------------------------------------ #
    # filings                                                             #
    # ------------------------------------------------------------------ #
    op.create_table(
        "filings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("accession_number", sa.String(25), unique=True, nullable=False),
        sa.Column("form_type", sa.String(20), nullable=False),
        sa.Column("filing_date", sa.Date, nullable=False),
        sa.Column("period_of_report", sa.Date, nullable=True),
        sa.Column("document_url", sa.Text, nullable=True),
        sa.Column("ingested_at", sa.TIMESTAMP(timezone=True), nullable=True),
        # Requirement 6.6: retrieval timestamp for every ingested document
        sa.Column(
            "retrieval_timestamp",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_filings_company_id", "filings", ["company_id"])
    op.create_index("ix_filings_accession_number", "filings", ["accession_number"], unique=True)
    op.create_index("ix_filings_form_type", "filings", ["form_type"])
    # Support date-range queries for the Filing Explorer and Historical Replay
    op.create_index("ix_filings_filing_date", "filings", ["filing_date"])

    # ------------------------------------------------------------------ #
    # filing_sections                                                     #
    # ------------------------------------------------------------------ #
    op.create_table(
        "filing_sections",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "filing_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("filings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("section_name", sa.Text, nullable=False),
        sa.Column("section_text", sa.Text, nullable=True),
        sa.Column("word_count", sa.Integer, nullable=True),
    )
    op.create_index("ix_filing_sections_filing_id", "filing_sections", ["filing_id"])

    # ------------------------------------------------------------------ #
    # financial_facts                                                     #
    # ------------------------------------------------------------------ #
    # Requirement 6.2: all ingested facts include the full set of metadata.
    # Requirement 3.3: metric name, XBRL tag, value, unit, period, accession
    #                  number (via filing_id FK), and source URL are all stored.
    op.create_table(
        "financial_facts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id"),
            nullable=False,
        ),
        sa.Column("metric_name", sa.Text, nullable=False),
        sa.Column("xbrl_tag", sa.Text, nullable=False),
        sa.Column("value", sa.Numeric, nullable=False),
        sa.Column("unit", sa.Text, nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("fiscal_year", sa.Integer, nullable=True),
        sa.Column("fiscal_quarter", sa.Integer, nullable=True),
        sa.Column(
            "filing_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("filings.id"),
            nullable=True,
        ),
        sa.Column("source_url", sa.Text, nullable=True),
        # Requirement 6.2: publication timestamp from EDGAR
        sa.Column("publication_timestamp", sa.TIMESTAMP(timezone=True), nullable=True),
        # Requirement 6.6: when this platform retrieved the fact
        sa.Column(
            "retrieval_timestamp",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        # Requirement 3.4: flag when a later filing restates this value
        sa.Column(
            "restated",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.create_index("ix_financial_facts_company_id", "financial_facts", ["company_id"])
    op.create_index("ix_financial_facts_filing_id", "financial_facts", ["filing_id"])
    op.create_index("ix_financial_facts_metric_name", "financial_facts", ["metric_name"])
    # Composite index to support period-range queries across a company's facts
    op.create_index(
        "ix_financial_facts_company_period",
        "financial_facts",
        ["company_id", "period_end"],
    )

    # ------------------------------------------------------------------ #
    # financial_calculations                                              #
    # ------------------------------------------------------------------ #
    # Requirement 4.5: formula_id, input_fact_ids, result, unit, timestamp.
    # error_code stores DIV_ZERO | MISSING_INPUT | PERIOD_MISMATCH when
    # result is NULL (Requirements 4.3, 4.4).
    op.create_table(
        "financial_calculations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id"),
            nullable=False,
        ),
        sa.Column("metric_name", sa.Text, nullable=False),
        sa.Column("formula_id", sa.Text, nullable=False),
        # NULL when calculation is not possible (DIV_ZERO, MISSING_INPUT, etc.)
        sa.Column("result", sa.Numeric, nullable=True),
        sa.Column("unit", sa.Text, nullable=True),
        sa.Column("period_start", sa.Date, nullable=True),
        sa.Column("period_end", sa.Date, nullable=True),
        # JSON array of financial_facts UUIDs consumed by this calculation
        sa.Column("input_fact_ids", postgresql.JSONB, nullable=True),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "filing_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("filings.id"),
            nullable=True,
        ),
        sa.Column("error_code", sa.Text, nullable=True),
    )
    op.create_index(
        "ix_financial_calculations_company_id", "financial_calculations", ["company_id"]
    )
    op.create_index(
        "ix_financial_calculations_filing_id", "financial_calculations", ["filing_id"]
    )
    op.create_index(
        "ix_financial_calculations_metric_name", "financial_calculations", ["metric_name"]
    )
    # Composite index for period-range queries (e.g. all ratios for a company over time)
    op.create_index(
        "ix_financial_calculations_company_period",
        "financial_calculations",
        ["company_id", "period_end"],
    )


def downgrade() -> None:
    # Drop in reverse creation order to respect FK constraints.
    op.drop_table("financial_calculations")
    op.drop_table("financial_facts")
    op.drop_table("filing_sections")
    op.drop_table("filings")
    op.drop_table("securities")
    op.drop_table("companies")
