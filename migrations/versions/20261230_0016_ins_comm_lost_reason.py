"""Add lost_reason to insurance_enquiries and commission columns to insurance_policies.

Revision ID: 0016_ins_comm_lost_reason
Revises: 0015_puc_next_followup_at
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_ins_comm_lost_reason"
down_revision: str | None = "0015_puc_next_followup_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add lost_reason and owner commission columns."""
    op.add_column(
        "insurance_enquiries",
        sa.Column("lost_reason", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "insurance_policies",
        sa.Column(
            "commission_pct",
            sa.Numeric(precision=5, scale=2),
            server_default="0.00",
            nullable=False,
        ),
    )
    op.add_column(
        "insurance_policies",
        sa.Column(
            "commission_amount",
            sa.Numeric(precision=12, scale=2),
            server_default="0.00",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Drop lost_reason and owner commission columns."""
    op.drop_column("insurance_policies", "commission_amount")
    op.drop_column("insurance_policies", "commission_pct")
    op.drop_column("insurance_enquiries", "lost_reason")
