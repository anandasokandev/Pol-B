"""Merge the PUC and insurance migration branches from SPRINT01."""

from collections.abc import Sequence

revision: str = "0018_merge_sprint01_heads"
down_revision: tuple[str, str] = ("0017_puc_created_by", "0017_staff_can_renew_ins")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Merge compatible migration branches without changing the schema."""


def downgrade() -> None:
    """Re-expose the two parent heads without reverting either branch."""
