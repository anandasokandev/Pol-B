"""Create insurance_enquiries and insurance_policies tables.

Revision ID: 0009_owner_insurance_tables
Revises: 0008_owner_settings_table
Create Date: 2026-12-21 22:02:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_owner_insurance_tables"
down_revision: str | None = "0008_owner_settings_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "insurance_enquiries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("centre_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_name", sa.String(length=150), nullable=False),
        sa.Column("customer_phone", sa.String(length=20), nullable=False),
        sa.Column("rc_number", sa.String(length=30), nullable=False),
        sa.Column("assigned_to", sa.String(length=100), nullable=True),
        sa.Column("followup_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="Open"),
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
        "ix_insurance_enquiries_organisation_id",
        "insurance_enquiries",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "ix_insurance_enquiries_centre_id", "insurance_enquiries", ["centre_id"], unique=False
    )
    op.create_index(
        "ix_insurance_enquiries_status", "insurance_enquiries", ["status"], unique=False
    )
    op.create_index(
        "ix_insurance_enquiries_followup_at",
        "insurance_enquiries",
        ["followup_at"],
        unique=False,
    )

    op.create_table(
        "insurance_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("centre_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_name", sa.String(length=150), nullable=False),
        sa.Column("customer_phone", sa.String(length=20), nullable=False),
        sa.Column("rc_number", sa.String(length=30), nullable=False),
        sa.Column("insurer", sa.String(length=120), nullable=False),
        sa.Column("policy_number", sa.String(length=80), nullable=True),
        sa.Column(
            "policy_type", sa.String(length=40), nullable=False, server_default="Comprehensive"
        ),
        sa.Column(
            "premium_amount",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column("expiry_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="Active"),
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
        "ix_insurance_policies_organisation_id",
        "insurance_policies",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "ix_insurance_policies_centre_id", "insurance_policies", ["centre_id"], unique=False
    )
    op.create_index(
        "ix_insurance_policies_expiry_date",
        "insurance_policies",
        ["expiry_date"],
        unique=False,
    )
    op.create_index("ix_insurance_policies_status", "insurance_policies", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_insurance_policies_status", table_name="insurance_policies")
    op.drop_index("ix_insurance_policies_expiry_date", table_name="insurance_policies")
    op.drop_index("ix_insurance_policies_centre_id", table_name="insurance_policies")
    op.drop_index("ix_insurance_policies_organisation_id", table_name="insurance_policies")
    op.drop_table("insurance_policies")

    op.drop_index("ix_insurance_enquiries_followup_at", table_name="insurance_enquiries")
    op.drop_index("ix_insurance_enquiries_status", table_name="insurance_enquiries")
    op.drop_index("ix_insurance_enquiries_centre_id", table_name="insurance_enquiries")
    op.drop_index("ix_insurance_enquiries_organisation_id", table_name="insurance_enquiries")
    op.drop_table("insurance_enquiries")
