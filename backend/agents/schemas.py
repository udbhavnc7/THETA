"""Pydantic schemas for Phase 3 — the AI Research Committee.

The schemas are deliberately tolerant on *shape* (extra model output is
ignored) while keeping the enumerations strict.  This lets a free-tier model
such as Gemini return a slightly richer object without breaking the pipeline,
while still guaranteeing that every persisted status is a member of the
documented set.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ──────────────────────────────────────────────────────────────────────
# Enumerations
# ──────────────────────────────────────────────────────────────────────
# Plain classes with string constants are used instead of ``str``-mixin
# enums: they are attribute-accessible (``ClaimStatus.pending``), JSON
# serialisable, and safe on every supported Python version.

class ClaimCategory:
    """The eight claim categories used in the Claim Ledger."""

    growth = "growth"
    competitive = "competitive"
    catalyst = "catalyst"
    risk = "risk"
    declining = "declining"
    threat = "threat"
    governance = "governance"
    other = "other"
    ALL = (growth, competitive, catalyst, risk, declining, threat, governance, other)


class AuditorResult:
    """The six verification outcomes permitted by Requirement 10.6."""

    verified = "verified"
    refuted = "refuted"
    verified_refuted = "verified_refuted"
    unverified = "unverified"
    contradicted = "contradicted"
    inconclusive = "inconclusive"
    ALL = (verified, refuted, verified_refuted, unverified, contradicted, inconclusive)


class ClaimStatus:
    """Lifecycle status of a claim: pending, then one Auditor outcome."""

    pending = "pending"
    verified = AuditorResult.verified
    refuted = AuditorResult.refuted
    verified_refuted = AuditorResult.verified_refuted
    unverified = AuditorResult.unverified
    contradicted = AuditorResult.contradicted
    inconclusive = AuditorResult.inconclusive
    ALL = (pending,) + AuditorResult.ALL


class JudgeVerdict:
    """The four verdicts permitted by Requirement 11.3."""

    supports = "supports"
    contradicts = "contradicts"
    draw = "draw"
    inconclusive = "inconclusive"
    ALL = (supports, contradicts, draw, inconclusive)


ClaimCategoryLiteral = Literal[
    "growth", "competitive", "catalyst", "risk",
    "declining", "threat", "governance", "other",
]
ClaimStatusLiteral = Literal[
    "pending", "verified", "refuted", "verified_refuted",
    "unverified", "contradicted", "inconclusive",
]
JudgeVerdictLiteral = Literal["supports", "contradicts", "draw", "inconclusive"]


# ──────────────────────────────────────────────────────────────────────
# Agent Input / Output schemas
# ──────────────────────────────────────────────────────────────────────

class AgentInput(BaseModel):
    """Input to any analyst agent (Bull / Bear / Auditor / Judge)."""

    analysis_id: uuid.UUID = Field(..., description="Link to research_analyses row")
    company_id: uuid.UUID = Field(..., description="Link to companies row")
    model_version: str = Field(..., description="e.g. gemini-2.0-flash")
    prompt_version: str = Field(..., description="e.g. v1.0")
    data_version: str = Field(..., description="EDGAR acceptance data version")
    snapshot_id: uuid.UUID = Field(..., description="Linked research_snapshots row")
    filing_metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Latest filings: accession numbers, form types, dates",
    )
    available_sections: List[str] = Field(
        default_factory=list,
        description="Section names available for this company's filings",
    )


class AgentOutput(BaseModel):
    """Base output type for all agents — structured JSON."""

    model_config = ConfigDict(extra="ignore")

    formula_id: Optional[str] = Field(None, description="If a ratio was computed")
    confidence: Optional[float] = Field(None, ge=0.0, le=1.0)
    error_code: Optional[Literal["MISSING_INPUT", "DIV_ZERO", "PERIOD_MISMATCH"]] = Field(
        None, description="If computation failed"
    )


# ──────────────────────────────────────────────────────────────────────
# Bull Analyst Output
# ──────────────────────────────────────────────────────────────────────

class StrengthItem(BaseModel):
    """A strength cited by the Bull analyst."""

    model_config = ConfigDict(extra="ignore")

    description: str = Field(..., description="What is strong about the company")
    metric: Optional[str] = Field(None, description="Related metric / XBRL tag")
    value: Optional[float] = Field(None, description="Current reported value")


class BullOutput(AgentOutput):
    """Output from the Bull (positive) analyst."""

    strengths: List[StrengthItem] = Field(
        default_factory=list, description="Distinct strengths"
    )
    growth_analysis: str = Field("", description="Revenue/earnings growth trajectory")
    competitive_advantages: List[str] = Field(
        default_factory=list, description="Moat-related advantages"
    )
    catalysts: List[str] = Field(
        default_factory=list, description="Upcoming events that could drive value"
    )
    risk_acknowledgment: str = Field(
        "", description="Mandatory negative-evidence admission"
    )


# ──────────────────────────────────────────────────────────────────────
# Bear Analyst Output
# ──────────────────────────────────────────────────────────────────────

class WeaknessItem(BaseModel):
    """A weakness cited by the Bear analyst."""

    model_config = ConfigDict(extra="ignore")

    description: str = Field(..., description="What is weak about the company")
    metric: Optional[str] = Field(None, description="Related metric / XBRL tag")
    value: Optional[float] = Field(None, description="Current reported value")


class BearOutput(AgentOutput):
    """Output from the Bear (critical) analyst."""

    weaknesses: List[WeaknessItem] = Field(
        default_factory=list, description="Distinct weaknesses"
    )
    risk_factors: List[str] = Field(
        default_factory=list, description="Explicit risk factors"
    )
    declining_metrics: List[str] = Field(
        default_factory=list, description="Metrics in negative trajectory"
    )
    competitive_threats: List[str] = Field(
        default_factory=list, description="Competitive threats"
    )
    positive_evidence_acknowledgment: str = Field(
        "", description="Mandatory positive-evidence acknowledgment"
    )


# ──────────────────────────────────────────────────────────────────────
# Debate exchange schemas (rebuttal / closing)
# ──────────────────────────────────────────────────────────────────────

class RebuttalOutput(BaseModel):
    """A side's response to the opposing opening argument."""

    model_config = ConfigDict(extra="ignore")

    rebuttal_points: List[str] = Field(
        default_factory=list, description="Direct responses to the opponent's points"
    )
    concessions: List[str] = Field(
        default_factory=list,
        description="Opponent points this side accepts as valid",
    )
    revised_view: str = Field(
        "", description="How the side's view changed after the exchange"
    )


class ClosingOutput(BaseModel):
    """A side's closing argument after both rebuttals."""

    model_config = ConfigDict(extra="ignore")

    closing_statement: str = Field("", description="Final summary argument")
    strongest_points: List[str] = Field(
        default_factory=list, description="The strongest surviving points"
    )
    unresolved_questions: List[str] = Field(
        default_factory=list, description="Questions the evidence cannot answer"
    )


# ──────────────────────────────────────────────────────────────────────
# Claim Ledger schemas
# ──────────────────────────────────────────────────────────────────────

class EvidenceRef(BaseModel):
    """A single evidence reference for a claim."""

    model_config = ConfigDict(from_attributes=True)

    accession_number: Optional[str] = Field(None, description="e.g. 0000320193-23-000172")
    filing_id: Optional[uuid.UUID] = Field(None, description="FK to filings.id")
    section_name: Optional[str] = Field(None, description="e.g. Risk Factors")
    item_number: Optional[str] = Field(None, description="e.g. 1A")
    source_url: Optional[str] = Field(None, description="SEC document URL")
    excerpt: Optional[str] = Field(None, description="Supporting/contradicting excerpt")
    evidence_type: Optional[str] = Field(None, description="supporting | contradicting")
    extracted_value: Optional[float] = Field(None, description="Numeric value extracted")


class ClaimBase(BaseModel):
    """Base claim fields — shared by create / update."""

    claim_id: str = Field(..., description="Unique within an analysis")
    category: str = Field(ClaimCategory.other, description="One of the eight categories")
    statement: str = Field(..., min_length=1, description="The claim text")
    position: Optional[Literal["positive", "negative", "neutral"]] = Field(
        "neutral", description="Supports / challenges / neutral"
    )


class ClaimCreate(ClaimBase):
    """Schema for creating a new claim (appends to claims table)."""

    pass  # append-only — no update to existing rows


class ClaimUpdate(BaseModel):
    """Schema for updating a claim's verification status."""

    verification_status: str = ClaimStatus.pending
    auditor_run_id: Optional[uuid.UUID] = Field(None, description="FK to agent_runs.id")
    judge_score: Optional[int] = Field(
        None, ge=1, le=5, description="Judge scoring 1-5"
    )
    judge_disclaimer: Optional[str] = Field(None, description="Disclaimer text")


class ClaimRead(ClaimBase):
    """Schema for reading a claim from the database."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    analysis_id: uuid.UUID
    verification_status: str = ClaimStatus.pending
    judge_score: Optional[int] = None
    judge_disclaimer: Optional[str] = None
    auditor_run_id: Optional[uuid.UUID] = None
    created_at: Optional[datetime] = None
    evidence: List[EvidenceRef] = Field(default_factory=list)


# ──────────────────────────────────────────────────────────────────────
# Auditor Output
# ──────────────────────────────────────────────────────────────────────

class AuditorOutput(BaseModel):
    """Output from the Evidence Auditor agent."""

    system_prompt_version: str = "v1.0"
    claims: List[ClaimRead] = Field(default_factory=list)
    verification_summary: Dict[str, int] = Field(default_factory=dict)


# ──────────────────────────────────────────────────────────────────────
# Judge Output
# ──────────────────────────────────────────────────────────────────────

class ScoreBreakdown(BaseModel):
    model_config = ConfigDict(extra="ignore")

    accuracy: int = Field(0, ge=0, le=30, description="30% of overall score")
    evidence: int = Field(0, ge=0, le=25, description="25% of overall score")
    reasoning: int = Field(0, ge=0, le=20, description="20% of overall score")
    counterargument: int = Field(0, ge=0, le=15, description="15% of overall score")
    uncertainty: int = Field(0, ge=0, le=10, description="10% of overall score")


class JudgeOutput(BaseModel):
    """Output from the Independent Judge agent."""

    model_config = ConfigDict(extra="ignore")

    overall_score: int = Field(0, ge=0, le=100, description="Weighted composite score")
    score_breakdown: ScoreBreakdown = Field(default_factory=ScoreBreakdown)
    verdict: JudgeVerdictLiteral = JudgeVerdict.inconclusive
    disclaimer_text: str = Field(
        "This analysis was generated by AI for informational purposes only and "
        "does not constitute investment advice."
    )
    key_findings: List[str] = Field(default_factory=list)

    # Extended report fields (Requirement 11.3).  They are optional so that a
    # free-tier model returning only the core fields still validates.
    bull_score: Optional[int] = Field(None, ge=0, le=100)
    bear_score: Optional[int] = Field(None, ge=0, le=100)
    strongest_bull_argument: Optional[str] = None
    strongest_bear_argument: Optional[str] = None
    unsupported_claims: List[str] = Field(default_factory=list)
    contradicted_claims: List[str] = Field(default_factory=list)
    unresolved_questions: List[str] = Field(default_factory=list)
    financial_risks: List[str] = Field(default_factory=list)
    limitations: Optional[str] = None


# ──────────────────────────────────────────────────────────────────────
# Research Analysis schemas
# ──────────────────────────────────────────────────────────────────────

class ResearchAnalysisCreate(BaseModel):
    """Schema for creating a new research analysis (POST /api/v1/research)."""

    model_config = ConfigDict(extra="ignore")

    company_id: uuid.UUID
    thesis_version_id: Optional[uuid.UUID] = Field(
        None, description="Link to thesis version (Phase 4)"
    )
    as_of: Optional[datetime] = Field(
        None,
        description=(
            "Historical replay cutoff. Only facts/filings available by this "
            "timestamp are used; omit for current research."
        ),
    )
    model_version: Optional[str] = Field(
        None, description="Defaults to the configured provider's model"
    )
    prompt_version: str = Field("v1.0", description="Prompt version used for this run")


class ResearchAnalysisRead(BaseModel):
    """Schema for reading a research analysis."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    thesis_version_id: Optional[uuid.UUID] = None
    status: str  # draft, running, completed, failed
    model_version: str
    prompt_version: str
    data_version: Optional[str] = None
    snapshot_id: Optional[uuid.UUID] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


# ──────────────────────────────────────────────────────────────────────
# Utility: prompt injection prevention
# ──────────────────────────────────────────────────────────────────────

class SourceDocument(BaseModel):
    """Wrapper for filing content with XML delimiters (Requirement 3.4)."""

    accession_number: str
    form_type: str
    content: str = Field(
        ...,
        description="Filing content wrapped in <source_document>…</source_document>",
    )
    extraction_timestamp: str = Field(
        ..., description="ISO timestamp when content was fetched"
    )

    @field_validator("content")
    @classmethod
    def must_have_xml_delimiters(cls, v: str) -> str:
        """Enforce <source_document> … </source_document> wrapping."""
        if "<source_document" not in v or "</source_document>" not in v:
            raise ValueError(
                "Filing content must be wrapped in <source_document>…</source_document> delimiters"
            )
        return v
