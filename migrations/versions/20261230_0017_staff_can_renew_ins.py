"""Add can_renew_insurance column to centre_staff table.

Revision ID: 0017_staff_can_renew_ins
Revises: 0016_ins_comm_lost_reason
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_staff_can_renew_ins"
down_revision: str | None = "0016_ins_comm_lost_reason"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add can_renew_insurance boolean column to centre_staff."""
    op.add_column(
        "centre_staff",
        sa.Column(
            "can_renew_insurance",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Drop can_renew_insurance column from centre_staff."""
    op.drop_column("centre_staff", "can_renew_insurance")
