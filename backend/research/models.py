"""
ORM models for Phase 3 — research analyses, snapshots, agent runs, the
debate transcript, claims, evidence, verification results, and judge reports.

The models mirror the migrations in ``alembic/versions/0002_phase3_tables.py``
and are imported by ``alembic/env.py`` so autogenerate stays in sync.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func
from sqlalchemy.types import TIMESTAMP

from database import Base

# These imports are intentionally present even though the classes are only
# referenced by string in relationship()/ForeignKey() declarations below.
# SQLAlchemy resolves those strings lazily, when mappers are first configured;
# without importing the modules here, a process that imports
# ``research.models`` on its own (for example the claim extractor) fails with
# "expression 'Company' failed to locate a name".  They are also cycle-free:
# companies, filings, and theses never import research.
from companies.models import Company  # noqa: F401  (registers the mapper)
from filings.models import Filing  # noqa: F401  (registers the filings table)
from theses.models import ThesisVersion  # noqa: F401  (registers thesis_versions)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ModelVersion(Base):
    """Registry of model versions used for reproducibility (Phase 6)."""

    __tablename__ = "model_versions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid(), default=uuid.uuid4
    )
    version_name: Mapped[str] = mapped_column(Text, nullable=False)
    model_type: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false", default=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now()
    )


class ResearchSnapshot(Base):
    """Immutable point-in-time capture of a company's research inputs."""

    __tablename__ = "research_snapshots"

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid(), default=uuid.uuid4
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), default=_utcnow
    )
    model_version: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    data_version: Mapped[str] = mapped_column(Text, nullable=False)
    # Historical replay cutoff (Phase 6).  NULL means "as of build time".
    as_of: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    company_profile_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    financial_facts_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    calculations_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    filings_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    evidence_references_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    immutability_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1", default=1)

    company: Mapped["Company"] = relationship("Company", lazy="joined")  # type: ignore[name-defined]
    analyses: Mapped[list["ResearchAnalysis"]] = relationship(
        "ResearchAnalysis", back_populates="snapshot"
    )


class ResearchAnalysis(Base):
    """A single run of the Bull/Bear debate, audit, and judging pipeline."""

    __tablename__ = "research_analyses"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid(), default=uuid.uuid4
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    thesis_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("thesis_versions.id"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft", default="draft", index=True)
    model_version: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False, default="v1.0")
    data_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_snapshots.snapshot_id"), nullable=True, index=True
    )
    debate_config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    assessment: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), default=_utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)

    company: Mapped["Company"] = relationship("Company", lazy="joined")  # type: ignore[name-defined]
    snapshot: Mapped[ResearchSnapshot | None] = relationship(
        "ResearchSnapshot", back_populates="analyses"
    )
    agent_runs: Mapped[list["AgentRun"]] = relationship(
        "AgentRun", back_populates="analysis", cascade="all, delete-orphan"
    )
    debate_messages: Mapped[list["DebateMessage"]] = relationship(
        "DebateMessage", back_populates="analysis", cascade="all, delete-orphan"
    )
    claims: Mapped[list["Claim"]] = relationship(
        "Claim", back_populates="analysis", cascade="all, delete-orphan"
    )
    judge_reports: Mapped[list["JudgeReport"]] = relationship(
        "JudgeReport", back_populates="analysis", cascade="all, delete-orphan"
    )


class AgentRun(Base):
    """Execution record for one agent invocation (Bull, Bear, Auditor, Judge)."""

    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid(), default=uuid.uuid4
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_type: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    agent_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending", default="pending", index=True)
    model_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), default=_utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    exit_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    output_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    analysis: Mapped[ResearchAnalysis] = relationship(
        "ResearchAnalysis", back_populates="agent_runs"
    )


class DebateMessage(Base):
    """Append-only transcript of each stage of the debate."""

    __tablename__ = "debate_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid(), default=uuid.uuid4
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    round_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0", default=0)
    agent_type: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    agent_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), default=_utcnow
    )

    analysis: Mapped[ResearchAnalysis] = relationship(
        "ResearchAnalysis", back_populates="debate_messages"
    )


class Claim(Base):
    """A single verifiable statement extracted from an analyst output."""

    __tablename__ = "claims"
    __table_args__ = (
        UniqueConstraint("analysis_id", "claim_id", name="uq_claims_analysis_claim"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid(), default=uuid.uuid4
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    claim_id: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[str | None] = mapped_column(Text, nullable=True)
    support_evidence_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="pending", default="pending", index=True
    )
    auditor_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_runs.id"), nullable=True
    )
    judge_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    judge_disclaimer: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), default=_utcnow
    )

    analysis: Mapped[ResearchAnalysis] = relationship("ResearchAnalysis", back_populates="claims")
    evidence: Mapped[list["EvidenceReference"]] = relationship(
        "EvidenceReference", back_populates="claim", cascade="all, delete-orphan"
    )
    verification_results: Mapped[list["VerificationResult"]] = relationship(
        "VerificationResult", back_populates="claim", cascade="all, delete-orphan"
    )


class EvidenceReference(Base):
    """A link between a claim and the filing/section that supports or refutes it."""

    __tablename__ = "evidence_references"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid(), default=uuid.uuid4
    )
    claim_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("claims.id", ondelete="CASCADE"), nullable=False, index=True
    )
    accession_number: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    filing_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("filings.id"), nullable=True
    )
    section_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    item_number: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_value: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    extracted_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), default=_utcnow
    )

    claim: Mapped[Claim] = relationship("Claim", back_populates="evidence")


class VerificationResult(Base):
    """Auditor outcome for a claim. Append-only history per claim."""

    __tablename__ = "verification_results"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid(), default=uuid.uuid4
    )
    claim_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("claims.id", ondelete="CASCADE"), nullable=False, index=True
    )
    auditor_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_runs.id"), nullable=True
    )
    verified_against: Mapped[str] = mapped_column(Text, nullable=False, default="filing_section")
    comparison_value: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    period_check: Mapped[str | None] = mapped_column(Text, nullable=True)
    context_check: Mapped[str | None] = mapped_column(Text, nullable=True)
    contradictions: Mapped[list | None] = mapped_column(JSONB, nullable=True, default=list)
    result: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    justification: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), default=_utcnow
    )

    claim: Mapped[Claim] = relationship("Claim", back_populates="verification_results")


class JudgeReport(Base):
    """Final independent-judge verdict, score breakdown, and findings."""

    __tablename__ = "judge_reports"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid(), default=uuid.uuid4
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    judge_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_runs.id"), nullable=True
    )
    overall_score: Mapped[int] = mapped_column(Integer, nullable=False)
    accuracy_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reasoning_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counterargument_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uncertainty_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verdict: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    disclaimer_text: Mapped[str] = mapped_column(Text, nullable=False)
    key_findings: Mapped[list | None] = mapped_column(JSONB, nullable=True, default=list)
    written_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.now(), default=_utcnow
    )

    analysis: Mapped[ResearchAnalysis] = relationship(
        "ResearchAnalysis", back_populates="judge_reports"
    )


__all__ = [
    "ModelVersion",
    "ResearchSnapshot",
    "ResearchAnalysis",
    "AgentRun",
    "DebateMessage",
    "Claim",
    "EvidenceReference",
    "VerificationResult",
    "JudgeReport",
]
