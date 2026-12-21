"""Add pricing_model column to plans table.

Revision ID: 20261221_0010_plan_pricing_model
Revises: 0009_owner_insurance_tables
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261221_0010_plan_pricing_model"
down_revision: str | None = "0009_owner_insurance_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add pricing_model ('Flat' or 'Per-Centre') to plans."""
    op.add_column(
        "plans",
        sa.Column(
            "pricing_model",
            sa.String(length=20),
            nullable=False,
            server_default="Flat",
        ),
    )


def downgrade() -> None:
    """Remove pricing_model column from plans."""
    op.drop_column("plans", "pricing_model")
