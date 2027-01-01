"""API endpoints for phone + password authentication and session management."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_active_user
from app.common.responses import MessageResponse, SuccessResponse
from app.core.rate_limit import RateLimiter
from app.db.session import get_db_session
from app.modules.auth.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshTokenRequest,
    TokenPairResponse,
)
from app.modules.auth.service import AuthService
from app.modules.users.models import User
from app.modules.users.schemas import UserResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])
auth_rate_limit = RateLimiter(key_prefix="auth")


def _extract_client_meta(request: Request) -> tuple[str | None, str | None]:
    user_agent = request.headers.get("user-agent")
    ip_address = request.client.host if request.client else None
    return user_agent, ip_address


@router.post(
    "/login",
    response_model=SuccessResponse[AuthResponse],
    status_code=status.HTTP_200_OK,
    summary="Authenticate user with phone number and password",
    dependencies=[Depends(auth_rate_limit)],
)
async def login(
    payload: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[AuthResponse]:
    """Authenticate with phone number and password and receive JWT access and refresh tokens."""
    user_agent, ip_address = _extract_client_meta(request)
    service = AuthService(session)
    result = await service.login(payload, user_agent=user_agent, ip_address=ip_address)
    return SuccessResponse(message="Login successful.", data=result)


@router.post(
    "/refresh",
    response_model=SuccessResponse[TokenPairResponse],
    status_code=status.HTTP_200_OK,
    summary="Rotate refresh token",
    dependencies=[Depends(auth_rate_limit)],
)
async def refresh(
    payload: RefreshTokenRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[TokenPairResponse]:
    """Exchange a valid refresh token for a new access/refresh token pair."""
    user_agent, ip_address = _extract_client_meta(request)
    service = AuthService(session)
    tokens = await service.refresh_tokens(
        payload.refresh_token,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    return SuccessResponse(message="Tokens refreshed successfully.", data=tokens)


@router.post(
    "/logout",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Logout and revoke refresh token",
)
async def logout(
    payload: LogoutRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    """Revoke the current refresh token or all active sessions."""
    service = AuthService(session)
    await service.logout(current_user.id, payload)
    return MessageResponse(message="Logged out successfully.")


@router.get(
    "/me",
    response_model=SuccessResponse[UserResponse],
    status_code=status.HTTP_200_OK,
    summary="Get current user profile",
)
async def get_me(
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[UserResponse]:
    """Return the currently authenticated user's profile."""
    from app.modules.owner.repository import OwnerRepository

    owner_repo = OwnerRepository(session)
    desk_role, assigned_centre_ids = await owner_repo.get_desk_access_for_user(current_user)
    can_renew_insurance = await owner_repo.get_staff_can_renew_insurance(current_user)
    user_resp = UserResponse.model_validate(current_user).model_copy(
        update={
            "desk_role": desk_role,
            "assigned_centre_ids": assigned_centre_ids,
            "can_renew_insurance": can_renew_insurance,
        }
    )
    return SuccessResponse(
        message="Current user retrieved.",
        data=user_resp,
    )


@router.post(
    "/change-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Change password",
)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    """Change the authenticated user's password and revoke existing sessions."""
    service = AuthService(session)
    await service.change_password(current_user, payload)
    return MessageResponse(message="Password changed successfully.")
