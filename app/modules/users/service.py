"""Business logic and transaction management for user management."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.pagination import PaginatedResponse, PaginationParams
from app.core.exceptions import (
    BusinessRuleException,
    DuplicateRecordException,
    NotFoundException,
)
from app.core.security import hash_password
from app.modules.users.models import User
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import (
    UserCreateRequest,
    UserListQuery,
    UserResponse,
    UserUpdateRequest,
)


class UserService:
    """Service layer for Super Admin user management."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = UserRepository(session)

    async def create_user(self, payload: UserCreateRequest) -> UserResponse:
        """Create a standard user account (Super Admin creation is CLI-only)."""
        clean_phone = payload.phone.strip()
        if await self.repo.get_by_phone(clean_phone) is not None:
            raise DuplicateRecordException("A user with this phone number already exists.")

        normalized_email = payload.email.lower() if payload.email else None
        if normalized_email and await self.repo.get_by_email(normalized_email) is not None:
            raise DuplicateRecordException("A user with this email already exists.")

        user = User(
            name=payload.name.strip(),
            phone=clean_phone,
            email=normalized_email,
            password_hash=hash_password(payload.password),
            is_superadmin=False,
            is_active=payload.is_active,
        )
        await self.repo.create(user)
        await self.session.commit()
        return UserResponse.model_validate(user)

    async def get_user_by_id(self, user_id: uuid.UUID) -> UserResponse:
        """Retrieve a user by ID or raise NotFoundException."""
        user = await self.repo.get_by_id(user_id)
        if user is None:
            raise NotFoundException("User not found.")
        return UserResponse.model_validate(user)

    async def list_users(
        self,
        pagination: PaginationParams,
        query: UserListQuery,
    ) -> PaginatedResponse[UserResponse]:
        """List users with pagination, search, filtering, and sorting."""
        users, total_records = await self.repo.list_users(
            offset=pagination.offset,
            limit=pagination.page_size,
            search=query.search,
            is_active=query.is_active,
            is_superadmin=query.is_superadmin,
            sort_by=query.sort_by,
            sort_order=query.sort_order,
        )
        return PaginatedResponse.create(
            data=[UserResponse.model_validate(u) for u in users],
            current_page=pagination.page,
            page_size=pagination.page_size,
            total_records=total_records,
        )

    async def update_user(
        self,
        user_id: uuid.UUID,
        payload: UserUpdateRequest,
    ) -> UserResponse:
        """Update mutable user profile fields."""
        user = await self.repo.get_by_id(user_id)
        if user is None:
            raise NotFoundException("User not found.")

        if payload.phone is not None:
            clean_phone = payload.phone.strip()
            if clean_phone != user.phone:
                if await self.repo.get_by_phone(clean_phone) is not None:
                    raise DuplicateRecordException("A user with this phone number already exists.")
                user.phone = clean_phone

        if payload.email is not None:
            normalized_email = payload.email.lower()
            if normalized_email != (user.email or "").lower():
                if await self.repo.get_by_email(normalized_email) is not None:
                    raise DuplicateRecordException("A user with this email already exists.")
                user.email = normalized_email

        if payload.name is not None:
            user.name = payload.name.strip()

        if payload.is_active is not None:
            user.is_active = payload.is_active

        await self.session.commit()
        await self.session.refresh(user)
        return UserResponse.model_validate(user)

    async def set_user_active_status(
        self,
        user_id: uuid.UUID,
        *,
        is_active: bool,
        actor_id: uuid.UUID,
    ) -> UserResponse:
        """Activate or deactivate a user account."""
        if not is_active and user_id == actor_id:
            raise BusinessRuleException("You cannot deactivate your own account.")

        user = await self.repo.get_by_id(user_id)
        if user is None:
            raise NotFoundException("User not found.")

        user.is_active = is_active
        await self.session.commit()
        await self.session.refresh(user)
        return UserResponse.model_validate(user)
