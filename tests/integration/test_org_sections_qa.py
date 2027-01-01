"""Comprehensive QA test suite (positive + negative) for all Organisation sections."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.superadmin.models import Centre, Organisation, Plan, Subscription
from app.modules.users.models import User


async def _login_token(client: AsyncClient, phone: str, password: str) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["tokens"]["access_token"]


async def _seed_org(
    db_session: AsyncSession,
    *,
    phone: str,
    with_subscription: bool = False,
    max_centres: int = 5,
    insurance_enabled: bool = False,
) -> tuple[User, Organisation, Centre]:
    owner = User(
        name="QA Owner",
        phone=phone,
        email=f"{phone}@example.com",
        password_hash=hash_password("OwnerPass123!"),
        is_superadmin=False,
        is_active=True,
    )
    db_session.add(owner)
    await db_session.flush()

    org = Organisation(
        code=f"ORG-{uuid.uuid4().hex[:6].upper()}",
        name="QA Enterprise Org",
        owner_user_id=owner.id,
        owner_name=owner.name,
        owner_phone=owner.phone,
        status="Active",
    )
    db_session.add(org)
    await db_session.flush()

    centre = Centre(
        organisation_id=org.id,
        code=f"CTR-{uuid.uuid4().hex[:6].upper()}",
        name="Thodupuzha Main",
        district="Idukki",
        address="Main Road, Thodupuzha",
        phone="9800000099",
        status="Active",
        insurance_enabled=insurance_enabled,
        puc_records_count=0,
    )
    db_session.add(centre)

    if with_subscription:
        uid = uuid.uuid4().hex[:6]
        plan = Plan(
            slug=f"qa-plan-{uid}",
            name=f"QA Plan {uid}",
            pricing_model="Flat",
            monthly_price=499,
            yearly_price=4990,
            max_centres=max_centres,
            max_staff=15,
            status="Active",
        )
        db_session.add(plan)
        await db_session.flush()

        sub = Subscription(
            code=f"SUB-{uid.upper()}",
            organisation_id=org.id,
            plan_id=plan.id,
            billing_cycle="Monthly",
            status="Active",
            started_at=datetime.now(UTC) - timedelta(days=1),
            expires_at=datetime.now(UTC) + timedelta(days=30),
        )
        db_session.add(sub)

    await db_session.commit()
    return owner, org, centre


# ============================================================================
# 1. OVERVIEW & REPORTS
# ============================================================================


@pytest.mark.asyncio
async def test_overview_and_reports_positive_and_negative(
    client: AsyncClient,
    db_session: AsyncSession,
    standard_user: User,
) -> None:
    """Overview & Reports: KPIs, centre filter, invalid centre -> 404, no-org -> 403."""
    assert (await client.get("/api/v1/owner/overview")).status_code == 401
    std_tok = await _login_token(client, standard_user.phone, "UserPass123!")
    assert (
        await client.get("/api/v1/owner/overview", headers={"Authorization": f"Bearer {std_tok}"})
    ).status_code == 403

    owner, _, centre = await _seed_org(db_session, phone="9830000001")
    tok = await _login_token(client, owner.phone, "OwnerPass123!")
    h = {"Authorization": f"Bearer {tok}"}

    await client.post(
        "/api/v1/owner/puc-records",
        headers=h,
        json={
            "customer_name": "KPI User",
            "customer_phone": "+919876540001",
            "rc_number": "KL07AA0001",
            "centre_id": str(centre.id),
            "test_fee": 150,
            "status": "Passed",
        },
    )

    ovr = await client.get("/api/v1/owner/overview", headers=h)
    assert ovr.status_code == 200
    assert ovr.json()["data"]["tests_count"] == 1
    assert ovr.json()["data"]["collections_total"] == 150.0

    rep = await client.get("/api/v1/owner/reports", headers=h)
    assert rep.status_code == 200
    assert rep.json()["data"]["puc_tests"] == 1

    # Negative: non-owned centre_id
    assert (
        await client.get(f"/api/v1/owner/overview?centre_id={uuid.uuid4()}", headers=h)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/owner/reports?centre_id={uuid.uuid4()}", headers=h)
    ).status_code == 404


# ============================================================================
# 2. CUSTOMERS (POSITIVE + NEGATIVE)
# ============================================================================


@pytest.mark.asyncio
async def test_customers_crud_and_negative_cases(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Customers: CRUD, duplicate phone (409), invalid payloads (422), cross-org (404)."""
    owner1, _, c1 = await _seed_org(db_session, phone="9830000002")
    owner2, _, c2 = await _seed_org(db_session, phone="9830000003")
    h1 = {"Authorization": f"Bearer {await _login_token(client, owner1.phone, 'OwnerPass123!')}"}
    h2 = {"Authorization": f"Bearer {await _login_token(client, owner2.phone, 'OwnerPass123!')}"}

    # Create Business customer
    c_resp = await client.post(
        "/api/v1/owner/customers",
        headers=h1,
        json={
            "centre_id": str(c1.id),
            "name": "Biju Fleet",
            "phone": "+919876540003",
            "customer_type": "Business",
            "reminder_consent": "Opted in",
            "linked_rc_numbers": "KL07AA1111",
        },
    )
    assert c_resp.status_code == 201
    cid = c_resp.json()["data"]["id"]

    # Duplicate normalized phone -> 409
    dup = await client.post(
        "/api/v1/owner/customers",
        headers=h1,
        json={"centre_id": str(c1.id), "name": "Biju Dup", "phone": "9876540003"},
    )
    assert dup.status_code == 409

    # Negative: non-owned centre_id -> 404
    assert (
        await client.post(
            "/api/v1/owner/customers",
            headers=h1,
            json={"centre_id": str(c2.id), "name": "Cross", "phone": "9876549999"},
        )
    ).status_code == 404

    # Negative: invalid fields -> 422
    for bad in [
        {"name": "", "phone": "9876541111"},
        {"name": "Ok", "phone": "123"},
        {"name": "Ok", "phone": "9876541111", "customer_type": "VIP"},
        {"name": "Ok", "phone": "9876541111", "reminder_consent": "Maybe"},
    ]:
        assert (
            await client.post("/api/v1/owner/customers", headers=h1, json=bad)
        ).status_code == 422

    # Update & cross-org update
    upd = await client.patch(
        f"/api/v1/owner/customers/{cid}",
        headers=h1,
        json={"name": "Biju Updated", "phone": "+919876540003", "reminder_consent": "Opted out"},
    )
    assert upd.status_code == 200
    assert upd.json()["data"]["reminder_consent"] == "Opted out"

    assert (
        await client.patch(
            f"/api/v1/owner/customers/{cid}",
            headers=h2,
            json={"name": "Hack", "phone": "9876540003"},
        )
    ).status_code == 404


# ============================================================================
# 3. CENTRES & SUBSCRIPTION LIMITS (POSITIVE + NEGATIVE)
# ============================================================================


@pytest.mark.asyncio
async def test_centres_limits_and_negative_cases(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Centres: No-sub blocked, plan max_centres enforced, validation (422), cross-org (404)."""
    owner_nosub, _, _ = await _seed_org(db_session, phone="9830000004", with_subscription=False)
    h_nosub = {
        "Authorization": f"Bearer {await _login_token(client, owner_nosub.phone, 'OwnerPass123!')}"
    }
    assert (
        await client.post(
            "/api/v1/owner/centres",
            headers=h_nosub,
            json={"name": "Blocked", "district": "Idukki", "address": "Rd", "phone": "9876540004"},
        )
    ).status_code in (400, 402, 403, 422)

    # Plan with max_centres=1 (already has 1 seeded centre -> creating 2nd must fail)
    owner_lim, _, _ = await _seed_org(
        db_session, phone="9830000005", with_subscription=True, max_centres=1
    )
    h_lim = {
        "Authorization": f"Bearer {await _login_token(client, owner_lim.phone, 'OwnerPass123!')}"
    }
    assert (
        await client.post(
            "/api/v1/owner/centres",
            headers=h_lim,
            json={
                "name": "Over Limit",
                "district": "Idukki",
                "address": "Rd",
                "phone": "9876540005",
            },
        )
    ).status_code in (400, 403, 422)

    # Plan with max_centres=5 -> create, update, invalid status, cross-org
    owner_ok, _, c_ok = await _seed_org(
        db_session, phone="9830000006", with_subscription=True, max_centres=5
    )
    h_ok = {
        "Authorization": f"Bearer {await _login_token(client, owner_ok.phone, 'OwnerPass123!')}"
    }

    created = await client.post(
        "/api/v1/owner/centres",
        headers=h_ok,
        json={
            "name": "Branch 2",
            "district": "Kottayam",
            "address": "KK Rd",
            "phone": "9876540006",
        },
    )
    assert created.status_code == 201
    cid = created.json()["data"]["id"]

    # Invalid centre status -> 422
    assert (
        await client.patch(
            f"/api/v1/owner/centres/{cid}/status", headers=h_ok, json={"status": "Deleted"}
        )
    ).status_code == 422

    # Cross-org update -> 404
    assert (
        await client.patch(
            f"/api/v1/owner/centres/{c_ok.id}/status", headers=h_lim, json={"status": "Inactive"}
        )
    ).status_code == 404


# ============================================================================
# 4. STAFF MANAGEMENT (POSITIVE + NEGATIVE)
# ============================================================================


@pytest.mark.asyncio
async def test_staff_crud_permissions_and_negative_cases(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Staff: Create, duplicate phone, invalid role, staff login, deactivate blocks access."""
    owner, _, c1 = await _seed_org(db_session, phone="9830000007", with_subscription=True)
    owner2, _, c2 = await _seed_org(db_session, phone="9830000008", with_subscription=True)
    h1 = {"Authorization": f"Bearer {await _login_token(client, owner.phone, 'OwnerPass123!')}"}

    stf = await client.post(
        "/api/v1/owner/staff",
        headers=h1,
        json={
            "name": "Riya",
            "phone": "9876540007",
            "role": "Operator",
            "centre_ids": [str(c1.id)],
            "password": "StaffPass123!",
        },
    )
    assert stf.status_code == 201
    sid = stf.json()["data"]["id"]

    # Duplicate phone -> 409/422
    dup = await client.post(
        "/api/v1/owner/staff",
        headers=h1,
        json={
            "name": "Riya 2",
            "phone": "9876540007",
            "role": "Manager",
            "centre_ids": [str(c1.id)],
            "password": "StaffPass123!",
        },
    )
    assert dup.status_code in (400, 409, 422)

    # Invalid role -> 422; empty centre_ids -> 422; other org centre -> 404/422
    assert (
        await client.post(
            "/api/v1/owner/staff",
            headers=h1,
            json={
                "name": "Bad",
                "phone": "9876540099",
                "role": "Admin",
                "centre_ids": [str(c1.id)],
            },
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/owner/staff",
            headers=h1,
            json={"name": "Bad", "phone": "9876540099", "role": "Operator", "centre_ids": []},
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/owner/staff",
            headers=h1,
            json={
                "name": "Bad",
                "phone": "9876540099",
                "role": "Operator",
                "centre_ids": [str(c2.id)],
            },
        )
    ).status_code in (403, 404, 422)

    # Active staff can access /owner/overview
    stf_tok = await _login_token(client, "9876540007", "StaffPass123!")
    assert (
        await client.get("/api/v1/owner/overview", headers={"Authorization": f"Bearer {stf_tok}"})
    ).status_code == 200

    # Deactivate staff -> login fails (401/403)
    assert (
        await client.patch(
            f"/api/v1/owner/staff/{sid}/status", headers=h1, json={"status": "Inactive"}
        )
    ).status_code == 200
    deact_login = await client.post(
        "/api/v1/auth/login", json={"phone": "9876540007", "password": "StaffPass123!"}
    )
    assert deact_login.status_code in (401, 403)

    # Cross-org staff update -> 404
    h2 = {"Authorization": f"Bearer {await _login_token(client, owner2.phone, 'OwnerPass123!')}"}
    assert (
        await client.patch(
            f"/api/v1/owner/staff/{sid}/status", headers=h2, json={"status": "Active"}
        )
    ).status_code == 404


# ============================================================================
# 5. RENEWALS (POSITIVE + NEGATIVE)
# ============================================================================


@pytest.mark.asyncio
async def test_renewals_buckets_followup_and_negative_cases(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Renewals: Buckets, follow-up update, invalid status (422), cross-org (404)."""
    owner, _, c1 = await _seed_org(db_session, phone="9830000009")
    owner2, _, _ = await _seed_org(db_session, phone="9830000010")
    h1 = {"Authorization": f"Bearer {await _login_token(client, owner.phone, 'OwnerPass123!')}"}
    h2 = {"Authorization": f"Bearer {await _login_token(client, owner2.phone, 'OwnerPass123!')}"}

    exp_past = (datetime.now(UTC) - timedelta(days=3)).isoformat()
    r1 = await client.post(
        "/api/v1/owner/puc-records",
        headers=h1,
        json={
            "customer_name": "Expired User",
            "customer_phone": "+919876540010",
            "rc_number": "KL07RN0010",
            "centre_id": str(c1.id),
            "valid_until": exp_past,
        },
    )
    rec_id = r1.json()["data"]["id"]

    overdue = await client.get("/api/v1/owner/renewals?bucket=overdue", headers=h1)
    assert overdue.status_code == 200
    assert overdue.json()["data"]["total"] >= 1

    fu = await client.patch(
        f"/api/v1/owner/renewals/{rec_id}/followup",
        headers=h1,
        json={"followup_status": "Contacted", "notes": "Spoke"},
    )
    assert fu.status_code == 200

    # Negative: invalid followup_status -> 422; cross-org -> 404
    assert (
        await client.patch(
            f"/api/v1/owner/renewals/{rec_id}/followup",
            headers=h1,
            json={"followup_status": "BogusStatus"},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/owner/renewals/{rec_id}/followup",
            headers=h2,
            json={"followup_status": "Contacted"},
        )
    ).status_code == 404


# ============================================================================
# 6. FINANCE & DAILY CLOSING (POSITIVE + NEGATIVE)
# ============================================================================


@pytest.mark.asyncio
async def test_finance_and_daily_closing_positive_and_negative(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Finance: Income/Expense, negative validations (422), cross-org (404), closing."""
    owner, _, c1 = await _seed_org(db_session, phone="9830000011")
    owner2, _, c2 = await _seed_org(db_session, phone="9830000012")
    h1 = {"Authorization": f"Bearer {await _login_token(client, owner.phone, 'OwnerPass123!')}"}
    h2 = {"Authorization": f"Bearer {await _login_token(client, owner2.phone, 'OwnerPass123!')}"}

    inc = await client.post(
        "/api/v1/owner/finance/transactions",
        headers=h1,
        json={
            "centre_id": str(c1.id),
            "tx_type": "Income",
            "category": "Misc",
            "description": "Extra fee",
            "payment_mode": "Cash",
            "amount": 1000,
        },
    )
    assert inc.status_code == 201
    tx_id = inc.json()["data"]["id"]

    # Negative: <=0 amount, bad tx_type, bad payment_mode, non-owned centre
    for bad in [
        {
            "centre_id": str(c1.id),
            "tx_type": "Expense",
            "category": "A",
            "description": "B",
            "amount": -10,
        },
        {
            "centre_id": str(c1.id),
            "tx_type": "Transfer",
            "category": "A",
            "description": "B",
            "amount": 50,
        },
        {
            "centre_id": str(c1.id),
            "tx_type": "Expense",
            "category": "A",
            "description": "B",
            "payment_mode": "Crypto",
            "amount": 50,
        },
    ]:
        assert (
            await client.post("/api/v1/owner/finance/transactions", headers=h1, json=bad)
        ).status_code == 422

    assert (
        await client.post(
            "/api/v1/owner/finance/transactions",
            headers=h1,
            json={
                "centre_id": str(c2.id),
                "tx_type": "Expense",
                "category": "A",
                "description": "B",
                "amount": 50,
            },
        )
    ).status_code == 404

    # Negative daily closing: negative actual_closing -> 422
    assert (
        await client.post(
            "/api/v1/owner/finance/daily-closing",
            headers=h1,
            json={
                "centre_id": str(c1.id),
                "closing_date": date.today().isoformat(),
                "opening_balance": 0,
                "actual_closing": -1,
            },
        )
    ).status_code == 422

    # Cross-org delete -> 404; valid delete -> 204
    assert (
        await client.delete(f"/api/v1/owner/finance/transactions/{tx_id}", headers=h2)
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/owner/finance/transactions/{tx_id}", headers=h1)
    ).status_code == 204


# ============================================================================
# 7. INSURANCE (ENQUIRIES, ACTIVITIES, POLICIES)
# ============================================================================


@pytest.mark.asyncio
async def test_insurance_positive_and_negative_cases(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Insurance: Enquiries, activities, policies, validations (422), cross-org (404)."""
    owner, _, c1 = await _seed_org(db_session, phone="9830000013", insurance_enabled=True)
    owner2, _, c2 = await _seed_org(db_session, phone="9830000014")
    h1 = {"Authorization": f"Bearer {await _login_token(client, owner.phone, 'OwnerPass123!')}"}
    h2 = {"Authorization": f"Bearer {await _login_token(client, owner2.phone, 'OwnerPass123!')}"}

    # Negative enquiry payloads -> 422 / 404
    assert (
        await client.post(
            "/api/v1/owner/insurance/enquiries",
            headers=h1,
            json={
                "centre_id": str(c1.id),
                "customer_name": "",
                "customer_phone": "9876540013",
                "rc_number": "KL07AA1234",
            },
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/owner/insurance/enquiries",
            headers=h1,
            json={
                "centre_id": str(c2.id),
                "customer_name": "X",
                "customer_phone": "9876540013",
                "rc_number": "KL07AA1234",
            },
        )
    ).status_code == 404

    enq = await client.post(
        "/api/v1/owner/insurance/enquiries",
        headers=h1,
        json={
            "centre_id": str(c1.id),
            "customer_name": "Ajay",
            "customer_phone": "+919876540013",
            "rc_number": "KL07IN0013",
        },
    )
    assert enq.status_code == 201
    eid = enq.json()["data"]["id"]

    # Negative activity -> 422
    assert (
        await client.post(
            f"/api/v1/owner/insurance/enquiries/{eid}/activities",
            headers=h1,
            json={"kind": "sms", "message": "Hello"},
        )
    ).status_code == 422
    assert (
        await client.post(
            f"/api/v1/owner/insurance/enquiries/{eid}/activities",
            headers=h1,
            json={"kind": "call", "message": ""},
        )
    ).status_code == 422

    # Policy negative & positive
    assert (
        await client.post(
            "/api/v1/owner/insurance/policies",
            headers=h1,
            json={
                "centre_id": str(c1.id),
                "customer_name": "Ajay",
                "customer_phone": "+919876540013",
                "rc_number": "KL07IN0013",
                "insurer": "Bajaj",
                "premium_amount": -100,
                "expiry_date": date.today().isoformat(),
            },
        )
    ).status_code == 422

    pol = await client.post(
        "/api/v1/owner/insurance/policies",
        headers=h1,
        json={
            "centre_id": str(c1.id),
            "customer_name": "Ajay",
            "customer_phone": "+919876540013",
            "rc_number": "KL07IN0013",
            "insurer": "Bajaj Allianz",
            "policy_type": "Comprehensive",
            "premium_amount": 12000,
            "expiry_date": (date.today() + timedelta(days=365)).isoformat(),
        },
    )
    assert pol.status_code == 201
    pid = pol.json()["data"]["id"]

    # Cross-org policy update -> 404; invalid status -> 422
    assert (
        await client.patch(
            f"/api/v1/owner/insurance/policies/{pid}", headers=h2, json={"premium_amount": 1}
        )
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/owner/insurance/policies/{pid}", headers=h1, json={"status": "Deleted"}
        )
    ).status_code == 422

    # Empty OCR file -> 422
    assert (
        await client.post(
            "/api/v1/owner/insurance/policies/ocr",
            headers=h1,
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
    ).status_code in (400, 422)


# ============================================================================
# 8. SETTINGS, SUBSCRIPTION STATUS & PINCODE
# ============================================================================


@pytest.mark.asyncio
async def test_settings_subscription_and_pincode(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Settings: Subscription active/inactive, valid/invalid section key, pincode validation."""
    owner_no, _, _ = await _seed_org(db_session, phone="9830000015", with_subscription=False)
    h_no = {
        "Authorization": f"Bearer {await _login_token(client, owner_no.phone, 'OwnerPass123!')}"
    }
    st_no = await client.get("/api/v1/owner/subscription-status", headers=h_no)
    assert st_no.status_code == 200
    assert st_no.json()["data"]["has_active_subscription"] is False

    owner_yes, _, _ = await _seed_org(db_session, phone="9830000016", with_subscription=True)
    h_yes = {
        "Authorization": f"Bearer {await _login_token(client, owner_yes.phone, 'OwnerPass123!')}"
    }
    st_yes = await client.get("/api/v1/owner/subscription-status", headers=h_yes)
    assert st_yes.status_code == 200
    assert st_yes.json()["data"]["has_active_subscription"] is True

    assert (await client.get("/api/v1/owner/settings", headers=h_yes)).status_code == 200
    assert (
        await client.put(
            "/api/v1/owner/settings/service-rates",
            headers=h_yes,
            json={"data": {"two_wheeler_petrol": 80}},
        )
    ).status_code == 200
    assert (
        await client.put(
            "/api/v1/owner/settings/nonexistent_section",
            headers=h_yes,
            json={"data": {}},
        )
    ).status_code in (400, 404, 422)
    assert (await client.get("/api/v1/owner/pincode/123", headers=h_yes)).status_code in (400, 422)
