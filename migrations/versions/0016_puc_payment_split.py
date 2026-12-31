"""Add payment_mode, cash_amount, and online_amount to puc_records."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_puc_payment_split"
down_revision: str | None = "0015_puc_next_followup_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "puc_records",
        sa.Column("payment_mode", sa.String(length=20), server_default="Cash", nullable=False),
    )
    op.add_column(
        "puc_records",
        sa.Column("cash_amount", sa.Numeric(10, 2), server_default="0.00", nullable=False),
    )
    op.add_column(
        "puc_records",
        sa.Column("online_amount", sa.Numeric(10, 2), server_default="0.00", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("puc_records", "online_amount")
    op.drop_column("puc_records", "cash_amount")
    op.drop_column("puc_records", "payment_mode")
