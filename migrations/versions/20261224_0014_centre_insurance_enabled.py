"""Add insurance_enabled column to centres table.

Revision ID: 0014_centre_insurance_enabled
Revises: 0013_sub_purchased_centres
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_centre_insurance_enabled"
down_revision: str | None = "0013_sub_purchased_centres"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add insurance_enabled boolean column to centres (default false)."""
    op.add_column(
        "centres",
        sa.Column(
            "insurance_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Drop insurance_enabled column from centres."""
    op.drop_column("centres", "insurance_enabled")
