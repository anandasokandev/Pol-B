"""Unit tests for security utilities, configuration, and pagination."""

from datetime import timedelta

import pytest

from app.common.pagination import PaginatedResponse, PaginationParams
from app.core.config import Environment, Settings
from app.core.exceptions import UnauthorizedException
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    mask_phone,
    verify_password,
)


def test_password_hashing_and_verification() -> None:
    """Argon2 hashing should verify correct passwords and reject wrong ones."""
    hashed = hash_password("StrongPassword123!")
    assert hashed != "StrongPassword123!"
    assert verify_password("StrongPassword123!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_access_and_refresh_tokens() -> None:
    """JWT access and refresh tokens should decode with expected claims."""
    access = create_access_token(subject="user-123", is_superadmin=True)
    decoded_access = decode_token(access, expected_type="access")
    assert decoded_access["sub"] == "user-123"
    assert decoded_access["is_superadmin"] is True

    refresh, _ = create_refresh_token(subject="user-123", token_family="fam-1")
    decoded_refresh = decode_token(refresh, expected_type="refresh")
    assert decoded_refresh["sub"] == "user-123"
    assert decoded_refresh["family"] == "fam-1"


def test_decode_token_rejects_wrong_type_and_expired() -> None:
    """Decoding a token with wrong type or expired signature should raise UnauthorizedException."""
    access = create_access_token(subject="user-123")
    with pytest.raises(UnauthorizedException):
        decode_token(access, expected_type="refresh")

    expired = create_access_token(subject="user-123", expires_delta=timedelta(seconds=-5))
    with pytest.raises(UnauthorizedException):
        decode_token(expired, expected_type="access")


def test_hash_token_and_mask_phone() -> None:
    """Token hashes are deterministic SHA-256 hex strings and phones are masked."""
    digest = hash_token("sample-token")
    assert len(digest) == 64
    assert digest == hash_token("sample-token")
    assert mask_phone("9876543210") == "******3210"


def test_pagination_response_calculation() -> None:
    """PaginatedResponse should calculate total_pages and offset accurately."""
    params = PaginationParams(page=2, page_size=10)
    assert params.offset == 10

    page = PaginatedResponse.create(
        data=["a", "b"],
        current_page=2,
        page_size=10,
        total_records=25,
    )
    assert page.total_pages == 3
    assert page.total_records == 25


def test_production_settings_validation() -> None:
    """Production environment should reject DEBUG=True or default SECRET_KEY."""
    with pytest.raises(ValueError):
        Settings(
            ENVIRONMENT=Environment.PRODUCTION,
            DEBUG=True,
            SECRET_KEY="a-very-long-secure-production-secret-key-value",
        )

    with pytest.raises(ValueError):
        Settings(
            ENVIRONMENT=Environment.PRODUCTION,
            DEBUG=False,
            SECRET_KEY="change-me-to-a-long-random-secret-key-at-least-32-chars",
        )
