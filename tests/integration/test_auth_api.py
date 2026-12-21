"""Integration tests for phone + password authentication and health checks."""

import pytest
from httpx import AsyncClient

from app.modules.users.models import User


@pytest.mark.asyncio
async def test_health_endpoints(client: AsyncClient) -> None:
    """Liveness and readiness endpoints should return 200 OK."""
    live_resp = await client.get("/health/live")
    assert live_resp.status_code == 200
    assert live_resp.json() == {"status": "alive"}
    assert "x-request-id" in live_resp.headers

    ready_resp = await client.get("/health/ready")
    assert ready_resp.status_code == 200
    assert ready_resp.json() == {"status": "ready"}


@pytest.mark.asyncio
async def test_login_me_refresh_logout_flow(
    client: AsyncClient,
    superadmin_user: User,
) -> None:
    """Full authentication lifecycle: login, me, refresh rotation, reuse detection, logout."""
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"phone": superadmin_user.phone, "password": "SuperAdmin123!"},
    )
    assert login_resp.status_code == 200
    data = login_resp.json()["data"]
    assert "password_hash" not in data["user"]
    assert data["user"]["is_superadmin"] is True
    access_token = data["tokens"]["access_token"]
    refresh_token = data["tokens"]["refresh_token"]

    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["data"]["phone"] == superadmin_user.phone

    refresh_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert refresh_resp.status_code == 200
    new_refresh = refresh_resp.json()["data"]["refresh_token"]
    assert new_refresh != refresh_token

    reuse_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert reuse_resp.status_code == 401
    assert reuse_resp.json()["error"]["code"] == "REFRESH_TOKEN_REVOKED"

    logout_resp = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"all_sessions": True},
    )
    assert logout_resp.status_code == 200


@pytest.mark.asyncio
async def test_inactive_user_cannot_login(
    client: AsyncClient,
    standard_user: User,
    db_session,
) -> None:
    """Inactive users are blocked from logging in."""
    standard_user.is_active = False
    await db_session.commit()

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"phone": standard_user.phone, "password": "UserPass123!"},
    )
    assert login_resp.status_code == 403
    assert login_resp.json()["error"]["code"] == "ACCOUNT_INACTIVE"
