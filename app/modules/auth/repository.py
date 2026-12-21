"""Database repository for refresh token persistence and revocation."""

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import RefreshToken


class AuthRepository:
    """Encapsulates refresh token database operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_refresh_token(self, token_record: RefreshToken) -> RefreshToken:
        """Persist a new refresh token record."""
        self.session.add(token_record)
        await self.session.flush()
        return token_record

    async def get_by_token_hash(self, token_hash: str) -> RefreshToken | None:
        """Look up a refresh token record by its SHA-256 hash."""
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def revoke_token(
        self,
        token_record: RefreshToken,
        revoked_at: datetime,
        replaced_by_hash: str | None = None,
    ) -> None:
        """Mark a single refresh token as revoked."""
        token_record.revoked_at = revoked_at
        if replaced_by_hash is not None:
            token_record.replaced_by_hash = replaced_by_hash
        await self.session.flush()

    async def revoke_token_family(self, token_family: str, revoked_at: datetime) -> None:
        """Revoke all active tokens in a token family (reuse detection)."""
        stmt = (
            update(RefreshToken)
            .where(
                RefreshToken.token_family == token_family,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        await self.session.execute(stmt)

    async def revoke_all_user_tokens(self, user_id: uuid.UUID, revoked_at: datetime) -> None:
        """Revoke all active refresh tokens for a user."""
        stmt = (
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        await self.session.execute(stmt)
