"""Create finance_transactions and daily_closings tables.

Revision ID: 0004_owner_finance_tables
Revises: 0003_owner_puc_records
Create Date: 2026-12-20 22:32:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_owner_finance_tables"
down_revision: str | None = "0003_owner_puc_records"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "finance_transactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("centre_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tx_type", sa.String(length=20), nullable=False, server_default="Expense"),
        sa.Column("category", sa.String(length=60), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.Column("payment_mode", sa.String(length=20), nullable=False, server_default="Cash"),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "occurred_at",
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
    )
    op.create_index(
        "ix_finance_transactions_organisation_id",
        "finance_transactions",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "ix_finance_transactions_centre_id", "finance_transactions", ["centre_id"], unique=False
    )
    op.create_index(
        "ix_finance_transactions_tx_type", "finance_transactions", ["tx_type"], unique=False
    )
    op.create_index(
        "ix_finance_transactions_occurred_at",
        "finance_transactions",
        ["occurred_at"],
        unique=False,
    )

    op.create_table(
        "daily_closings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("centre_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("closing_date", sa.Date(), nullable=False),
        sa.Column("opening_balance", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("cash_collections", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("cash_expenses", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("expected_closing", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("actual_closing", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("difference", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("upi_collections", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("card_collections", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("remarks", sa.String(length=255), nullable=True),
        sa.Column("is_closed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("centre_id", "closing_date", name="uq_daily_closing_centre_date"),
    )
    op.create_index(
        "ix_daily_closings_organisation_id", "daily_closings", ["organisation_id"], unique=False
    )
    op.create_index("ix_daily_closings_centre_id", "daily_closings", ["centre_id"], unique=False)
    op.create_index(
        "ix_daily_closings_closing_date", "daily_closings", ["closing_date"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_daily_closings_closing_date", table_name="daily_closings")
    op.drop_index("ix_daily_closings_centre_id", table_name="daily_closings")
    op.drop_index("ix_daily_closings_organisation_id", table_name="daily_closings")
    op.drop_table("daily_closings")

    op.drop_index("ix_finance_transactions_occurred_at", table_name="finance_transactions")
    op.drop_index("ix_finance_transactions_tx_type", table_name="finance_transactions")
    op.drop_index("ix_finance_transactions_centre_id", table_name="finance_transactions")
    op.drop_index("ix_finance_transactions_organisation_id", table_name="finance_transactions")
    op.drop_table("finance_transactions")
