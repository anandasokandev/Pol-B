"""QA test suite for New PUC Entry (API, validation, customer upsert, lookup, OCR, security)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.owner.models import CustomerProfile
from app.modules.superadmin.models import Centre, Organisation
from app.modules.users.models import User


async def _login_token(client: AsyncClient, phone: str, password: str) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": password},
    )
    assert resp.status_code == 200
    return resp.json()["data"]["tokens"]["access_token"]


async def _seed_owner_with_centre(
    db_session: AsyncSession,
    *,
    phone: str = "9800000001",
    org_name: str = "QA Motors Org",
    centre_name: str = "Thodupuzha Centre",
    centre_status: str = "Active",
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
        name=org_name,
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
        name=centre_name,
        district="Idukki",
        address="Main Road, Thodupuzha",
        phone="9800000099",
        status=centre_status,
        puc_records_count=0,
    )
    db_session.add(centre)
    await db_session.commit()
    return owner, org, centre


@pytest.mark.asyncio
async def test_tc_puc_001_create_full_valid_entry(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-PUC-001: Create PUC entry with all fields, trim whitespace, and increment count."""
    owner, _, centre = await _seed_owner_with_centre(db_session)
    token = await _login_token(client, owner.phone, "OwnerPass123!")
    valid_until = (datetime.now(UTC) + timedelta(days=365)).isoformat()

    resp = await client.post(
        "/api/v1/owner/puc-records",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "customer_name": "  Ajay Menon  ",
            "customer_phone": "+919876543210",
            "rc_number": " kl 07 ab 1234 ",
            "bs_norm": "BS VI",
            "vehicle_type": "Car / LMV",
            "centre_id": str(centre.id),
            "fuel_type": "Petrol",
            "certificate_number": "KL07-2026-0001",
            "test_fee": 150,
            "status": "Passed",
            "valid_until": valid_until,
            "notes": "Smooth test",
        },
    )
    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["customer_name"] == "Ajay Menon"
    assert data["rc_number"] == "KL 07 AB 1234"
    assert data["certificate_number"] == "KL07-2026-0001"
    assert data["test_fee"] == 150.0
    assert data["status"] == "Passed"

    await db_session.refresh(centre)
    assert centre.puc_records_count == 1
    assert centre.last_active_at is not None


@pytest.mark.asyncio
async def test_tc_puc_002_create_minimal_defaults(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-PUC-002: Minimal payload applies defaults (BS VI, Car / LMV, Passed, +180d)."""
    owner, _, centre = await _seed_owner_with_centre(db_session, phone="9800000002")
    token = await _login_token(client, owner.phone, "OwnerPass123!")

    resp = await client.post(
        "/api/v1/owner/puc-records",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "customer_name": "Meera Nair",
            "customer_phone": "+919876543211",
            "rc_number": "KL17CD6789",
            "centre_id": str(centre.id),
        },
    )
    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["bs_norm"] == "BS VI"
    assert data["vehicle_type"] == "Car / LMV"
    assert data["status"] == "Passed"
    assert data["test_fee"] == 0.0
    assert data["valid_until"] is not None


@pytest.mark.asyncio
async def test_tc_puc_003_create_failed_test_status(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-PUC-003: PUC entry with Failed status is recorded properly."""
    owner, _, centre = await _seed_owner_with_centre(db_session, phone="9800000003")
    token = await _login_token(client, owner.phone, "OwnerPass123!")

    resp = await client.post(
        "/api/v1/owner/puc-records",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "customer_name": "Sajan Thomas",
            "customer_phone": "+919876543212",
            "rc_number": "KL05EF9012",
            "centre_id": str(centre.id),
            "fuel_type": "Diesel",
            "test_fee": 200,
            "status": "Failed",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["data"]["status"] == "Failed"


@pytest.mark.asyncio
async def test_tc_puc_004_customer_auto_upsert_and_no_duplicate_rc(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-PUC-004 & 005: Auto-creates customer profile and appends new RCs without duplicates."""
    owner, org, centre = await _seed_owner_with_centre(db_session, phone="9800000004")
    token = await _login_token(client, owner.phone, "OwnerPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    # First vehicle
    r1 = await client.post(
        "/api/v1/owner/puc-records",
        headers=headers,
        json={
            "customer_name": "Ramesh Kumar",
            "customer_phone": "+919876500001",
            "rc_number": "KL07AA1111",
            "centre_id": str(centre.id),
        },
    )
    assert r1.status_code == 201

    # Second vehicle for same phone
    r2 = await client.post(
        "/api/v1/owner/puc-records",
        headers=headers,
        json={
            "customer_name": "Ramesh Kumar",
            "customer_phone": "+919876500001",
            "rc_number": "KL07BB2222",
            "centre_id": str(centre.id),
        },
    )
    assert r2.status_code == 201

    # Repeat first vehicle (should not duplicate RC)
    r3 = await client.post(
        "/api/v1/owner/puc-records",
        headers=headers,
        json={
            "customer_name": "Ramesh Kumar",
            "customer_phone": "+919876500001",
            "rc_number": "kl07aa1111",
            "centre_id": str(centre.id),
        },
    )
    assert r3.status_code == 201

    cust_rows = (
        (
            await db_session.execute(
                select(CustomerProfile).where(CustomerProfile.organisation_id == org.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(cust_rows) == 1
    assert cust_rows[0].linked_rc_numbers == "KL07AA1111, KL07BB2222"


@pytest.mark.asyncio
async def test_tc_puc_006_phone_format_normalization_on_customer_upsert(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-PUC-006: Phone +91XXXXXXXXXX vs XXXXXXXXXX should not create duplicate CustomerProfile."""
    owner, org, centre = await _seed_owner_with_centre(db_session, phone="9800000005")
    token = await _login_token(client, owner.phone, "OwnerPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    await client.post(
        "/api/v1/owner/puc-records",
        headers=headers,
        json={
            "customer_name": "Anil Varghese",
            "customer_phone": "+919876511111",
            "rc_number": "KL07CC3333",
            "centre_id": str(centre.id),
        },
    )
    await client.post(
        "/api/v1/owner/puc-records",
        headers=headers,
        json={
            "customer_name": "Anil Varghese",
            "customer_phone": "9876511111",
            "rc_number": "KL07DD4444",
            "centre_id": str(centre.id),
        },
    )

    cust_rows = (
        (
            await db_session.execute(
                select(CustomerProfile).where(CustomerProfile.organisation_id == org.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(cust_rows) == 1, f"Expected 1 customer, found {len(cust_rows)}"


@pytest.mark.asyncio
async def test_tc_puc_007_phone_lookup_endpoint(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-PUC-007: Phone lookup returns linked vehicles for 10+ digits and found=False for short."""
    owner, _, centre = await _seed_owner_with_centre(db_session, phone="9800000006")
    token = await _login_token(client, owner.phone, "OwnerPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    await client.post(
        "/api/v1/owner/puc-records",
        headers=headers,
        json={
            "customer_name": "Vishnu K",
            "customer_phone": "+919876522222",
            "rc_number": "KL38GH4567",
            "vehicle_type": "Two Wheeler",
            "bs_norm": "BS IV",
            "fuel_type": "Petrol",
            "test_fee": 100,
            "centre_id": str(centre.id),
        },
    )

    short_resp = await client.get(
        "/api/v1/owner/puc-records/lookup-by-phone?phone=98765",
        headers=headers,
    )
    assert short_resp.status_code == 422

    unknown_resp = await client.get(
        "/api/v1/owner/puc-records/lookup-by-phone?phone=9999911111",
        headers=headers,
    )
    assert unknown_resp.status_code == 200
    assert unknown_resp.json()["data"]["found"] is False

    ok_resp = await client.get(
        "/api/v1/owner/puc-records/lookup-by-phone?phone=9876522222",
        headers=headers,
    )
    assert ok_resp.status_code == 200
    payload = ok_resp.json()["data"]
    assert payload["found"] is True
    assert payload["customer_name"] == "Vishnu K"
    assert len(payload["vehicles"]) == 1
    assert payload["vehicles"][0]["rc_number"] == "KL38GH4567"
    assert payload["vehicles"][0]["test_fee"] == 100.0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("idx", "bad_fields"),
    [
        (0, {"customer_name": ""}),
        (1, {"customer_name": "   "}),
        (2, {"customer_phone": "12345"}),
        (3, {"rc_number": "KL"}),
        (4, {"test_fee": -50}),
        (5, {"status": "InvalidStatus"}),
    ],
)
async def test_tc_puc_008_validation_rejects_invalid_inputs(
    client: AsyncClient,
    db_session: AsyncSession,
    idx: int,
    bad_fields: dict,
) -> None:
    """TC-PUC-008: Invalid/blank name, short phone/RC, negative fee, or bad status -> 422."""
    owner, _, centre = await _seed_owner_with_centre(db_session, phone=f"98000100{idx:02d}")
    token = await _login_token(client, owner.phone, "OwnerPass123!")

    payload = {
        "customer_name": "Valid Name",
        "customer_phone": "+919876543210",
        "rc_number": "KL07AB1234",
        "centre_id": str(centre.id),
        "test_fee": 150,
        "status": "Passed",
        **bad_fields,
    }
    resp = await client.post(
        "/api/v1/owner/puc-records",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert resp.status_code == 422, f"Expected 422 for {bad_fields}, got {resp.status_code}"


@pytest.mark.asyncio
async def test_tc_puc_009_auth_and_cross_org_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
    standard_user: User,
) -> None:
    """TC-PUC-009: Unauthenticated=401, no-org=403, other-org centre=404."""
    # Unauthenticated
    unauth = await client.post("/api/v1/owner/puc-records", json={})
    assert unauth.status_code == 401

    # Standard user with no organisation
    std_token = await _login_token(client, standard_user.phone, "UserPass123!")
    no_org = await client.post(
        "/api/v1/owner/puc-records",
        headers={"Authorization": f"Bearer {std_token}"},
        json={
            "customer_name": "Test",
            "customer_phone": "+919876543210",
            "rc_number": "KL07AB1234",
            "centre_id": str(uuid.uuid4()),
        },
    )
    assert no_org.status_code == 403

    # Cross-org centre access
    owner1, _, _ = await _seed_owner_with_centre(db_session, phone="9800000011", org_name="Org 1")
    _, _, centre2 = await _seed_owner_with_centre(db_session, phone="9800000012", org_name="Org 2")
    owner1_token = await _login_token(client, owner1.phone, "OwnerPass123!")
    cross = await client.post(
        "/api/v1/owner/puc-records",
        headers={"Authorization": f"Bearer {owner1_token}"},
        json={
            "customer_name": "Cross Org",
            "customer_phone": "+919876543210",
            "rc_number": "KL07AB1234",
            "centre_id": str(centre2.id),
        },
    )
    assert cross.status_code == 404


@pytest.mark.asyncio
async def test_tc_puc_010_inactive_centre_rejected(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-PUC-010: Creating a PUC entry on a Suspended/Inactive centre should be rejected."""
    owner, _, centre = await _seed_owner_with_centre(
        db_session, phone="9800000013", centre_status="Suspended"
    )
    token = await _login_token(client, owner.phone, "OwnerPass123!")

    resp = await client.post(
        "/api/v1/owner/puc-records",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "customer_name": "Suspended Test",
            "customer_phone": "+919876543210",
            "rc_number": "KL07AB1234",
            "centre_id": str(centre.id),
        },
    )
    assert resp.status_code in (400, 403, 422), (
        f"Inactive/Suspended centre accepted PUC entry with status {resp.status_code}"
    )


@pytest.mark.asyncio
async def test_tc_puc_011_ocr_empty_file_rejected(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-PUC-011: Empty OCR upload is rejected with 400/422."""
    owner, _, _ = await _seed_owner_with_centre(db_session, phone="9800000014")
    token = await _login_token(client, owner.phone, "OwnerPass123!")

    resp = await client.post(
        "/api/v1/owner/puc-records/ocr",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("empty.jpg", b"", "image/jpeg")},
    )
    assert resp.status_code in (400, 422)


@pytest.mark.asyncio
async def test_tc_puc_012_duplicate_certificate_number_rejected(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-PUC-012: Duplicate certificate_number in the same organisation should be rejected."""
    owner, _, centre = await _seed_owner_with_centre(db_session, phone="9800000015")
    token = await _login_token(client, owner.phone, "OwnerPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    r1 = await client.post(
        "/api/v1/owner/puc-records",
        headers=headers,
        json={
            "customer_name": "First Customer",
            "customer_phone": "+919876533331",
            "rc_number": "KL07EE1111",
            "certificate_number": "DUP-CERT-001",
            "centre_id": str(centre.id),
        },
    )
    assert r1.status_code == 201

    r2 = await client.post(
        "/api/v1/owner/puc-records",
        headers=headers,
        json={
            "customer_name": "Second Customer",
            "customer_phone": "+919876533332",
            "rc_number": "KL07FF2222",
            "certificate_number": "DUP-CERT-001",
            "centre_id": str(centre.id),
        },
    )
    assert r2.status_code in (400, 409, 422), (
        f"Duplicate certificate_number was accepted with status {r2.status_code}"
    )
