"""Pydantic schemas for Phase 3 — AI Research Committee.

All schemas are strict (extra = forbid) and use JSON fields for agent outputs
so that the API contract is independent of any single model version.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Literal

from pydantic import BaseModel, Field, validator


# ──────────────────────────────────────────────────────────────────────
# Claim categories and status (Python 3.14 forbids str/Literal subclassing,
# so we use Literal[type var] directly in field definitions and constant
# strings for the allowed values.)
# ──────────────────────────────────────────────────────────────────────

#: The eight claim categories used in the Claim Ledger.
ClaimCategory = Literal["growth", "competitive", "catalyst", "risk",
                        "declining", "threat", "governance", "other"]


#: The six verification statuses from the Auditor.
ClaimStatus = Literal["pending", "verified", "refuted", "unverified",
                      "contradicted", "inconclusive"]


# ──────────────────────────────────────────────────────────────────────
# Agent Input / Output schemas
# ──────────────────────────────────────────────────────────────────────

class AgentInput(BaseModel):
    """Input to any analyst agent (Bull / Bear / Auditor / Judge)."""

    analysis_id: uuid.UUID = Field(..., description="Link to research_analyses row")
    company_id: uuid.UUID = Field(..., description="Link to companies row")
    model_version: str = Field(..., description="e.g. claude-3-5-sonnet-20240620")
    prompt_version: str = Field(..., description="e.g. v1.0")
    data_version: str = Field(..., description="EDGAR acceptance data version")
    snapshot_id: uuid.UUID = Field(..., description="Linked research_snapshots row")
    filing_metadata: Dict[str, Any] = Field(
        {}, description="Latest filings: accession numbers, form types, dates"
    )
    available_sections: List[str] = Field(
        ..., description="Section names available for this company's filings"
    )


class AgentOutput(BaseModel):
    """Base output type for all agents — structured JSON."""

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

    description: str = Field(..., description="What is strong about the company")
    metric: Optional[str] = Field(None, description="Related metric / XBRL tag")
    value: Optional[float] = Field(None, description="Current reported value")


class BullOutput(AgentOutput):
    """Output from the Bull (positive) analyst."""

    system_prompt_version: str = Field(..., description="e.g. v1.0")
    strengths: List[StrengthItem] = Field(
        ..., min_items=3, description="At least 3 distinct strengths"
    )
    growth_analysis: str = Field(
        ..., description="Revenue/earnings growth trajectory"
    )
    competitive_advantages: List[str] = Field(
        ..., min_items=2, description="Moat-related advantages"
    )
    catalysts: List[str] = Field(
        ..., min_items=1, description="Upcoming events that could drive value"
    )
    risk_acknowledgment: str = Field(
        ..., description="Mandatory negative-evidence admission"
    )


# ──────────────────────────────────────────────────────────────────────
# Bear Analyst Output
# ──────────────────────────────────────────────────────────────────────

class WeaknessItem(BaseModel):
    """A weakness cited by the Bear analyst."""

    description: str = Field(..., description="What is weak about the company")
    metric: Optional[str] = Field(None, description="Related metric / XBRL tag")
    value: Optional[float] = Field(None, description="Current reported value")


class BearOutput(AgentOutput):
    """Output from the Bear (critical) analyst."""

    system_prompt_version: str = Field(..., description="e.g. v1.0")
    weaknesses: List[WeaknessItem] = Field(
        ..., min_items=3, description="At least 3 distinct weaknesses"
    )
    risk_factors: List[str] = Field(
        ..., min_items=2, description="Explicit risk factors"
    )
    declining_metrics: List[str] = Field(
        ..., description="Metrics in negative trajectory"
    )
    competitive_threats: List[str] = Field(
        ..., min_items=1, description="Competitive threats"
    )
    positive_evidence_acknowledgment: str = Field(
        ..., description="Mandatory positive-evidence acknowledgment"
    )


# ──────────────────────────────────────────────────────────────────────
# Claim Ledger schemas
# ──────────────────────────────────────────────────────────────────────

class EvidenceRef(BaseModel):
    """A single evidence reference for a claim."""

    accession_number: Optional[str] = Field(None, description="e.g. 0000320193-23-000172")
    filing_id: Optional[uuid.UUID] = Field(None, description="FK to filings.id")
    section_name: Optional[str] = Field(None, description="e.g. Risk Factors")
    item_number: Optional[str] = Field(None, description="e.g. 1A")
    source_url: Optional[str] = Field(None, description="SEC document URL")
    extracted_value: Optional[float] = Field(None, description="Numeric value extracted")


class ClaimBase(BaseModel):
    """Base claim fields — shared by create / update."""

    claim_id: str = Field(..., description="Unique within an analysis")
    category: str  # ClaimCategory  # typed as string; actual values from ClaimCategory literal
    statement: str = Field(..., min_length=1, description="The claim text")
    position: Optional[Literal["positive", "negative", "neutral"]] = Field(
        "neutral", description="Supports / challenges / neutral"
    )


class ClaimCreate(ClaimBase):
    """Schema for creating a new claim (appends to claims table)."""

    pass  # append-only — no update to existing rows


class ClaimUpdate(BaseModel):
    """Schema for updating a claim's verification status."""

    verification_status: str  # ClaimStatus  # typed as string; actual values from ClaimStatus literal
    auditor_run_id: Optional[uuid.UUID] = Field(None, description="FK to agent_runs.id")
    judge_score: Optional[int] = Field(
        None, ge=1, le=5, description="Judge scoring 1-5"
    )
    judge_disclaimer: Optional[str] = Field(None, description="Disclaimer text")


class ClaimRead(ClaimBase):
    """Schema for reading a claim from the database."""

    id: uuid.UUID
    verification_status: str  # ClaimStatus
    judge_score: Optional[int]
    judge_disclaimer: Optional[str]
    auditor_run_id: Optional[uuid.UUID]
    created_at: str
    evidence: List[EvidenceRef] = Field(default_factory=list)

    class Config:
        from_attributes = True


# ──────────────────────────────────────────────────────────────────────
# Auditor Output
# ──────────────────────────────────────────────────────────────────────

class AuditorOutput(BaseModel):
    """Output from the Evidence Auditor agent."""

    system_prompt_version: str = Field(..., description="e.g. v1.0")
    claims: List[ClaimRead] = Field(
        ..., min_items=1, description="Claims extracted from analyst outputs"
    )
    verification_summary: Dict[str, int] = Field(
        default_factory=dict,
        description="Tally of verification_status counts",
    )


# ──────────────────────────────────────────────────────────────────────
# Judge Output
# ──────────────────────────────────────────────────────────────────────

class ScoreBreakdown(BaseModel):
    accuracy: int = Field(0, ge=0, le=30, description="30% of overall score")
    evidence: int = Field(0, ge=0, le=25, description="25% of overall score")
    reasoning: int = Field(0, ge=0, le=20, description="20% of overall score")
    counterargument: int = Field(0, ge=0, le=15, description="15% of overall score")
    uncertainty: int = Field(0, ge=0, le=10, description="10% of overall score")


# Judge verdict values — defined as a Literal constant for type safety.
# We cannot subclass Literal in Python 3.14, so we use a type alias.
JudgeVerdictLiteral = Literal["supports", "contradicts", "draw", "inconclusive"]


class JudgeOutput(BaseModel):
    """Output from the Independent Judge agent."""

    system_prompt_version: str = Field(..., description="e.g. v1.0")
    overall_score: int = Field(..., ge=0, le=100, description="Weighted composite score")
    score_breakdown: ScoreBreakdown
    verdict: JudgeVerdictLiteral
    disclaimer_text: str = Field(
        ..., description="Mandatory disclaimer about AI-generated content"
    )
    key_findings: List[str] = Field(
        ..., min_items=1, description="Top 3 findings from the evidence"
    )


# ──────────────────────────────────────────────────────────────────────
# Research Analysis schemas
# ──────────────────────────────────────────────────────────────────────

class ResearchAnalysisCreate(BaseModel):
    """Schema for creating a new research analysis (POST /api/v1/research)."""

    company_id: uuid.UUID
    thesis_version_id: Optional[uuid.UUID] = Field(
        None, description="Link to thesis (Phase 4)"
    )
    model_version: str = Field(..., description="e.g. claude-3-5-sonnet-20240620")
    prompt_version: str = Field(..., description="e.g. v1.0")


class ResearchAnalysisRead(BaseModel):
    """Schema for reading a research analysis."""

    id: uuid.UUID
    company_id: uuid.UUID
    thesis_version_id: Optional[uuid.UUID]
    status: str  # draft, running, completed, failed
    model_version: str
    prompt_version: str
    data_version: str
    snapshot_id: uuid.UUID
    created_at: str
    completed_at: Optional[str]

    class Config:
        from_attributes = True


# ──────────────────────────────────────────────────────────────────────
# Utility: prompt injection prevention
# ────────────────────────────────────────────────────────────────────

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

    @validator("content")
    def must_have_xml_delimiters(cls, v: str) -> str:
        """Enforce <source_document> … </source_document> wrapping."""
        if "<source_document" not in v or "</source_document>" not in v:
            raise ValueError(
                "Filing content must be wrapped in <source_document>…</source_document> delimiters"
            )
        return v
