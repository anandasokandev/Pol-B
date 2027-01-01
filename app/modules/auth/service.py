"""Authentication business logic, phone + password login, token rotation, and revocation."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.utils import utc_now
from app.core.config import settings
from app.core.exceptions import (
    BusinessRuleException,
    ForbiddenException,
    InvalidCredentialsException,
    UnauthorizedException,
)
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    mask_phone,
    needs_password_rehash,
    verify_password,
)
from app.modules.auth.models import RefreshToken
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    TokenPairResponse,
)
from app.modules.users.models import User
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserResponse

logger = get_logger(__name__)


class AuthService:
    """Service layer for phone + password authentication, JWT issuance, and rotation."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.auth_repo = AuthRepository(session)
        self.user_repo = UserRepository(session)

    async def _issue_token_pair(
        self,
        user: User,
        *,
        token_family: str | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[TokenPairResponse, str]:
        """Generate access & refresh tokens and persist the refresh token hash."""
        access_token = create_access_token(
            subject=str(user.id),
            is_superadmin=user.is_superadmin,
        )
        family = token_family or str(uuid.uuid4())
        refresh_token, expires_at = create_refresh_token(
            subject=str(user.id),
            token_family=family,
        )
        new_hash = hash_token(refresh_token)

        record = RefreshToken(
            user_id=user.id,
            token_hash=new_hash,
            token_family=family,
            expires_at=expires_at,
            user_agent=user_agent[:512] if user_agent else None,
            ip_address=ip_address[:45] if ip_address else None,
        )
        await self.auth_repo.create_refresh_token(record)

        token_pair = TokenPairResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )
        return token_pair, new_hash

    async def login(
        self,
        payload: LoginRequest,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> AuthResponse:
        """Authenticate phone number and password and issue JWT token pair."""
        clean_phone = payload.phone.strip()
        user = await self.user_repo.get_by_phone(clean_phone)

        if user is None or not verify_password(payload.password, user.password_hash):
            logger.warning(
                "Failed login attempt",
                extra={"extra_fields": {"phone": mask_phone(clean_phone)}},
            )
            raise InvalidCredentialsException()

        if not user.is_active:
            raise ForbiddenException(
                message="Your account is inactive. Please contact an administrator.",
                error_code="ACCOUNT_INACTIVE",
            )

        if needs_password_rehash(user.password_hash):
            user.password_hash = hash_password(payload.password)

        user.last_login_at = utc_now()
        tokens, _ = await self._issue_token_pair(
            user,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self.session.commit()
        await self.session.refresh(user)

        from app.modules.owner.repository import OwnerRepository

        owner_repo = OwnerRepository(self.session)
        desk_role, assigned_centre_ids = await owner_repo.get_desk_access_for_user(user)
        can_renew_insurance = await owner_repo.get_staff_can_renew_insurance(user)
        user_resp = UserResponse.model_validate(user).model_copy(
            update={
                "desk_role": desk_role,
                "assigned_centre_ids": assigned_centre_ids,
                "can_renew_insurance": can_renew_insurance,
            }
        )

        logger.info("User logged in", extra={"extra_fields": {"user_id": str(user.id)}})
        return AuthResponse(tokens=tokens, user=user_resp)

    async def refresh_tokens(
        self,
        refresh_token: str,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenPairResponse:
        """Validate and rotate a refresh token, detecting token reuse."""
        payload = decode_token(refresh_token, expected_type="refresh")
        token_hash = hash_token(refresh_token)
        stored_token = await self.auth_repo.get_by_token_hash(token_hash)

        if stored_token is None:
            raise UnauthorizedException(
                message="Refresh token is invalid.",
                error_code="INVALID_REFRESH_TOKEN",
            )

        now = utc_now()
        if stored_token.revoked_at is not None:
            await self.auth_repo.revoke_token_family(stored_token.token_family, now)
            await self.session.commit()
            logger.warning(
                "Refresh token reuse detected; family revoked",
                extra={"extra_fields": {"user_id": str(stored_token.user_id)}},
            )
            raise UnauthorizedException(
                message="Refresh token has already been revoked.",
                error_code="REFRESH_TOKEN_REVOKED",
            )

        if stored_token.expires_at <= now:
            raise UnauthorizedException(
                message="Refresh token has expired.",
                error_code="REFRESH_TOKEN_EXPIRED",
            )

        user_id = uuid.UUID(payload["sub"])
        user = await self.user_repo.get_by_id(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedException(
                message="User account is inactive or unavailable.",
                error_code="ACCOUNT_UNAVAILABLE",
            )

        tokens, new_hash = await self._issue_token_pair(
            user,
            token_family=stored_token.token_family,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self.auth_repo.revoke_token(stored_token, now, replaced_by_hash=new_hash)
        await self.session.commit()
        return tokens

    async def logout(self, user_id: uuid.UUID, payload: LogoutRequest) -> None:
        """Revoke the provided refresh token or all active sessions for the user."""
        now = utc_now()
        if payload.all_sessions:
            await self.auth_repo.revoke_all_user_tokens(user_id, now)
            await self.session.commit()
            return

        if payload.refresh_token:
            token_hash = hash_token(payload.refresh_token)
            stored = await self.auth_repo.get_by_token_hash(token_hash)
            if stored is not None and stored.user_id == user_id and stored.revoked_at is None:
                await self.auth_repo.revoke_token(stored, now)
                await self.session.commit()

    async def change_password(
        self,
        user: User,
        payload: ChangePasswordRequest,
    ) -> None:
        """Verify current password, update to new hash, and revoke active refresh tokens."""
        if not verify_password(payload.current_password, user.password_hash):
            raise InvalidCredentialsException(message="Current password is incorrect.")

        if payload.current_password == payload.new_password:
            raise BusinessRuleException("New password must differ from current password.")

        user.password_hash = hash_password(payload.new_password)
        await self.auth_repo.revoke_all_user_tokens(user.id, utc_now())
        await self.session.commit()
        logger.info("User changed password", extra={"extra_fields": {"user_id": str(user.id)}})
