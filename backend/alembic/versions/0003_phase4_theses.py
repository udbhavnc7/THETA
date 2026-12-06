"""Phase 4 tables: theses, thesis_versions, thesis_assumptions.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # thesis_assumptions                                                 #
    # ---------------------------------------------------------------------------
    op.create_table(
        "thesis_assumptions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("assumption_text", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=True),
        sa.Column("is_positive", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()"), onupdate=sa.text("now()")),
    )
    op.create_index("ix_thesis_assumptions_is_positive", "thesis_assumptions", ["is_positive"])

    # ------------------------------------------------------------------ #
    # theses                                                             #
    # ---------------------------------------------------------------------------
    op.create_table(
        "theses",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("investment_horizon", sa.Text, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("Draft")),
        # JSON: catalysts, invalidation_conditions, etc.
        sa.Column("catalysts", postgresql.JSONB, nullable=True, default=[]),
        sa.Column("assumptions_json", postgresql.JSONB, nullable=False, default=[]),
        sa.Column("change_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()"), onupdate=sa.text("now()")),
        # FK
        sa.Column("company_id_fk", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_theses_company_id", "theses", ["company_id"])
    op.create_index("ix_theses_status", "theses", ["status"])
    op.create_index("ix_theses_user_id", "theses", ["user_id"])
    # FK: company_id -> companies.id
    op.create_foreign_key(
        "fk_theses_company",
        "theses",
        "companies",
        ["company_id"],
        ["id"],
    )
    # FK: user_id -> users.id (Phase 7, simplified reference)
    op.create_foreign_key(
        "fk_theses_user",
        "theses",
        "users",
        ["user_id"],
        ["id"],
    )

    # ------------------------------------------------------------------ #
    # thesis_versions                                                      #
    # ---------------------------------------------------------------------------
    op.create_table(
        "thesis_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("thesis_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("assumptions", postgresql.JSONB, nullable=False, default=[]),
        sa.Column("catalysts", postgresql.JSONB, nullable=True, default=[]),
        sa.Column("invalidated_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("invalidation_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        # FK
        sa.Column("thesis_id_fk", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_thesis_versions_thesis_id", "thesis_versions", ["thesis_id"])
    op.create_index("ix_thesis_versions_version_number", "thesis_versions", ["version_number"])
    # FK
    op.create_foreign_key(
        "fk_thesis_versions_thesis",
        "thesis_versions",
        "theses",
        ["thesis_id_fk"],
        ["id"],
    )


def downgrade() -> None:
    # Drop in reverse creation order to respect FK constraints.
    op.drop_table("thesis_versions")
    op.drop_table("theses")
    op.drop_table("thesis_assumptions")