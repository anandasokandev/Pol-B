"""Unit tests for AuthService and UserService using mocked repositories."""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.exceptions import (
    BusinessRuleException,
    DuplicateRecordException,
    InvalidCredentialsException,
    NotFoundException,
)
from app.core.security import hash_password
from app.modules.auth.schemas import ChangePasswordRequest, LoginRequest
from app.modules.auth.service import AuthService
from app.modules.users.models import User
from app.modules.users.schemas import UserCreateRequest
from app.modules.users.service import UserService


def _make_user(
    *,
    phone: str = "9876543210",
    password: str = "SecretPass123!",
    is_active: bool = True,
    is_superadmin: bool = False,
) -> User:
    now = datetime.now(UTC)
    return User(
        id=uuid.uuid4(),
        name="Alice Tester",
        phone=phone,
        email=None,
        password_hash=hash_password(password),
        is_superadmin=is_superadmin,
        is_active=is_active,
        created_at=now,
        updated_at=now,
    )


@pytest.mark.asyncio
async def test_user_service_create_duplicate_phone_raises() -> None:
    """Creating a user with an existing phone must raise DuplicateRecordException."""
    session = AsyncMock()
    service = UserService(session)
    service.repo = MagicMock()
    service.repo.get_by_phone = AsyncMock(return_value=_make_user())

    payload = UserCreateRequest(
        name="Alice",
        phone="9876543210",
        password="StrongPassword123!",
    )
    with pytest.raises(DuplicateRecordException):
        await service.create_user(payload)


@pytest.mark.asyncio
async def test_user_service_get_missing_user_raises() -> None:
    """Fetching a nonexistent user must raise NotFoundException."""
    session = AsyncMock()
    service = UserService(session)
    service.repo = MagicMock()
    service.repo.get_by_id = AsyncMock(return_value=None)

    with pytest.raises(NotFoundException):
        await service.get_user_by_id(uuid.uuid4())


@pytest.mark.asyncio
async def test_user_service_cannot_deactivate_self() -> None:
    """Deactivating one's own account must raise BusinessRuleException."""
    session = AsyncMock()
    service = UserService(session)
    actor_id = uuid.uuid4()

    with pytest.raises(BusinessRuleException):
        await service.set_user_active_status(actor_id, is_active=False, actor_id=actor_id)


@pytest.mark.asyncio
async def test_auth_service_login_invalid_password_raises() -> None:
    """Login with wrong password must raise InvalidCredentialsException."""
    session = AsyncMock()
    service = AuthService(session)
    service.user_repo = MagicMock()
    service.user_repo.get_by_phone = AsyncMock(return_value=_make_user())

    with pytest.raises(InvalidCredentialsException):
        await service.login(LoginRequest(phone="9876543210", password="WrongPassword"))


@pytest.mark.asyncio
async def test_auth_service_change_password_success() -> None:
    """Changing password updates hash and revokes all active refresh tokens."""
    session = AsyncMock()
    service = AuthService(session)
    service.auth_repo = MagicMock()
    service.auth_repo.revoke_all_user_tokens = AsyncMock()

    user = _make_user(password="OldPassword123!")
    old_hash = user.password_hash

    await service.change_password(
        user,
        ChangePasswordRequest(
            current_password="OldPassword123!",
            new_password="NewPassword456!",
        ),
    )

    assert user.password_hash != old_hash
    service.auth_repo.revoke_all_user_tokens.assert_awaited_once()
    session.commit.assert_awaited_once()
