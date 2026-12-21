"""Add enquiry detail, activity history, and quotation columns to insurance_enquiries.

Revision ID: 20261221_0011_insurance_enquiry_details
Revises: 20261221_0010_plan_pricing_model
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_insurance_enquiries"
down_revision: str | None = "20261221_0010_plan_pricing_model"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add code, enquiry_type, source, vehicle_type, fuel_type, activities, and quotations."""
    op.add_column(
        "insurance_enquiries",
        sa.Column("code", sa.String(length=24), nullable=False, server_default="ENQ-0001"),
    )
    op.add_column(
        "insurance_enquiries",
        sa.Column(
            "enquiry_type", sa.String(length=30), nullable=False, server_default="New Policy"
        ),
    )
    op.add_column(
        "insurance_enquiries",
        sa.Column("source", sa.String(length=50), nullable=False, server_default="Direct"),
    )
    op.add_column(
        "insurance_enquiries",
        sa.Column("vehicle_type", sa.String(length=50), nullable=True),
    )
    op.add_column(
        "insurance_enquiries",
        sa.Column("fuel_type", sa.String(length=30), nullable=True),
    )
    op.add_column(
        "insurance_enquiries",
        sa.Column(
            "activities",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
    )
    op.add_column(
        "insurance_enquiries",
        sa.Column(
            "quotations",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
    )
    op.create_index("ix_insurance_enquiries_code", "insurance_enquiries", ["code"], unique=False)


def downgrade() -> None:
    """Remove enquiry detail columns from insurance_enquiries."""
    op.drop_index("ix_insurance_enquiries_code", table_name="insurance_enquiries")
    op.drop_column("insurance_enquiries", "quotations")
    op.drop_column("insurance_enquiries", "activities")
    op.drop_column("insurance_enquiries", "fuel_type")
    op.drop_column("insurance_enquiries", "vehicle_type")
    op.drop_column("insurance_enquiries", "source")
    op.drop_column("insurance_enquiries", "enquiry_type")
    op.drop_column("insurance_enquiries", "code")
