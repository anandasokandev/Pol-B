"""Add centre_invite_token and centre_invite_enabled to organisations table.

Revision ID: 0018_org_centre_invite
Revises: 0017_puc_created_by
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_org_centre_invite"
down_revision: str | None = "0017_puc_created_by"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add centre onboarding link columns to organisations."""
    op.add_column(
        "organisations",
        sa.Column("centre_invite_token", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "organisations",
        sa.Column(
            "centre_invite_enabled",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_organisations_centre_invite_token",
        "organisations",
        ["centre_invite_token"],
        unique=True,
    )


def downgrade() -> None:
    """Drop centre onboarding link columns from organisations."""
    op.drop_index("ix_organisations_centre_invite_token", table_name="organisations")
    op.drop_column("organisations", "centre_invite_enabled")
    op.drop_column("organisations", "centre_invite_token")
