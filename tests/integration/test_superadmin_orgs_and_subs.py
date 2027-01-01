"""Integration tests for Super Admin organisations, emails, trials, and per-centre billing."""

import pytest
from httpx import AsyncClient

from app.modules.users.models import User


async def _login_headers(client: AsyncClient, phone: str, password: str) -> dict[str, str]:
    res = await client.post("/api/v1/auth/login", json={"phone": phone, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["data"]["tokens"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_organisation_owner_email_roundtrip(
    client: AsyncClient,
    superadmin_user: User,
) -> None:
    headers = await _login_headers(client, superadmin_user.phone, "SuperAdmin123!")

    create_res = await client.post(
        "/api/v1/superadmin/organisations",
        headers=headers,
        json={
            "name": "Email Test PUC",
            "owner_name": "Test Owner",
            "owner_phone": "9111111111",
            "owner_email": "Owner@Example.com",
            "owner_password": "Password123!",
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()["data"]
    assert created["owner_email"] == "owner@example.com"

    list_res = await client.get(
        "/api/v1/superadmin/organisations?search=Email%20Test%20PUC",
        headers=headers,
    )
    assert list_res.status_code == 200, list_res.text
    assert list_res.json()["data"][0]["owner_email"] == "owner@example.com"

    patch_res = await client.patch(
        f"/api/v1/superadmin/organisations/{created['id']}",
        headers=headers,
        json={"owner_email": "updated@example.com"},
    )
    assert patch_res.status_code == 200, patch_res.text
    assert patch_res.json()["data"]["owner_email"] == "updated@example.com"


@pytest.mark.asyncio
async def test_trial_subscription_syncs_organisation_status_and_renew_activates(
    client: AsyncClient,
    superadmin_user: User,
) -> None:
    headers = await _login_headers(client, superadmin_user.phone, "SuperAdmin123!")

    plan_res = await client.post(
        "/api/v1/superadmin/plans",
        headers=headers,
        json={
            "name": "Trial Plan",
            "pricing_model": "Flat",
            "monthly_price": "500.00",
            "yearly_price": "5000.00",
            "trial_enabled": True,
            "trial_days": 14,
            "max_centres": 2,
            "max_staff": 5,
        },
    )
    assert plan_res.status_code == 201, plan_res.text
    plan_id = plan_res.json()["data"]["id"]

    org_res = await client.post(
        "/api/v1/superadmin/organisations",
        headers=headers,
        json={
            "name": "Trial Sync PUC",
            "owner_name": "Trial Owner",
            "owner_phone": "9222222222",
            "owner_password": "Password123!",
        },
    )
    assert org_res.status_code == 201, org_res.text
    org_id = org_res.json()["data"]["id"]

    sub_res = await client.post(
        "/api/v1/superadmin/subscriptions",
        headers=headers,
        json={
            "organisation_id": org_id,
            "plan_id": plan_id,
            "billing_cycle": "Monthly",
            "duration_days": 14,
            "is_trial": True,
        },
    )
    assert sub_res.status_code == 201, sub_res.text
    sub_id = sub_res.json()["data"]["id"]

    org_trial_list = await client.get(
        "/api/v1/superadmin/organisations?status=Trial",
        headers=headers,
    )
    assert org_trial_list.status_code == 200, org_trial_list.text
    assert any(o["id"] == org_id and o["status"] == "Trial" for o in org_trial_list.json()["data"])

    sub_trial_list = await client.get(
        "/api/v1/superadmin/subscriptions?status=Trial",
        headers=headers,
    )
    assert sub_trial_list.status_code == 200, sub_trial_list.text
    assert any(s["id"] == sub_id and s["status"] == "Trial" for s in sub_trial_list.json()["data"])

    renew_res = await client.post(
        f"/api/v1/superadmin/subscriptions/{sub_id}/renew",
        headers=headers,
    )
    assert renew_res.status_code == 200, renew_res.text
    assert renew_res.json()["data"]["status"] == "Active"

    org_active_list = await client.get(
        "/api/v1/superadmin/organisations?status=Active",
        headers=headers,
    )
    assert org_active_list.status_code == 200, org_active_list.text
    assert any(
        o["id"] == org_id and o["status"] == "Active" for o in org_active_list.json()["data"]
    )


@pytest.mark.asyncio
async def test_per_centre_upfront_billing_enforces_purchased_centres_and_scales_staff(
    client: AsyncClient,
    superadmin_user: User,
) -> None:
    admin_headers = await _login_headers(client, superadmin_user.phone, "SuperAdmin123!")

    plan_res = await client.post(
        "/api/v1/superadmin/plans",
        headers=admin_headers,
        json={
            "name": "Per Centre Pro",
            "pricing_model": "Per-Centre",
            "monthly_price": "100.00",
            "yearly_price": "1000.00",
            "max_centres": 10,
            "max_staff": 3,
        },
    )
    assert plan_res.status_code == 201, plan_res.text
    plan_id = plan_res.json()["data"]["id"]

    org_res = await client.post(
        "/api/v1/superadmin/organisations",
        headers=admin_headers,
        json={
            "name": "Multi Centre PUC",
            "owner_name": "Multi Owner",
            "owner_phone": "9333333333",
            "owner_password": "Password123!",
            "plan_id": plan_id,
            "billing_cycle": "Monthly",
            "purchased_centres": 2,
            "payment_amount": "200.00",
            "payment_reference": "PAY-UPFRONT-2",
        },
    )
    assert org_res.status_code == 201, org_res.text
    org_data = org_res.json()["data"]
    assert org_data["purchased_centres"] == 2
    assert org_data["centres_limit"] == 2

    sub_detail = await client.get(
        f"/api/v1/superadmin/subscriptions/{org_data['subscription_id']}",
        headers=admin_headers,
    )
    assert sub_detail.status_code == 200, sub_detail.text
    assert sub_detail.json()["data"]["centres_limit"] == 2
    assert sub_detail.json()["data"]["staff_limit"] == 6

    owner_headers = await _login_headers(client, "9333333333", "Password123!")
    for idx in (1, 2):
        c_res = await client.post(
            "/api/v1/owner/centres",
            headers=owner_headers,
            json={
                "name": f"Centre {idx}",
                "district": "Ernakulam",
                "address": f"Road {idx}",
                "phone": f"944444444{idx}",
            },
        )
        assert c_res.status_code == 201, c_res.text

    c3_res = await client.post(
        "/api/v1/owner/centres",
        headers=owner_headers,
        json={
            "name": "Centre 3",
            "district": "Ernakulam",
            "address": "Road 3",
            "phone": "9444444443",
        },
    )
    assert c3_res.status_code in (400, 422), c3_res.text
    assert c3_res.json()["error"]["code"] == "CENTRE_LIMIT_REACHED"
