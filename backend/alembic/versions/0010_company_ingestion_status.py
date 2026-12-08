"""SEC ingestion lifecycle on companies.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-08 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.add_column(
        "companies",
        sa.Column(
            "ingestion_status",
            sa.Text(),
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "companies",
        sa.Column("ingestion_error", sa.Text(), nullable=True),
    )
    op.add_column(
        "companies",
        sa.Column(
            "last_ingested_at", sa.TIMESTAMP(timezone=True), nullable=True
        ),
    )


def downgrade() -> None:
    op.drop_column("companies", "last_ingested_at")
    op.drop_column("companies", "ingestion_error")
    op.drop_column("companies", "ingestion_status")
