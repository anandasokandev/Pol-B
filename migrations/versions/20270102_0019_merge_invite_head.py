"""Merge sprint01 head and org centre invite head."""

from collections.abc import Sequence

revision: str = "0019_merge_invite_head"
down_revision: tuple[str, str] = ("0018_merge_sprint01_heads", "0018_org_centre_invite")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Merge the two 0018 migration heads into a single head."""


def downgrade() -> None:
    """Re-expose the two 0018 heads."""
