"""Phase 3 tables: research snapshots/analyses, agent runs, debate messages,
claims, evidence references, verification results, judge reports, and the
model-version registry.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06 00:00:00.000000

Ordering note
-------------
``research_analyses.thesis_version_id`` points at the Phase 4
``thesis_versions`` table, which is created by migration 0003.  The foreign key
is deliberately added at the end of 0003 rather than here; creating it in this
migration would fail on a fresh database.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def _uuid_pk(column: str = "id") -> sa.Column:
    return sa.Column(
        column,
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
        nullable=False,
    )


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # model_versions                                                       #
    # ------------------------------------------------------------------ #
    op.create_table(
        "model_versions",
        _uuid_pk(),
        sa.Column("version_name", sa.Text, nullable=False),
        sa.Column("model_type", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_model_versions_is_active", "model_versions", ["is_active"])

    # ------------------------------------------------------------------ #
    # research_snapshots                                                   #
    # ------------------------------------------------------------------ #
    op.create_table(
        "research_snapshots",
        _uuid_pk("snapshot_id"),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("model_version", sa.Text, nullable=False),
        sa.Column("prompt_version", sa.Text, nullable=False),
        sa.Column("data_version", sa.Text, nullable=False),
        sa.Column("company_profile_json", postgresql.JSONB, nullable=False),
        sa.Column("financial_facts_json", postgresql.JSONB, nullable=False),
        sa.Column("calculations_json", postgresql.JSONB, nullable=False),
        sa.Column("filings_json", postgresql.JSONB, nullable=False),
        sa.Column("evidence_references_json", postgresql.JSONB, nullable=False),
        sa.Column("immutability_version", sa.Integer, nullable=False, server_default=sa.text("1")),
    )
    op.create_index("ix_research_snapshots_company_id", "research_snapshots", ["company_id"])
    op.create_index("ix_research_snapshots_created_at", "research_snapshots", ["created_at"])

    # ------------------------------------------------------------------ #
    # research_analyses                                                    #
    # ------------------------------------------------------------------ #
    op.create_table(
        "research_analyses",
        _uuid_pk(),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # FK to thesis_versions is added in migration 0003 (table created there).
        sa.Column("thesis_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'draft'")),
        sa.Column("model_version", sa.Text, nullable=False),
        sa.Column("prompt_version", sa.Text, nullable=False, server_default=sa.text("'v1.0'")),
        sa.Column("data_version", sa.Text, nullable=True),
        sa.Column(
            "snapshot_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("research_snapshots.snapshot_id"),
            nullable=True,
        ),
        sa.Column("debate_config", postgresql.JSONB, nullable=True),
        sa.Column("assessment", postgresql.JSONB, nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.create_index("ix_research_analyses_company_id", "research_analyses", ["company_id"])
    op.create_index("ix_research_analyses_status", "research_analyses", ["status"])
    op.create_index("ix_research_analyses_snapshot_id", "research_analyses", ["snapshot_id"])
    op.create_index("ix_research_analyses_thesis_version_id", "research_analyses", ["thesis_version_id"])

    # ------------------------------------------------------------------ #
    # agent_runs                                                           #
    # ------------------------------------------------------------------ #
    op.create_table(
        "agent_runs",
        _uuid_pk(),
        sa.Column(
            "analysis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("research_analyses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("agent_type", sa.Text, nullable=False),
        sa.Column("agent_name", sa.Text, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'pending'")),
        sa.Column("model_version", sa.Text, nullable=True),
        sa.Column("prompt_version", sa.Text, nullable=True),
        sa.Column("input_token_count", sa.Integer, nullable=True),
        sa.Column("output_token_count", sa.Integer, nullable=True),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("exit_code", sa.Text, nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("prompt_json", postgresql.JSONB, nullable=True),
        sa.Column("output_json", postgresql.JSONB, nullable=True),
    )
    op.create_index("ix_agent_runs_analysis_id", "agent_runs", ["analysis_id"])
    op.create_index("ix_agent_runs_agent_type", "agent_runs", ["agent_type"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])

    # ------------------------------------------------------------------ #
    # debate_messages                                                      #
    # ------------------------------------------------------------------ #
    op.create_table(
        "debate_messages",
        _uuid_pk(),
        sa.Column(
            "analysis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("research_analyses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stage", sa.Text, nullable=False),
        sa.Column("round_index", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("agent_type", sa.Text, nullable=False),
        sa.Column("agent_name", sa.Text, nullable=True),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("content_json", postgresql.JSONB, nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_debate_messages_analysis_id", "debate_messages", ["analysis_id"])
    op.create_index("ix_debate_messages_stage", "debate_messages", ["stage"])
    op.create_index("ix_debate_messages_agent_type", "debate_messages", ["agent_type"])

    # ------------------------------------------------------------------ #
    # claims                                                               #
    # ------------------------------------------------------------------ #
    op.create_table(
        "claims",
        _uuid_pk(),
        sa.Column(
            "analysis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("research_analyses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("claim_id", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=False),
        sa.Column("statement", sa.Text, nullable=False),
        sa.Column("position", sa.Text, nullable=True),
        sa.Column("support_evidence_json", postgresql.JSONB, nullable=True),
        sa.Column("verification_status", sa.Text, nullable=False, server_default=sa.text("'pending'")),
        sa.Column(
            "auditor_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_runs.id"),
            nullable=True,
        ),
        sa.Column("judge_score", sa.Integer, nullable=True),
        sa.Column("judge_disclaimer", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("analysis_id", "claim_id", name="uq_claims_analysis_claim"),
    )
    op.create_index("ix_claims_analysis_id", "claims", ["analysis_id"])
    op.create_index("ix_claims_category", "claims", ["category"])
    op.create_index("ix_claims_verification_status", "claims", ["verification_status"])

    # ------------------------------------------------------------------ #
    # evidence_references                                                  #
    # ------------------------------------------------------------------ #
    op.create_table(
        "evidence_references",
        _uuid_pk(),
        sa.Column(
            "claim_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("claims.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("accession_number", sa.Text, nullable=True),
        sa.Column(
            "filing_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("filings.id"),
            nullable=True,
        ),
        sa.Column("section_name", sa.Text, nullable=True),
        sa.Column("item_number", sa.Text, nullable=True),
        sa.Column("source_url", sa.Text, nullable=True),
        sa.Column("excerpt", sa.Text, nullable=True),
        sa.Column("evidence_type", sa.Text, nullable=True),
        sa.Column("extracted_value", sa.Numeric, nullable=True),
        sa.Column("extracted_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_evidence_references_claim_id", "evidence_references", ["claim_id"])
    op.create_index("ix_evidence_references_accession", "evidence_references", ["accession_number"])

    # ------------------------------------------------------------------ #
    # verification_results                                                 #
    # ------------------------------------------------------------------ #
    op.create_table(
        "verification_results",
        _uuid_pk(),
        sa.Column(
            "claim_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("claims.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "auditor_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_runs.id"),
            nullable=True,
        ),
        sa.Column("verified_against", sa.Text, nullable=False, server_default=sa.text("'filing_section'")),
        sa.Column("comparison_value", sa.Numeric, nullable=True),
        sa.Column("period_check", sa.Text, nullable=True),
        sa.Column("context_check", sa.Text, nullable=True),
        sa.Column("contradictions", postgresql.JSONB, nullable=True),
        sa.Column("result", sa.Text, nullable=False),
        sa.Column("justification", sa.Text, nullable=True),
        sa.Column("checked_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_verification_results_claim_id", "verification_results", ["claim_id"])
    op.create_index("ix_verification_results_result", "verification_results", ["result"])
    op.create_index("ix_verification_results_auditor_run_id", "verification_results", ["auditor_run_id"])

    # ------------------------------------------------------------------ #
    # judge_reports                                                        #
    # ------------------------------------------------------------------ #
    op.create_table(
        "judge_reports",
        _uuid_pk(),
        sa.Column(
            "analysis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("research_analyses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "judge_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_runs.id"),
            nullable=True,
        ),
        sa.Column("overall_score", sa.Integer, nullable=False),
        sa.Column("accuracy_score", sa.Integer, nullable=True),
        sa.Column("evidence_score", sa.Integer, nullable=True),
        sa.Column("reasoning_score", sa.Integer, nullable=True),
        sa.Column("counterargument_score", sa.Integer, nullable=True),
        sa.Column("uncertainty_score", sa.Integer, nullable=True),
        sa.Column("verdict", sa.Text, nullable=False),
        sa.Column("disclaimer_text", sa.Text, nullable=False),
        sa.Column("key_findings", postgresql.JSONB, nullable=True),
        sa.Column("written_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_judge_reports_analysis_id", "judge_reports", ["analysis_id"])
    op.create_index("ix_judge_reports_verdict", "judge_reports", ["verdict"])


def downgrade() -> None:
    op.drop_table("judge_reports")
    op.drop_table("verification_results")
    op.drop_table("evidence_references")
    op.drop_table("claims")
    op.drop_table("debate_messages")
    op.drop_table("agent_runs")
    op.drop_table("research_analyses")
    op.drop_table("research_snapshots")
    op.drop_table("model_versions")
