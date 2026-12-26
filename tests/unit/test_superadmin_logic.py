"""Unit tests for SuperAdminService email, trial sync, and per-centre billing logic."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.modules.superadmin.schemas import (
    OrganisationUpdateRequest,
    SubscriptionCreateRequest,
)
from app.modules.superadmin.service import SuperAdminService


def _make_service() -> SuperAdminService:
    session = MagicMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    svc = SuperAdminService(session)
    svc.repo = MagicMock()
    svc.user_repo = MagicMock()
    return svc


def test_map_org_summary_includes_owner_email_and_purchased_centres() -> None:
    svc = _make_service()
    now = datetime.now(UTC)
    plan = SimpleNamespace(
        id=uuid.uuid4(),
        name="Per Centre Pro",
        pricing_model="Per-Centre",
        monthly_price=Decimal("100.00"),
        yearly_price=Decimal("1000.00"),
        max_centres=10,
        max_staff=3,
    )
    sub = SimpleNamespace(
        id=uuid.uuid4(),
        code="SUB-1001",
        plan=plan,
        billing_cycle="Monthly",
        status="Active",
        expires_at=now + timedelta(days=20),
        created_at=now,
        purchased_centres=4,
    )
    org = SimpleNamespace(
        id=uuid.uuid4(),
        code="ORG-1001",
        name="Green PUC",
        owner_name="Ajay",
        owner_phone="9876543210",
        owner_user_id=uuid.uuid4(),
        owner_user=SimpleNamespace(email="ajay@example.com"),
        subscriptions=[sub],
        centres=[SimpleNamespace(id=uuid.uuid4())],
        status="Active",
        created_at=now,
    )

    summary = svc._map_org_summary(org)  # type: ignore[arg-type]
    assert summary.owner_email == "ajay@example.com"
    assert summary.purchased_centres == 4
    assert summary.centres_limit == 4


@pytest.mark.asyncio
async def test_create_trial_subscription_updates_org_status_and_renew_activates() -> None:
    svc = _make_service()
    org_id = uuid.uuid4()
    plan_id = uuid.uuid4()
    org = SimpleNamespace(id=org_id, name="Test Org", status="Active", centres=[])
    plan = SimpleNamespace(
        id=plan_id,
        name="Starter",
        pricing_model="Flat",
        max_centres=2,
        max_staff=5,
        ocr_scans_per_month=500,
        document_storage_gb=2,
    )
    svc.repo.get_organisation = AsyncMock(return_value=org)
    svc.repo.get_plan = AsyncMock(return_value=plan)
    svc.get_subscription = AsyncMock(return_value=SimpleNamespace(id=uuid.uuid4(), status="Trial"))

    await svc.create_subscription(
        SubscriptionCreateRequest(
            organisation_id=org_id,
            plan_id=plan_id,
            billing_cycle="Monthly",
            duration_days=14,
            is_trial=True,
        )
    )
    assert org.status == "Trial"

    sub = SimpleNamespace(
        id=uuid.uuid4(),
        code="SUB-2002",
        billing_cycle="Monthly",
        expires_at=datetime.now(UTC) + timedelta(days=5),
        status="Trial",
        organisation=org,
    )
    svc.repo.get_subscription = AsyncMock(return_value=sub)
    svc.get_subscription = AsyncMock(return_value=SimpleNamespace(id=sub.id, status="Active"))

    await svc.renew_subscription(str(sub.id))
    assert sub.status == "Active"
    assert org.status == "Active"


@pytest.mark.asyncio
async def test_update_organisation_updates_owner_email() -> None:
    svc = _make_service()
    owner_user = SimpleNamespace(
        id=uuid.uuid4(),
        name="Old Name",
        phone="9876543210",
        email="old@example.com",
    )
    org = SimpleNamespace(
        id=uuid.uuid4(),
        code="ORG-3003",
        name="Org",
        owner_name="Old Name",
        owner_phone="9876543210",
        owner_user_id=owner_user.id,
        owner_user=owner_user,
        subscriptions=[],
        centres=[],
        status="Active",
        created_at=datetime.now(UTC),
    )
    svc.repo.get_organisation = AsyncMock(return_value=org)
    svc.user_repo.get_by_id = AsyncMock(return_value=owner_user)
    svc.user_repo.get_by_email = AsyncMock(return_value=None)

    res = await svc.update_organisation(
        str(org.id),
        OrganisationUpdateRequest(owner_email="New@Example.com"),
    )
    assert owner_user.email == "new@example.com"
    assert res.owner_email == "new@example.com"
