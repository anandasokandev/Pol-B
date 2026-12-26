"""Add purchased_centres column to subscriptions table.

Revision ID: 0013_sub_purchased_centres
Revises: 0012_insurance_policies
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_sub_purchased_centres"
down_revision: str | None = "0012_insurance_policies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add nullable purchased_centres column to subscriptions."""
    op.add_column("subscriptions", sa.Column("purchased_centres", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Drop purchased_centres column from subscriptions."""
    op.drop_column("subscriptions", "purchased_centres")
