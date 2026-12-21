"""Add puc_records table for organisation owners.

Revision ID: 0003_owner_puc_records
Revises: 0002_superadmin_tables
Create Date: 2026-12-20 22:12:00.000000+00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_owner_puc_records"
down_revision: str | Sequence[str] | None = "0002_superadmin_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create puc_records table."""
    op.create_table(
        "puc_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("centre_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_name", sa.String(length=150), nullable=False),
        sa.Column("customer_phone", sa.String(length=20), nullable=False),
        sa.Column("rc_number", sa.String(length=30), nullable=False),
        sa.Column("vehicle_type", sa.String(length=50), nullable=False),
        sa.Column("bs_norm", sa.String(length=20), nullable=False),
        sa.Column("fuel_type", sa.String(length=30), nullable=True),
        sa.Column("certificate_number", sa.String(length=60), nullable=True),
        sa.Column("test_fee", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "tested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["centre_id"],
            ["centres.id"],
            name=op.f("fk_puc_records_centre_id_centres"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisations.id"],
            name=op.f("fk_puc_records_organisation_id_organisations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_puc_records")),
    )
    op.create_index(op.f("ix_puc_records_centre_id"), "puc_records", ["centre_id"], unique=False)
    op.create_index(
        op.f("ix_puc_records_customer_phone"), "puc_records", ["customer_phone"], unique=False
    )
    op.create_index(
        op.f("ix_puc_records_organisation_id"), "puc_records", ["organisation_id"], unique=False
    )
    op.create_index(op.f("ix_puc_records_rc_number"), "puc_records", ["rc_number"], unique=False)
    op.create_index(op.f("ix_puc_records_status"), "puc_records", ["status"], unique=False)
    op.create_index(op.f("ix_puc_records_tested_at"), "puc_records", ["tested_at"], unique=False)
    op.create_index(
        op.f("ix_puc_records_valid_until"), "puc_records", ["valid_until"], unique=False
    )


def downgrade() -> None:
    """Drop puc_records table."""
    op.drop_index(op.f("ix_puc_records_valid_until"), table_name="puc_records")
    op.drop_index(op.f("ix_puc_records_tested_at"), table_name="puc_records")
    op.drop_index(op.f("ix_puc_records_status"), table_name="puc_records")
    op.drop_index(op.f("ix_puc_records_rc_number"), table_name="puc_records")
    op.drop_index(op.f("ix_puc_records_organisation_id"), table_name="puc_records")
    op.drop_index(op.f("ix_puc_records_customer_phone"), table_name="puc_records")
    op.drop_index(op.f("ix_puc_records_centre_id"), table_name="puc_records")
    op.drop_table("puc_records")
