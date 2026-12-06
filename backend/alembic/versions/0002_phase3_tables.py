"""Phase 3 tables: research_analyses, research_snapshots, agent_runs,
debate_messages, claims, evidence_references, verification_results,
judge_reports, model_versions.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # model_versions                                                       #
    # ---------------------------------------------------------------------------
    op.create_table(
        "model_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("version_name", sa.Text, nullable=False),
        sa.Column("model_type", sa.Text, nullable=False),  # e.g. "claude", "gpt"
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_model_versions_is_active", "model_versions", ["is_active"])

    # ------------------------------------------------------------------ #
    # research_analyses                                                    #
    # ---------------------------------------------------------------------------
    op.create_table(
        "research_analyses",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("thesis_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("draft")),
        sa.Column("model_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("prompt_version", sa.Text, nullable=False),
        sa.Column("data_version", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True), nullable=True),
        # JSON: debate config (stages, retries, agent versions)
        sa.Column("debate_config", postgresql.JSONB, nullable=True),
        # JSON: overall assessment summary
        sa.Column("assessment", postgresql.JSONB, nullable=True),
        # Row-level isolation: user_id who created this analysis
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_research_analyses_company_id", "research_analyses", ["company_id"])
    op.create_index("ix_research_analyses_status", "research_analyses", ["status"])
    op.create_index("ix_research_analyses_user_id", "research_analyses", ["user_id"])
    # FK: thesis_version_id references thesis_versions (Phase 4, created later)
    op.create_foreign_key(
        "fk_research_analyses_thesis_version",
        "research_analyses",
        "thesis_versions",
        ["thesis_version_id"],
        ["id"],
    )
    # FK: model_version_id references model_versions
    op.create_foreign_key(
        "fk_research_analyses_model_version",
        "research_analyses",
        "model_versions",
        ["model_version_id"],
        ["id"],
    )
    # FK: snapshot_id references research_snapshots
    op.create_foreign_key(
        "fk_research_analyses_snapshot",
        "research_analyses",
        "research_snapshots",
        ["snapshot_id"],
        ["id"],
    )

    # ------------------------------------------------------------------ #
    # research_snapshots                                                   #
    # ---------------------------------------------------------------------------
    op.create_table(
        "research_snapshots",
        sa.Column(
            "snapshot_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("model_version", sa.Text, nullable=False),
        sa.Column("prompt_version", sa.Text, nullable=False),
        sa.Column("data_version", sa.Text, nullable=False),
        sa.Column("company_profile_json", postgresql.JSONB, nullable=False),
        sa.Column("financial_facts_json", postgresql.JSONB, nullable=False),
        sa.Column("calculations_json", postgresql.JSONB, nullable=False),
        sa.Column("filings_json", postgresql.JSONB, nullable=False),
        sa.Column("evidence_references_json", postgresql.JSONB, nullable=False),
        # DB-level immutability guard (trigger enforced, Requirement 7.3)
        sa.Column("immutability_version", sa.Integer, nullable=False, server_default=sa.text("1")),
    )
    op.create_index("ix_research_snapshots_company_id", "research_snapshots", ["company_id"])
    op.create_index("ix_research_snapshots_created_at", "research_snapshots", ["created_at"])

    # ------------------------------------------------------------------ #
    # agent_runs                                                           #
    # ---------------------------------------------------------------------------
    op.create_table(
        "agent_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_type", sa.Text, nullable=False),  # "bull", "bear", "auditor", "judge"
        sa.Column("agent_name", sa.Text, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("pending")),
        sa.Column("input_token_count", sa.Integer, nullable=True),
        sa.Column("output_token_count", sa.Integer, nullable=True),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("exit_code", sa.Text, nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        # JSON: the prompt sent to the agent
        sa.Column("prompt_text", postgresql.JSONB, nullable=True),
        # JSON: the agent's structured output (validated via Pydantic schema)
        sa.Column("output_json", postgresql.JSONB, nullable=True),
        # FK to research_analyses
        sa.Column("analysis_id_fk", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_agent_runs_analysis_id", "agent_runs", ["analysis_id"])
    op.create_index("ix_agent_runs_agent_type", "agent_runs", ["agent_type"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])
    # FK
    op.create_foreign_key(
        "fk_agent_runs_analysis",
        "agent_runs",
        "research_analyses",
        ["analysis_id_fk"],
        ["id"],
    )

    # ------------------------------------------------------------------ #
    # debate_messages                                                      #
    # ---------------------------------------------------------------------------
    op.create_table(
        "debate_messages",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stage", sa.Text, nullable=False),  # "opening", "exchange", "rebuttal", "closing", "auditor", "judge"
        sa.Column("round_index", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("agent_type", sa.Text, nullable=False),  # "bull" | "bear" | "auditor" | "judge"
        sa.Column("agent_name", sa.Text, nullable=True),
        sa.Column("role", sa.Text, nullable=False),  # "opening" | "counter" | "rebuttal" | "closing" | "auditor" | "judge"
        sa.Column("content_json", postgresql.JSONB, nullable=False),  # structured output
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        # FK
        sa.Column("analysis_id_fk", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_debate_messages_analysis_id", "debate_messages", ["analysis_id"])
    op.create_index("ix_debate_messages_stage", "debate_messages", ["stage"])
    op.create_index("ix_debate_messages_agent_type", "debate_messages", ["agent_type"])
    # FK
    op.create_foreign_key(
        "fk_debate_messages_analysis",
        "debate_messages",
        "research_analyses",
        ["analysis_id_fk"],
        ["id"],
    )

    # ------------------------------------------------------------------ #
    # claims                                                               #
    # ---------------------------------------------------------------------------
    op.create_table(
        "claims",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("claim_id", sa.Text, nullable=False),  # unique claim identifier within analysis
        sa.Column("category", sa.Text, nullable=False),  # one of 8 categories
        sa.Column("statement", sa.Text, nullable=False),
        sa.Column("position", sa.Text, nullable=True),  # "positive" | "negative" | "neutral"
        sa.Column("support_evidence_json", postgresql.JSONB, nullable=True),  # references
        sa.Column("verification_status", sa.Text, nullable=True),  # one of 6 auditor values
        sa.Column("auditor_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("judge_score", sa.Integer, nullable=True),  # 1-5 or NULL
        sa.Column("judge_disclaimer", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        # FK
        sa.Column("analysis_id_fk", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_claims_analysis_id", "claims", ["analysis_id"])
    op.create_index("ix_claims_category", "claims", ["category"])
    op.create_index("ix_claims_verification_status", "claims", ["verification_status"])
    # FK: analysis
    op.create_foreign_key(
        "fk_claims_analysis",
        "claims",
        "research_analyses",
        ["analysis_id_fk"],
        ["id"],
    )
    # FK: auditor run
    op.create_foreign_key(
        "fk_claims_auditor",
        "claims",
        "agent_runs",
        ["auditor_run_id"],
        ["id"],
    )

    # ------------------------------------------------------------------ #
    # evidence_references                                                  #
    # ---------------------------------------------------------------------------
    op.create_table(
        "evidence_references",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("accession_number", sa.String(25), nullable=True),
        sa.Column("filing_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("section_name", sa.Text, nullable=True),
        sa.Column("item_number", sa.Text, nullable=True),
        sa.Column("source_url", sa.Text, nullable=True),
        sa.Column("extracted_value", sa.Numeric, nullable=True),
        sa.Column("extracted_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        # FK
        sa.Column("claim_id_fk", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_evidence_references_claim_id", "evidence_references", ["claim_id"])
    op.create_index("ix_evidence_references_accession", "evidence_references", ["accession_number"])
    # FK: claim
    op.create_foreign_key(
        "fk_evidence_references_claim",
        "evidence_references",
        "claims",
        ["claim_id_fk"],
        ["id"],
    )
    # FK: filing
    op.create_foreign_key(
        "fk_evidence_references_filing",
        "evidence_references",
        "filings",
        ["filing_id"],
        ["id"],
    )

    # ------------------------------------------------------------------ #
    # verification_results                                                 #
    # ---------------------------------------------------------------------------
    op.create_table(
        "verification_results",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("verified_against", sa.Text, nullable=False),  # e.g. "filing_section" | "external_data" | "another_claim"
        sa.Column("comparison_value", sa.Numeric, nullable=True),
        sa.Column("period_check", sa.Text, nullable=True),  # "pass" | "fail" | "n/a"
        sa.Column("context_check", sa.Text, nullable=True),  # "pass" | "fail" | "n/a"
        sa.Column("contradictions", postgresql.JSONB, nullable=True, default=[]),
        sa.Column("result", sa.Text, nullable=False),  # one of the 6 allowed values
        sa.Column("checked_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        # FK
        sa.Column("claim_id_fk", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_verification_results_claim_id", "verification_results", ["claim_id"])
    op.create_index("ix_verification_results_result", "verification_results", ["result"])
    # FK
    op.create_foreign_key(
        "fk_verification_results_claim",
        "verification_results",
        "claims",
        ["claim_id_fk"],
        ["id"],
    )

    # ------------------------------------------------------------------ #
    # judge_reports                                                        #
    # ---------------------------------------------------------------------------
    op.create_table(
        "judge_reports",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("overall_score", sa.Integer, nullable=False),  # 0-100
        sa.Column("accuracy_score", sa.Integer, nullable=True),  # 0-30
        sa.Column("evidence_score", sa.Integer, nullable=True),  # 0-25
        sa.Column("reasoning_score", sa.Integer, nullable=True),  # 0-20
        sa.Column("counterargument_score", sa.Integer, nullable=True),  # 0-15
        sa.Column("uncertainty_score", sa.Integer, nullable=True),  # 0-10
        sa.Column("verdict", sa.Text, nullable=False),  # "supports" | "contradicts" | "draw" | "inconclusive"
        sa.Column("disclaimer_text", sa.Text, nullable=False),
        sa.Column("written_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        # FK
        sa.Column("analysis_id_fk", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_judge_reports_analysis_id", "judge_reports", ["analysis_id"])
    op.create_index("ix_judge_reports_verdict", "judge_reports", ["verdict"])
    # FK
    op.create_foreign_key(
        "fk_judge_reports_analysis",
        "judge_reports",
        "research_analyses",
        ["analysis_id_fk"],
        ["id"],
    )


def downgrade() -> None:
    # Drop in reverse dependency order.
    op.drop_table("judge_reports")
    op.drop_table("verification_results")
    op.drop_table("evidence_references")
    op.drop_table("claims")
    op.drop_table("debate_messages")
    op.drop_table("agent_runs")
    op.drop_table("research_snapshots")
    op.drop_table("research_analyses")
    op.drop_table("model_versions")