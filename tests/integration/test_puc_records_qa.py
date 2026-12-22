"""QA test suite for PUC Records (list, search, filter, pagination, delete, security)."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.superadmin.models import Centre, Organisation
from app.modules.users.models import User


async def _login_token(client: AsyncClient, phone: str, password: str) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"phone": phone, "password": password},
    )
    assert resp.status_code == 200
    return resp.json()["data"]["tokens"]["access_token"]


async def _seed_org_with_two_centres(
    db_session: AsyncSession,
    *,
    phone: str,
) -> tuple[User, Organisation, Centre, Centre]:
    owner = User(
        name="Records QA Owner",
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
        name="Records QA Org",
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
        name="Centre Alpha",
        district="Idukki",
        address="Road 1",
        phone="9800000101",
        status="Active",
        puc_records_count=0,
    )
    c2 = Centre(
        organisation_id=org.id,
        code=f"CTR-{uuid.uuid4().hex[:6].upper()}",
        name="Centre Beta",
        district="Ernakulam",
        address="Road 2",
        phone="9800000102",
        status="Active",
        puc_records_count=0,
    )
    db_session.add_all([c1, c2])
    await db_session.commit()
    return owner, org, c1, c2


async def _create_record(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    centre_id: uuid.UUID,
    name: str,
    phone: str,
    rc: str,
    status: str = "Passed",
    cert: str | None = None,
) -> dict:
    resp = await client.post(
        "/api/v1/owner/puc-records",
        headers=headers,
        json={
            "customer_name": name,
            "customer_phone": phone,
            "rc_number": rc,
            "centre_id": str(centre_id),
            "status": status,
            "certificate_number": cert,
            "test_fee": 150,
        },
    )
    assert resp.status_code == 201
    return resp.json()["data"]


@pytest.mark.asyncio
async def test_tc_rec_001_and_002_pagination_structure(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-REC-001/002: Paginated list returns exact slices, totals, and total_pages."""
    owner, _, c1, _ = await _seed_org_with_two_centres(db_session, phone="9820000001")
    token = await _login_token(client, owner.phone, "OwnerPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    for i in range(5):
        await _create_record(
            client,
            headers,
            centre_id=c1.id,
            name=f"Customer {i}",
            phone=f"+91987650100{i}",
            rc=f"KL07PG000{i}",
        )

    p1 = await client.get("/api/v1/owner/puc-records?page=1&page_size=2", headers=headers)
    assert p1.status_code == 200
    d1 = p1.json()["data"]
    assert d1["total"] == 5
    assert d1["page"] == 1
    assert d1["page_size"] == 2
    assert d1["total_pages"] == 3
    assert len(d1["items"]) == 2

    p3 = await client.get("/api/v1/owner/puc-records?page=3&page_size=2", headers=headers)
    assert p3.status_code == 200
    assert len(p3.json()["data"]["items"]) == 1


@pytest.mark.asyncio
async def test_tc_rec_003_search_by_rc_name_phone_cert(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-REC-003: Search matches RC, customer name, phone, and certificate number."""
    owner, _, c1, _ = await _seed_org_with_two_centres(db_session, phone="9820000002")
    token = await _login_token(client, owner.phone, "OwnerPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    await _create_record(
        client,
        headers,
        centre_id=c1.id,
        name="Suresh Babu",
        phone="+919876599901",
        rc="KL38XY7777",
        cert="CERT-SRCH-99",
    )
    await _create_record(
        client,
        headers,
        centre_id=c1.id,
        name="Other Person",
        phone="+919876599902",
        rc="KL01AA1111",
        cert="CERT-OTHER-01",
    )

    for query in ["kl38xy", "suresh", "9876599901", "SRCH-99"]:
        resp = await client.get(f"/api/v1/owner/puc-records?search={query}", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["data"]["total"] == 1, f"Search failed for query={query}"


@pytest.mark.asyncio
async def test_tc_rec_004_to_007_centre_status_date_and_combined_filters(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-REC-004..007: Filter by centre_id, status, date_range, and combined filters."""
    owner, _, c1, c2 = await _seed_org_with_two_centres(db_session, phone="9820000003")
    token = await _login_token(client, owner.phone, "OwnerPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    await _create_record(
        client,
        headers,
        centre_id=c1.id,
        name="C1 Pass",
        phone="+919876502001",
        rc="KL07C10001",
        status="Passed",
    )
    await _create_record(
        client,
        headers,
        centre_id=c1.id,
        name="C1 Fail",
        phone="+919876502002",
        rc="KL07C10002",
        status="Failed",
    )
    await _create_record(
        client,
        headers,
        centre_id=c2.id,
        name="C2 Pass",
        phone="+919876502003",
        rc="KL07C20003",
        status="Passed",
    )

    # Centre filter
    by_c2 = await client.get(f"/api/v1/owner/puc-records?centre_id={c2.id}", headers=headers)
    assert by_c2.status_code == 200
    assert by_c2.json()["data"]["total"] == 1

    # Status filter
    by_fail = await client.get("/api/v1/owner/puc-records?status=Failed", headers=headers)
    assert by_fail.status_code == 200
    assert by_fail.json()["data"]["total"] == 1

    # Date range filter
    by_today = await client.get("/api/v1/owner/puc-records?date_range=today", headers=headers)
    assert by_today.status_code == 200
    assert by_today.json()["data"]["total"] == 3

    # Combined filter
    combined = await client.get(
        f"/api/v1/owner/puc-records?centre_id={c1.id}&status=Passed&search=KL07C10001",
        headers=headers,
    )
    assert combined.status_code == 200
    assert combined.json()["data"]["total"] == 1

    # Non-owned centre filter returns 404
    bad_centre = await client.get(
        f"/api/v1/owner/puc-records?centre_id={uuid.uuid4()}", headers=headers
    )
    assert bad_centre.status_code == 404


@pytest.mark.asyncio
async def test_tc_rec_008_and_009_delete_and_cross_org_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """TC-REC-008/009: Delete decrements count, removes record, and blocks cross-org deletion."""
    owner1, _, c1, _ = await _seed_org_with_two_centres(db_session, phone="9820000004")
    owner2, _, _, _ = await _seed_org_with_two_centres(db_session, phone="9820000005")
    t1 = await _login_token(client, owner1.phone, "OwnerPass123!")
    t2 = await _login_token(client, owner2.phone, "OwnerPass123!")
    h1 = {"Authorization": f"Bearer {t1}"}
    h2 = {"Authorization": f"Bearer {t2}"}

    rec = await _create_record(
        client,
        h1,
        centre_id=c1.id,
        name="Delete Target",
        phone="+919876503001",
        rc="KL07DL0001",
    )
    rec_id = rec["id"]

    # Org 2 cannot delete Org 1's record
    cross_del = await client.delete(f"/api/v1/owner/puc-records/{rec_id}", headers=h2)
    assert cross_del.status_code == 404

    # Org 1 deletes its own record
    ok_del = await client.delete(f"/api/v1/owner/puc-records/{rec_id}", headers=h1)
    assert ok_del.status_code == 204

    await db_session.refresh(c1)
    assert c1.puc_records_count == 0

    # Deleting again returns 404
    again = await client.delete(f"/api/v1/owner/puc-records/{rec_id}", headers=h1)
    assert again.status_code == 404


@pytest.mark.asyncio
async def test_tc_rec_010_and_011_validation_and_auth_guards(
    client: AsyncClient,
    db_session: AsyncSession,
    standard_user: User,
) -> None:
    """TC-REC-010/011: Invalid query params -> 422; unauth -> 401; no-org -> 403."""
    assert (await client.get("/api/v1/owner/puc-records")).status_code == 401
    assert (await client.delete(f"/api/v1/owner/puc-records/{uuid.uuid4()}")).status_code == 401

    std_tok = await _login_token(client, standard_user.phone, "UserPass123!")
    assert (
        await client.get(
            "/api/v1/owner/puc-records",
            headers={"Authorization": f"Bearer {std_tok}"},
        )
    ).status_code == 403

    owner, _, _, _ = await _seed_org_with_two_centres(db_session, phone="9820000006")
    tok = await _login_token(client, owner.phone, "OwnerPass123!")
    headers = {"Authorization": f"Bearer {tok}"}

    assert (
        await client.get("/api/v1/owner/puc-records?page=0", headers=headers)
    ).status_code == 422
    assert (
        await client.get("/api/v1/owner/puc-records?page_size=200", headers=headers)
    ).status_code == 422
    assert (
        await client.delete("/api/v1/owner/puc-records/not-a-uuid", headers=headers)
    ).status_code == 422
