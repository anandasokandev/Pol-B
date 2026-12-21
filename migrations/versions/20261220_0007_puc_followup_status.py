"""Add followup_status column to puc_records.

Revision ID: 0007_puc_followup_status
Revises: 0006_owner_customers_table
Create Date: 2026-12-20 22:39:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_puc_followup_status"
down_revision: str | None = "0006_owner_customers_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "puc_records",
        sa.Column(
            "followup_status",
            sa.String(length=20),
            nullable=False,
            server_default="Pending",
        ),
    )
    op.create_index(
        "ix_puc_records_followup_status",
        "puc_records",
        ["followup_status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_puc_records_followup_status", table_name="puc_records")
    op.drop_column("puc_records", "followup_status")
