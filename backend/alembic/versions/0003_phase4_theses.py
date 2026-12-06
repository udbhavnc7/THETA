"""Phase 4 tables: theses, thesis_versions, thesis_assumptions.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06 00:00:00.000000

This migration also adds the deferred foreign key from
``research_analyses.thesis_version_id`` to ``thesis_versions.id`` now that the
target table exists.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def _uuid_pk() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
        nullable=False,
    )


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # thesis_assumptions                                                   #
    # ------------------------------------------------------------------ #
    op.create_table(
        "thesis_assumptions",
        _uuid_pk(),
        sa.Column("assumption_text", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=True),
        sa.Column("is_positive", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_thesis_assumptions_is_positive", "thesis_assumptions", ["is_positive"])

    # ------------------------------------------------------------------ #
    # theses                                                               #
    # ------------------------------------------------------------------ #
    op.create_table(
        "theses",
        _uuid_pk(),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # Phase 7 only provisions API keys, not a users table.  Keep the
        # owner column nullable and unconstrained until user accounts land.
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("investment_horizon", sa.Text, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'Draft'")),
        sa.Column("catalysts", postgresql.JSONB, nullable=True),
        sa.Column("assumptions_json", postgresql.JSONB, nullable=False),
        sa.Column("change_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_theses_company_id", "theses", ["company_id"])
    op.create_index("ix_theses_status", "theses", ["status"])
    op.create_index("ix_theses_user_id", "theses", ["user_id"])

    # ------------------------------------------------------------------ #
    # thesis_versions                                                      #
    # ------------------------------------------------------------------ #
    op.create_table(
        "thesis_versions",
        _uuid_pk(),
        sa.Column(
            "thesis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("theses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("assumptions", postgresql.JSONB, nullable=False),
        sa.Column("catalysts", postgresql.JSONB, nullable=True),
        sa.Column("invalidated_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("invalidation_reason", sa.Text, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_thesis_versions_thesis_id", "thesis_versions", ["thesis_id"])
    op.create_index("ix_thesis_versions_version_number", "thesis_versions", ["version_number"])

    # ------------------------------------------------------------------ #
    # Deferred FK: research_analyses.thesis_version_id                     #
    # ------------------------------------------------------------------ #
    op.create_foreign_key(
        "fk_research_analyses_thesis_version",
        "research_analyses",
        "thesis_versions",
        ["thesis_version_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_research_analyses_thesis_version",
        "research_analyses",
        type_="foreignkey",
    )
    op.drop_table("thesis_versions")
    op.drop_table("theses")
    op.drop_table("thesis_assumptions")
