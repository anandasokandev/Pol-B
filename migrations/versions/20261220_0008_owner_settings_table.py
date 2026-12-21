"""Create owner_settings table for organisation settings.

Revision ID: 0008_owner_settings_table
Revises: 0007_puc_followup_status
Create Date: 2026-12-20 22:47:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_owner_settings_table"
down_revision: str | None = "0007_puc_followup_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "owner_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("section_key", sa.String(length=60), nullable=False),
        sa.Column(
            "data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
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
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organisation_id", "section_key", name="uq_owner_setting_org_section"),
    )
    op.create_index(
        "ix_owner_settings_organisation_id",
        "owner_settings",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "ix_owner_settings_section_key",
        "owner_settings",
        ["section_key"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_owner_settings_section_key", table_name="owner_settings")
    op.drop_index("ix_owner_settings_organisation_id", table_name="owner_settings")
    op.drop_table("owner_settings")
