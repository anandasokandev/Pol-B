"""Add organisation_owners join table for multi-owner organisations.

Revision ID: 0020_org_owners
Revises: 0019_merge_invite_head
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020_org_owners"
down_revision: str | None = "0019_merge_invite_head"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create organisation_owners table and backfill existing primary owners."""
    op.create_table(
        "organisation_owners",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "organisation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organisations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.UniqueConstraint("organisation_id", "user_id", name="uq_organisation_owners_org_user"),
    )
    op.create_index(
        "ix_organisation_owners_organisation_id",
        "organisation_owners",
        ["organisation_id"],
    )
    op.create_index(
        "ix_organisation_owners_user_id",
        "organisation_owners",
        ["user_id"],
    )

    op.execute(
        """
        INSERT INTO organisation_owners (
            id, organisation_id, user_id, is_primary, is_active, created_at, updated_at
        )
        SELECT gen_random_uuid(), id, owner_user_id, true, true, now(), now()
        FROM organisations
        WHERE owner_user_id IS NOT NULL
        ON CONFLICT (organisation_id, user_id) DO NOTHING
        """
    )


def downgrade() -> None:
    """Drop organisation_owners table."""
    op.drop_index("ix_organisation_owners_user_id", table_name="organisation_owners")
    op.drop_index("ix_organisation_owners_organisation_id", table_name="organisation_owners")
    op.drop_table("organisation_owners")
