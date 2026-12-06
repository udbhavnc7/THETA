"""Phase 6 tables: evaluation_scenarios, evaluation_runs, verification_history, thesis_outcomes.

Revision ID: 0005
Revises: 0004_phase5_monitoring.py
Create Date: 2026-12-06 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # model_evaluation_metrics                                            #
    # ---------------------------------------------------------------------------
    op.create_table(
        "model_evaluation_metrics",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("model_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("metric_name", sa.Text, nullable=False),  # e.g. "verdict_accuracy"
        sa.Column("metric_value", sa.Numeric(5, 2), nullable=False),  # e.g. 0.87
        sa.Column("period_start", sa.Date, nullable=True),
        sa.Column("period_end", sa.Date, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_model_evaluation_metrics_model_version", "model_evaluation_metrics", ["model_version_id"])
    op.create_index("ix_model_evaluation_metrics_metric_name", "model_evaluation_metrics", ["metric_name"])

    # ------------------------------------------------------------------ #
    # evaluation_scenarios                                                #
    # ---------------------------------------------------------------------------
    op.create_table(
        "evaluation_scenarios",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("config_json", postgresql.JSONB, nullable=False),  # replay config (analysis_ids, etc.)
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_evaluation_scenarios_name", "evaluation_scenarios", ["name"])
    op.create_index("ix_evaluation_scenarios_is_active", "evaluation_scenarios", ["is_active"])

    # ------------------------------------------------------------------ #
    # evaluation_runs                                                     #
    # ---------------------------------------------------------------------------
    op.create_table(
        "evaluation_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("scenario_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'pending'")),  # pending, running, completed, failed
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("verdict_accuracy", sa.Numeric(5, 2), nullable=True),  # % of verdicts correct
        sa.Column("precision", sa.Numeric(5, 2), nullable=True),
        sa.Column("recall", sa.Numeric(5, 2), nullable=True),
        sa.Column("false_positives", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("false_negatives", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_evaluation_runs_scenario_id", "evaluation_runs", ["scenario_id"])
    op.create_index("ix_evaluation_runs_analysis_id", "evaluation_runs", ["analysis_id"])
    op.create_index("ix_evaluation_runs_status", "evaluation_runs", ["status"])

    # ------------------------------------------------------------------ #
    # verification_history                                                #
    # ---------------------------------------------------------------------------
    op.create_table(
        "verification_history",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("previous_status", sa.Text, nullable=False),  # e.g. "pending"
        sa.Column("new_status", sa.Text, nullable=False),  # e.g. "verified"
        sa.Column("changed_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("justification", sa.Text, nullable=True),
    )
    op.create_index("ix_verification_history_claim_id", "verification_history", ["claim_id"])
    op.create_index("ix_verification_history_changed_at", "verification_history", ["changed_at"])

    # ------------------------------------------------------------------ #
    # thesis_outcomes                                                     #
    # ---------------------------------------------------------------------------
    op.create_table(
        "thesis_outcomes",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("thesis_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("predicted_verdict", sa.Text, nullable=False),  # supports/contradicts/draw/inconclusive
        sa.Column("actual_outcome", sa.Text, nullable=False),  # realized result
        sa.Column("was_profitable", sa.Boolean, nullable=True),
        sa.Column("evaluated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("evaluated_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_thesis_outcomes_thesis_version", "thesis_outcomes", ["thesis_version_id"])
    op.create_index("ix_thesis_outcomes_evaluated_at", "thesis_outcomes", ["evaluated_at"])


def downgrade() -> None:
    # Drop in reverse creation order to respect FK constraints.
    op.drop_table("thesis_outcomes")
    op.drop_table("verification_history")
    op.drop_table("evaluation_runs")
    op.drop_table("evaluation_scenarios")
    op.drop_table("model_evaluation_metrics")