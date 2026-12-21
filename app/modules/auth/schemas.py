"""Pydantic request and response schemas for phone + password authentication."""

from pydantic import BaseModel, Field

from app.common.constants import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.modules.users.schemas import UserResponse


class LoginRequest(BaseModel):
    """User login credentials payload using phone number and password."""

    phone: str = Field(min_length=10, max_length=20, pattern=r"^\+?\d{10,15}$")
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    remember_me: bool = False


class RefreshTokenRequest(BaseModel):
    """Refresh token rotation payload."""

    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    """Logout payload."""

    refresh_token: str | None = None
    all_sessions: bool = False


class ChangePasswordRequest(BaseModel):
    """Change password payload for authenticated users."""

    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class TokenPairResponse(BaseModel):
    """JWT access and refresh token response."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class AuthResponse(BaseModel):
    """Authentication response containing tokens and public user profile."""

    tokens: TokenPairResponse
    user: UserResponse
