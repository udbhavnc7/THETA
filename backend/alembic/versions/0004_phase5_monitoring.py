"""Phase 5 tables: watchlists, watchlist_items, filing_trackers, user_alerts.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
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
    # watchlists                                                           #
    # ------------------------------------------------------------------ #
    op.create_table(
        "watchlists",
        _uuid_pk(),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        # Owner column is unconstrained until user accounts are provisioned.
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_watchlists_user_id", "watchlists", ["user_id"])
    op.create_index("ix_watchlists_name", "watchlists", ["name"])

    # ------------------------------------------------------------------ #
    # watchlist_items                                                       #
    # ------------------------------------------------------------------ #
    op.create_table(
        "watchlist_items",
        _uuid_pk(),
        sa.Column(
            "watchlist_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("watchlists.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("added_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("watchlist_id", "company_id", name="uq_watchlist_items_watchlist_company"),
    )
    op.create_index("ix_watchlist_items_watchlist_id", "watchlist_items", ["watchlist_id"])
    op.create_index("ix_watchlist_items_company_id", "watchlist_items", ["company_id"])

    # ------------------------------------------------------------------ #
    # filing_trackers                                                       #
    # ------------------------------------------------------------------ #
    op.create_table(
        "filing_trackers",
        _uuid_pk(),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("last_accession_number", sa.String(25), nullable=True),
        sa.Column("last_form_type", sa.String(20), nullable=True),
        sa.Column("last_filing_date", sa.Date, nullable=True),
        sa.Column("last_period_of_report", sa.Date, nullable=True),
        sa.Column("last_ingested_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("last_check_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("company_id", name="uq_filing_trackers_company"),
    )
    op.create_index("ix_filing_trackers_company_id", "filing_trackers", ["company_id"])

    # ------------------------------------------------------------------ #
    # user_alerts                                                           #
    # ------------------------------------------------------------------ #
    op.create_table(
        "user_alerts",
        _uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("related_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("related_type", sa.Text, nullable=True),
        sa.Column("is_read", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_user_alerts_user_id_unread", "user_alerts", ["user_id", "is_read"])
    op.create_index("ix_user_alerts_created_at", "user_alerts", ["created_at"])


def downgrade() -> None:
    op.drop_table("user_alerts")
    op.drop_table("filing_trackers")
    op.drop_table("watchlist_items")
    op.drop_table("watchlists")
