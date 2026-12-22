"""Add OD/TP expiry and document columns to insurance_policies.

Revision ID: 0012_insurance_policies
Revises: 0011_insurance_enquiries
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_insurance_policies"
down_revision: str | None = "0011_insurance_enquiries"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add od_expiry_date, tp_expiry_date, document_url, and document_name."""
    op.add_column("insurance_policies", sa.Column("od_expiry_date", sa.Date(), nullable=True))
    op.add_column("insurance_policies", sa.Column("tp_expiry_date", sa.Date(), nullable=True))
    op.add_column(
        "insurance_policies", sa.Column("document_url", sa.String(length=255), nullable=True)
    )
    op.add_column(
        "insurance_policies", sa.Column("document_name", sa.String(length=150), nullable=True)
    )


def downgrade() -> None:
    """Remove OD/TP expiry and document columns from insurance_policies."""
    op.drop_column("insurance_policies", "document_name")
    op.drop_column("insurance_policies", "document_url")
    op.drop_column("insurance_policies", "tp_expiry_date")
    op.drop_column("insurance_policies", "od_expiry_date")
