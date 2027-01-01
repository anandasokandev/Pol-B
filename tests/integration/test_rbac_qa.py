"""QA test suite for Desk Role-Based Permissions (Owner, Manager, Operator) & Centre Scoping."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.superadmin.models import Centre, CentreStaff, Organisation
from app.modules.users.models import User


async def _login(client: AsyncClient, phone: str, password: str) -> tuple[str, dict]:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": password},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    return data["tokens"]["access_token"], data["user"]


async def _seed_rbac_org(
    db_session: AsyncSession,
) -> tuple[User, User, User, Centre, Centre]:
    owner = User(
        name="RBAC Owner",
        phone="9840000001",
        password_hash=hash_password("OwnerPass123!"),
        is_superadmin=False,
        is_active=True,
    )
    manager = User(
        name="RBAC Manager",
        phone="9840000002",
        password_hash=hash_password("ManagerPass123!"),
        is_superadmin=False,
        is_active=True,
    )
    operator = User(
        name="RBAC Operator",
        phone="9840000003",
        password_hash=hash_password("OperatorPass123!"),
        is_superadmin=False,
        is_active=True,
    )
    db_session.add_all([owner, manager, operator])
    await db_session.flush()

    org = Organisation(
        code=f"ORG-{uuid.uuid4().hex[:6].upper()}",
        name="RBAC Org",
        owner_user_id=owner.id,
        owner_name=owner.name,
        owner_phone=owner.phone,
        status="Active",
    )
    db_session.add(org)
    await db_session.flush()

    c1 = Centre(
        organisation_id=org.id,
        code=f"CTR-{uuid.uuid4().hex[:6].upper()}",
        name="Centre One",
        district="Idukki",
        address="Road 1",
        phone="9800000201",
        status="Active",
        insurance_enabled=True,
        puc_records_count=0,
    )
    c2 = Centre(
        organisation_id=org.id,
        code=f"CTR-{uuid.uuid4().hex[:6].upper()}",
        name="Centre Two",
        district="Ernakulam",
        address="Road 2",
        phone="9800000202",
        status="Active",
        puc_records_count=0,
    )
    db_session.add_all([c1, c2])
    await db_session.flush()

    # Assign Manager and Operator ONLY to Centre One (c1)
    db_session.add_all(
        [
            CentreStaff(centre_id=c1.id, user_id=manager.id, role="Manager", is_active=True),
            CentreStaff(centre_id=c1.id, user_id=operator.id, role="Operator", is_active=True),
        ]
    )
    await db_session.commit()
    return owner, manager, operator, c1, c2


@pytest.mark.asyncio
async def test_rbac_auth_me_and_login_roles(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-RBAC-001: Login & /me return exact desk_role and assigned_centre_ids."""
    owner, manager, operator, c1, c2 = await _seed_rbac_org(db_session)

    o_tok, o_user = await _login(client, owner.phone, "OwnerPass123!")
    assert o_user["desk_role"] == "Owner"
    assert set(o_user["assigned_centre_ids"]) == {str(c1.id), str(c2.id)}
    assert o_user["can_renew_insurance"] is True

    m_tok, m_user = await _login(client, manager.phone, "ManagerPass123!")
    assert m_user["desk_role"] == "Manager"
    assert m_user["assigned_centre_ids"] == [str(c1.id)]
    assert m_user["can_renew_insurance"] is True

    op_tok, op_user = await _login(client, operator.phone, "OperatorPass123!")
    assert op_user["desk_role"] == "Operator"
    assert op_user["assigned_centre_ids"] == [str(c1.id)]
    assert op_user["can_renew_insurance"] is False

    me_op = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {op_tok}"})
    assert me_op.status_code == 200
    assert me_op.json()["data"]["desk_role"] == "Operator"


@pytest.mark.asyncio
async def test_rbac_puc_entry_and_owner_only_delete(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-RBAC-002: Operator/Manager scoped to c1; ONLY Owner can delete PUC records."""
    owner, manager, operator, c1, c2 = await _seed_rbac_org(db_session)
    h_own = {"Authorization": f"Bearer {(await _login(client, owner.phone, 'OwnerPass123!'))[0]}"}
    h_mgr = {
        "Authorization": f"Bearer {(await _login(client, manager.phone, 'ManagerPass123!'))[0]}"
    }
    h_op = {
        "Authorization": f"Bearer {(await _login(client, operator.phone, 'OperatorPass123!'))[0]}"
    }

    # Operator creates PUC record in c1 -> 201; in c2 -> 403
    r1 = await client.post(
        "/api/v1/owner/puc-records",
        headers=h_op,
        json={
            "customer_name": "Op Entry",
            "customer_phone": "+919876541001",
            "rc_number": "KL07OP0001",
            "centre_id": str(c1.id),
        },
    )
    assert r1.status_code == 201
    rec_id = r1.json()["data"]["id"]

    assert (
        await client.post(
            "/api/v1/owner/puc-records",
            headers=h_op,
            json={
                "customer_name": "Cross Centre",
                "customer_phone": "+919876541002",
                "rc_number": "KL07OP0002",
                "centre_id": str(c2.id),
            },
        )
    ).status_code == 403

    # Operator & Manager cannot delete PUC records -> 403; Owner -> 204
    assert (
        await client.delete(f"/api/v1/owner/puc-records/{rec_id}", headers=h_op)
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/owner/puc-records/{rec_id}", headers=h_mgr)
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/owner/puc-records/{rec_id}", headers=h_own)
    ).status_code == 204


@pytest.mark.asyncio
async def test_rbac_finance_reports_and_insurance(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-RBAC-003: Finance & Reports blocked for Operator (403); Insurance open to all (scoped)."""
    _, manager, operator, c1, c2 = await _seed_rbac_org(db_session)
    h_mgr = {
        "Authorization": f"Bearer {(await _login(client, manager.phone, 'ManagerPass123!'))[0]}"
    }
    h_op = {
        "Authorization": f"Bearer {(await _login(client, operator.phone, 'OperatorPass123!'))[0]}"
    }

    # Finance and reports are restricted to Manager/Owner; Manager is scoped to c1.
    assert (await client.get("/api/v1/owner/finance", headers=h_op)).status_code == 403
    assert (
        await client.get(f"/api/v1/owner/reports?centre_id={c1.id}", headers=h_op)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/owner/reports?centre_id={c2.id}", headers=h_op)
    ).status_code == 403

    assert (
        await client.get(f"/api/v1/owner/finance?centre_id={c1.id}", headers=h_mgr)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/owner/finance?centre_id={c2.id}", headers=h_mgr)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/owner/reports?centre_id={c2.id}", headers=h_mgr)
    ).status_code == 403

    # Insurance policy issuance requires can_renew_insurance; the default Operator is denied.
    assert (
        await client.post(
            "/api/v1/owner/insurance/policies",
            headers=h_op,
            json={
                "centre_id": str(c1.id),
                "customer_name": "Ins User",
                "customer_phone": "+919876541003",
                "rc_number": "KL07IN1003",
                "insurer": "Bajaj Allianz",
                "premium_amount": 5000,
                "expiry_date": "2027-01-01",
            },
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/owner/insurance/policies",
            headers=h_op,
            json={
                "centre_id": str(c2.id),
                "customer_name": "Ins User 2",
                "customer_phone": "+919876541004",
                "rc_number": "KL07IN1004",
                "insurer": "Bajaj Allianz",
                "premium_amount": 5000,
                "expiry_date": "2027-01-01",
            },
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_rbac_centres_staff_and_settings(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-RBAC-004: Manager manages c1 Operators; Operator blocked; Settings PUT Owner-only."""
    _, manager, operator, c1, c2 = await _seed_rbac_org(db_session)
    h_mgr = {
        "Authorization": f"Bearer {(await _login(client, manager.phone, 'ManagerPass123!'))[0]}"
    }
    h_op = {
        "Authorization": f"Bearer {(await _login(client, operator.phone, 'OperatorPass123!'))[0]}"
    }

    # Centres & Staff blocked for Operator
    assert (await client.get("/api/v1/owner/centres", headers=h_op)).status_code == 403
    assert (await client.get("/api/v1/owner/staff", headers=h_op)).status_code == 403

    # Manager sees only c1 in centres, cannot create new centre (Owner-only)
    c_list = await client.get("/api/v1/owner/centres", headers=h_mgr)
    assert c_list.status_code == 200
    assert c_list.json()["data"]["total_count"] == 1
    assert (
        await client.post(
            "/api/v1/owner/centres",
            headers=h_mgr,
            json={"name": "New", "district": "Idukki", "address": "Rd", "phone": "9876541111"},
        )
    ).status_code == 403

    # Manager can create Operator in c1 (201), cannot create Manager (403) or in c2 (403)
    assert (
        await client.post(
            "/api/v1/owner/staff",
            headers=h_mgr,
            json={
                "name": "New Op",
                "phone": "9876541099",
                "role": "Operator",
                "centre_ids": [str(c1.id)],
                "password": "StaffPass123!",
            },
        )
    ).status_code == 201
    assert (
        await client.post(
            "/api/v1/owner/staff",
            headers=h_mgr,
            json={
                "name": "New Mgr",
                "phone": "9876541098",
                "role": "Manager",
                "centre_ids": [str(c1.id)],
                "password": "StaffPass123!",
            },
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/owner/staff",
            headers=h_mgr,
            json={
                "name": "Other Centre Op",
                "phone": "9876541097",
                "role": "Operator",
                "centre_ids": [str(c2.id)],
                "password": "StaffPass123!",
            },
        )
    ).status_code == 403

    # Settings: GET allowed for Operator/Manager, PUT blocked (403)
    assert (await client.get("/api/v1/owner/settings", headers=h_op)).status_code == 200
    assert (
        await client.put(
            "/api/v1/owner/settings/service-rates",
            headers=h_op,
            json={"data": {"two_wheeler_petrol": 999}},
        )
    ).status_code == 403
    assert (
        await client.put(
            "/api/v1/owner/settings/service-rates",
            headers=h_mgr,
            json={"data": {"two_wheeler_petrol": 999}},
        )
    ).status_code == 403
