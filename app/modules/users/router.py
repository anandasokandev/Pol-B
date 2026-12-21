"""API endpoints for Super Admin user management."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_superadmin
from app.common.constants import DEFAULT_PAGE, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.common.enums import SortOrder
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.responses import SuccessResponse
from app.db.session import get_db_session
from app.modules.users.models import User
from app.modules.users.schemas import (
    UserCreateRequest,
    UserListQuery,
    UserResponse,
    UserSortField,
    UserUpdateRequest,
)
from app.modules.users.service import UserService

router = APIRouter(prefix="/users", tags=["Users (Super Admin)"])


@router.post(
    "",
    response_model=SuccessResponse[UserResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user",
)
async def create_user(
    payload: UserCreateRequest,
    session: AsyncSession = Depends(get_db_session),
    _current_user: User = Depends(require_superadmin),
) -> SuccessResponse[UserResponse]:
    """Create a new user account (Super Admin only)."""
    service = UserService(session)
    user = await service.create_user(payload)
    return SuccessResponse(message="User created successfully.", data=user)


@router.get(
    "",
    response_model=PaginatedResponse[UserResponse],
    status_code=status.HTTP_200_OK,
    summary="List users",
)
async def list_users(
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    search: str | None = Query(default=None, max_length=150),
    is_active: bool | None = Query(default=None),
    is_superadmin: bool | None = Query(default=None),
    sort_by: UserSortField = Query(default=UserSortField.CREATED_AT),
    sort_order: SortOrder = Query(default=SortOrder.DESC),
    session: AsyncSession = Depends(get_db_session),
    _current_user: User = Depends(require_superadmin),
) -> PaginatedResponse[UserResponse]:
    """List users with pagination, search, filtering, and sorting (Super Admin only)."""
    service = UserService(session)
    pagination = PaginationParams(page=page, page_size=page_size)
    query = UserListQuery(
        search=search,
        is_active=is_active,
        is_superadmin=is_superadmin,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return await service.list_users(pagination, query)


@router.get(
    "/{user_id}",
    response_model=SuccessResponse[UserResponse],
    status_code=status.HTTP_200_OK,
    summary="Get user by ID",
)
async def get_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    _current_user: User = Depends(require_superadmin),
) -> SuccessResponse[UserResponse]:
    """Retrieve a specific user by UUID (Super Admin only)."""
    service = UserService(session)
    user = await service.get_user_by_id(user_id)
    return SuccessResponse(message="User retrieved successfully.", data=user)


@router.patch(
    "/{user_id}",
    response_model=SuccessResponse[UserResponse],
    status_code=status.HTTP_200_OK,
    summary="Update user",
)
async def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    session: AsyncSession = Depends(get_db_session),
    _current_user: User = Depends(require_superadmin),
) -> SuccessResponse[UserResponse]:
    """Update user profile fields (Super Admin only)."""
    service = UserService(session)
    user = await service.update_user(user_id, payload)
    return SuccessResponse(message="User updated successfully.", data=user)


@router.post(
    "/{user_id}/activate",
    response_model=SuccessResponse[UserResponse],
    status_code=status.HTTP_200_OK,
    summary="Activate user",
)
async def activate_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_superadmin),
) -> SuccessResponse[UserResponse]:
    """Activate a user account (Super Admin only)."""
    service = UserService(session)
    user = await service.set_user_active_status(user_id, is_active=True, actor_id=current_user.id)
    return SuccessResponse(message="User activated successfully.", data=user)


@router.post(
    "/{user_id}/deactivate",
    response_model=SuccessResponse[UserResponse],
    status_code=status.HTTP_200_OK,
    summary="Deactivate user",
)
async def deactivate_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_superadmin),
) -> SuccessResponse[UserResponse]:
    """Deactivate a user account (Super Admin only)."""
    service = UserService(session)
    user = await service.set_user_active_status(user_id, is_active=False, actor_id=current_user.id)
    return SuccessResponse(message="User deactivated successfully.", data=user)
