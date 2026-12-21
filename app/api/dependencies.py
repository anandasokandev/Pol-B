"""Reusable FastAPI authentication and Super Admin authorization dependencies."""

import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException, UnauthorizedException
from app.core.security import decode_token
from app.db.session import get_db_session
from app.modules.users.models import User
from app.modules.users.repository import UserRepository

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    """Validate Bearer JWT access token and return the corresponding User."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedException("Missing or invalid authorization header.")

    payload = decode_token(credentials.credentials, expected_type="access")
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise UnauthorizedException("Invalid token subject.") from exc

    repo = UserRepository(session)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise UnauthorizedException("User associated with this token no longer exists.")
    return user


async def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Ensure the authenticated user account is active."""
    if not current_user.is_active:
        raise ForbiddenException(
            message="Inactive user accounts cannot access this resource.",
            error_code="ACCOUNT_INACTIVE",
        )
    return current_user


async def require_superadmin(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """Enforce that the authenticated active user is a Super Admin."""
    if not current_user.is_superadmin:
        raise ForbiddenException(
            message="Super Admin privileges are required to access this resource.",
            error_code="SUPERADMIN_REQUIRED",
        )
    return current_user
