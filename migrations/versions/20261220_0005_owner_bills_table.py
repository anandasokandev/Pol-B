"""Create bills table for owner billing.

Revision ID: 0005_owner_bills_table
Revises: 0004_owner_finance_tables
Create Date: 2026-12-20 22:34:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_owner_bills_table"
down_revision: str | None = "0004_owner_finance_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "bills",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("centre_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bill_number", sa.String(length=30), nullable=False),
        sa.Column("rc_number", sa.String(length=30), nullable=False),
        sa.Column("customer_name", sa.String(length=150), nullable=False),
        sa.Column("customer_phone", sa.String(length=20), nullable=True),
        sa.Column("payment_mode", sa.String(length=20), nullable=False, server_default="Cash"),
        sa.Column("billed_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "paid_amount",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="Unpaid"),
        sa.Column(
            "billed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bill_number"),
    )
    op.create_index("ix_bills_organisation_id", "bills", ["organisation_id"], unique=False)
    op.create_index("ix_bills_centre_id", "bills", ["centre_id"], unique=False)
    op.create_index("ix_bills_bill_number", "bills", ["bill_number"], unique=True)
    op.create_index("ix_bills_rc_number", "bills", ["rc_number"], unique=False)
    op.create_index("ix_bills_status", "bills", ["status"], unique=False)
    op.create_index("ix_bills_billed_at", "bills", ["billed_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_bills_billed_at", table_name="bills")
    op.drop_index("ix_bills_status", table_name="bills")
    op.drop_index("ix_bills_rc_number", table_name="bills")
    op.drop_index("ix_bills_bill_number", table_name="bills")
    op.drop_index("ix_bills_centre_id", table_name="bills")
    op.drop_index("ix_bills_organisation_id", table_name="bills")
    op.drop_table("bills")
