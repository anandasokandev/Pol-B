"""Add created_by_user_id and created_by_name to puc_records."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017_puc_created_by"
down_revision: str | None = "0016_puc_payment_split"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "puc_records",
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "puc_records",
        sa.Column("created_by_name", sa.String(length=150), nullable=True),
    )
    op.create_index("ix_puc_records_created_by_user_id", "puc_records", ["created_by_user_id"])


def downgrade() -> None:
    op.drop_index("ix_puc_records_created_by_user_id", table_name="puc_records")
    op.drop_column("puc_records", "created_by_name")
    op.drop_column("puc_records", "created_by_user_id")
