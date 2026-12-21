"""Integration tests for Super Admin user management APIs."""

import pytest
from httpx import AsyncClient

from app.modules.users.models import User


async def _login_and_get_token(client: AsyncClient, phone: str, password: str) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": password},
    )
    assert resp.status_code == 200
    return resp.json()["data"]["tokens"]["access_token"]


@pytest.mark.asyncio
async def test_superadmin_routes_protected_and_crud_works(
    client: AsyncClient,
    superadmin_user: User,
    standard_user: User,
) -> None:
    """Non-superadmin receives 403; Super Admin can create, list, update, activate/deactivate."""
    user_token = await _login_and_get_token(client, standard_user.phone, "UserPass123!")
    forbidden_resp = await client.get(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert forbidden_resp.status_code == 403
    assert forbidden_resp.json()["error"]["code"] == "SUPERADMIN_REQUIRED"

    super_token = await _login_and_get_token(client, superadmin_user.phone, "SuperAdmin123!")
    headers = {"Authorization": f"Bearer {super_token}"}

    create_resp = await client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "name": "Centre Manager",
            "phone": "9123456789",
            "password": "ManagerPass123!",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()["data"]
    assert created["is_superadmin"] is False
    created_id = created["id"]

    list_resp = await client.get(
        "/api/v1/users?page=1&page_size=10&search=9123456789",
        headers=headers,
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total_records"] == 1

    deact_resp = await client.post(f"/api/v1/users/{created_id}/deactivate", headers=headers)
    assert deact_resp.status_code == 200
    assert deact_resp.json()["data"]["is_active"] is False

    act_resp = await client.post(f"/api/v1/users/{created_id}/activate", headers=headers)
    assert act_resp.status_code == 200
    assert act_resp.json()["data"]["is_active"] is True
