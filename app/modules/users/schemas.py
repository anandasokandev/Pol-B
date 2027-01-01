"""Pydantic request and response schemas for user management."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.common.constants import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.common.enums import SortOrder


class UserSortField(StrEnum):
    """Allowed sort fields for user listing."""

    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"
    NAME = "name"
    PHONE = "phone"
    IS_ACTIVE = "is_active"


class UserResponse(BaseModel):
    """Public user representation (never includes password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    phone: str
    email: EmailStr | None = None
    is_superadmin: bool
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    desk_role: Literal["Owner", "Manager", "Operator"] | None = None
    assigned_centre_ids: list[uuid.UUID] = Field(default_factory=list)
    can_renew_insurance: bool = False


class UserCreateRequest(BaseModel):
    """Super Admin request payload to create a new user."""

    name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=10, max_length=20, pattern=r"^\+?\d{10,15}$")
    email: EmailStr | None = None
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
    is_active: bool = True


class UserUpdateRequest(BaseModel):
    """Super Admin request payload to update an existing user."""

    name: str | None = Field(default=None, min_length=1, max_length=150)
    phone: str | None = Field(default=None, min_length=10, max_length=20, pattern=r"^\+?\d{10,15}$")
    email: EmailStr | None = None
    is_active: bool | None = None


class UserListQuery(BaseModel):
    """Filter and sort parameters for listing users."""

    search: str | None = Field(default=None, max_length=150)
    is_active: bool | None = None
    is_superadmin: bool | None = None
    sort_by: UserSortField = UserSortField.CREATED_AT
    sort_order: SortOrder = SortOrder.DESC
