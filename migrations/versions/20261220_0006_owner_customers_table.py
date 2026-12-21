"""Create customers table for owner customer directory.

Revision ID: 0006_owner_customers_table
Revises: 0005_owner_bills_table
Create Date: 2026-12-20 22:36:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_owner_customers_table"
down_revision: str | None = "0005_owner_bills_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("centre_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("location", sa.String(length=150), nullable=True),
        sa.Column(
            "customer_type", sa.String(length=20), nullable=False, server_default="Individual"
        ),
        sa.Column(
            "reminder_consent", sa.String(length=20), nullable=False, server_default="Not set"
        ),
        sa.Column("linked_rc_numbers", sa.String(length=255), nullable=True),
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
        sa.ForeignKeyConstraint(["centre_id"], ["centres.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_customers_organisation_id", "customers", ["organisation_id"], unique=False)
    op.create_index("ix_customers_centre_id", "customers", ["centre_id"], unique=False)
    op.create_index("ix_customers_phone", "customers", ["phone"], unique=False)
    op.create_index("ix_customers_customer_type", "customers", ["customer_type"], unique=False)
    op.create_index(
        "ix_customers_reminder_consent", "customers", ["reminder_consent"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_customers_reminder_consent", table_name="customers")
    op.drop_index("ix_customers_customer_type", table_name="customers")
    op.drop_index("ix_customers_phone", table_name="customers")
    op.drop_index("ix_customers_centre_id", table_name="customers")
    op.drop_index("ix_customers_organisation_id", table_name="customers")
    op.drop_table("customers")
