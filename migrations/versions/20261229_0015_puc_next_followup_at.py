"""Add next_followup_at column to puc_records table.

Revision ID: 0015_puc_next_followup_at
Revises: 0014_centre_insurance_enabled
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_puc_next_followup_at"
down_revision: str | None = "0014_centre_insurance_enabled"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add nullable next_followup_at column to puc_records."""
    op.add_column(
        "puc_records",
        sa.Column("next_followup_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Drop next_followup_at column from puc_records."""
    op.drop_column("puc_records", "next_followup_at")
