"""Super Admin API router (protected by require_superadmin)."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_superadmin
from app.common.constants import DEFAULT_PAGE, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.common.pagination import PaginationParams
from app.common.responses import SuccessResponse
from app.db.session import get_db_session
from app.modules.superadmin.schemas import (
    CentreCreateRequest,
    CentreDetailResponse,
    CentreListResponse,
    CentreOnboardingLinkRequest,
    CentreOnboardingLinkResponse,
    CentreSummaryResponse,
    CentreUpdateRequest,
    ChangePlanRequest,
    ExtendSubscriptionRequest,
    OrganisationCreateRequest,
    OrganisationListResponse,
    OrganisationOwnerCreateRequest,
    OrganisationOwnerResponse,
    OrganisationOwnerUpdateRequest,
    OrganisationSummaryResponse,
    OrganisationUpdateRequest,
    OverviewResponse,
    PlanCreateRequest,
    PlanListResponse,
    PlanResponse,
    PlanUpdateRequest,
    PlatformSettingSectionResponse,
    PlatformSettingUpdateRequest,
    PublicCentreOnboardingCreateRequest,
    PublicCentreOnboardingCreateResponse,
    PublicCentreOnboardingInfoResponse,
    RecordPaymentRequest,
    ReportsResponse,
    SetOrganisationPasswordRequest,
    SubscriptionCreateRequest,
    SubscriptionDetailResponse,
    SubscriptionListResponse,
)
from app.modules.superadmin.service import SuperAdminService
from app.modules.users.models import User

router = APIRouter(
    prefix="/superadmin",
    tags=["Super Admin"],
    dependencies=[Depends(require_superadmin)],
)


# --- Overview & Reports ---
@router.get("/overview", response_model=SuccessResponse[OverviewResponse])
async def get_overview(
    session: AsyncSession = Depends(get_db_session),
    _admin: User = Depends(require_superadmin),
) -> SuccessResponse[OverviewResponse]:
    """Return live platform overview KPIs, breakdown, and recent organisations."""
    data = await SuperAdminService(session).get_overview()
    return SuccessResponse(message="Overview retrieved.", data=data)


@router.get("/reports", response_model=SuccessResponse[ReportsResponse])
async def get_reports(
    plan: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
    _admin: User = Depends(require_superadmin),
) -> SuccessResponse[ReportsResponse]:
    """Return live platform financial and plan performance reports."""
    data = await SuperAdminService(session).get_reports(plan_filter=plan)
    return SuccessResponse(message="Reports retrieved.", data=data)


# --- Plans ---
@router.get("/plans", response_model=PlanListResponse)
async def list_plans(
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    billing_cycle: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> PlanListResponse:
    """List subscription plans with subscriber and status counts."""
    return await SuperAdminService(session).list_plans(
        search=search,
        status=status_filter,
        billing_cycle=billing_cycle,
    )


@router.post(
    "/plans", response_model=SuccessResponse[PlanResponse], status_code=status.HTTP_201_CREATED
)
async def create_plan(
    payload: PlanCreateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PlanResponse]:
    """Create a new subscription plan."""
    plan = await SuperAdminService(session).create_plan(payload)
    return SuccessResponse(message="Plan created successfully.", data=plan)


@router.get("/plans/{identifier}", response_model=SuccessResponse[PlanResponse])
async def get_plan(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PlanResponse]:
    """Get plan details by UUID or slug."""
    plan = await SuperAdminService(session).get_plan(identifier)
    return SuccessResponse(message="Plan retrieved.", data=plan)


@router.patch("/plans/{identifier}", response_model=SuccessResponse[PlanResponse])
async def update_plan(
    identifier: str,
    payload: PlanUpdateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PlanResponse]:
    """Update a subscription plan."""
    plan = await SuperAdminService(session).update_plan(identifier, payload)
    return SuccessResponse(message="Plan updated successfully.", data=plan)


@router.post("/plans/{identifier}/archive", response_model=SuccessResponse[PlanResponse])
async def archive_plan(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PlanResponse]:
    """Archive a subscription plan."""
    plan = await SuperAdminService(session).archive_plan(identifier)
    return SuccessResponse(message="Plan archived.", data=plan)


@router.post("/plans/{identifier}/restore", response_model=SuccessResponse[PlanResponse])
async def restore_plan(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PlanResponse]:
    """Restore an archived subscription plan."""
    plan = await SuperAdminService(session).restore_plan(identifier)
    return SuccessResponse(message="Plan restored.", data=plan)


# --- Organisations ---
@router.get("/organisations", response_model=OrganisationListResponse)
async def list_organisations(
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    plan: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> OrganisationListResponse:
    """List registered organisations with pagination and filters."""
    return await SuperAdminService(session).list_organisations(
        PaginationParams(page=page, page_size=page_size),
        search=search,
        status=status_filter,
        plan_name=plan,
    )


@router.post(
    "/organisations",
    response_model=SuccessResponse[OrganisationSummaryResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_organisation(
    payload: OrganisationCreateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OrganisationSummaryResponse]:
    """Create a new organisation."""
    org = await SuperAdminService(session).create_organisation(payload)
    return SuccessResponse(message="Organisation created successfully.", data=org)


@router.patch(
    "/organisations/{identifier}", response_model=SuccessResponse[OrganisationSummaryResponse]
)
async def update_organisation(
    identifier: str,
    payload: OrganisationUpdateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OrganisationSummaryResponse]:
    """Update an organisation."""
    org = await SuperAdminService(session).update_organisation(identifier, payload)
    return SuccessResponse(message="Organisation updated.", data=org)


@router.post(
    "/organisations/{identifier}/suspend",
    response_model=SuccessResponse[OrganisationSummaryResponse],
)
async def suspend_organisation(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OrganisationSummaryResponse]:
    """Suspend an organisation."""
    org = await SuperAdminService(session).set_organisation_status(identifier, "Suspended")
    return SuccessResponse(message="Organisation suspended.", data=org)


@router.post(
    "/organisations/{identifier}/reactivate",
    response_model=SuccessResponse[OrganisationSummaryResponse],
)
async def reactivate_organisation(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OrganisationSummaryResponse]:
    """Reactivate a suspended organisation."""
    org = await SuperAdminService(session).set_organisation_status(identifier, "Active")
    return SuccessResponse(message="Organisation reactivated.", data=org)


@router.post(
    "/organisations/{identifier}/set-password",
    response_model=SuccessResponse[OrganisationSummaryResponse],
)
async def set_organisation_password(
    identifier: str,
    payload: SetOrganisationPasswordRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OrganisationSummaryResponse]:
    """Create or reset login credentials for an organisation owner."""
    org = await SuperAdminService(session).set_organisation_password(identifier, payload)
    return SuccessResponse(message="Owner password saved successfully.", data=org)


@router.get(
    "/organisations/{identifier}/owners",
    response_model=SuccessResponse[list[OrganisationOwnerResponse]],
)
async def list_organisation_owners(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[list[OrganisationOwnerResponse]]:
    """List all owners / partners for an organisation."""
    owners = await SuperAdminService(session).list_organisation_owners(identifier)
    return SuccessResponse(message="Organisation owners retrieved.", data=owners)


@router.post(
    "/organisations/{identifier}/owners",
    response_model=SuccessResponse[OrganisationOwnerResponse],
    status_code=status.HTTP_201_CREATED,
)
async def add_organisation_owner(
    identifier: str,
    payload: OrganisationOwnerCreateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OrganisationOwnerResponse]:
    """Add a new co-owner / partner to an organisation."""
    owner = await SuperAdminService(session).add_organisation_owner(identifier, payload)
    return SuccessResponse(message="Co-owner added successfully.", data=owner)


@router.patch(
    "/organisations/{identifier}/owners/{user_id}",
    response_model=SuccessResponse[OrganisationOwnerResponse],
)
async def update_organisation_owner(
    identifier: str,
    user_id: str,
    payload: OrganisationOwnerUpdateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OrganisationOwnerResponse]:
    """Update active status or primary ownership for an organisation owner."""
    import uuid as _uuid

    owner = await SuperAdminService(session).update_organisation_owner(
        identifier, _uuid.UUID(user_id), payload
    )
    return SuccessResponse(message="Organisation owner updated.", data=owner)


@router.post(
    "/organisations/{identifier}/onboarding-link",
    response_model=SuccessResponse[CentreOnboardingLinkResponse],
)
async def manage_organisation_onboarding_link(
    identifier: str,
    payload: CentreOnboardingLinkRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[CentreOnboardingLinkResponse]:
    """Generate, regenerate, or toggle the shareable centre onboarding link."""
    data = await SuperAdminService(session).manage_centre_onboarding_link(identifier, payload)
    return SuccessResponse(message="Centre onboarding link ready.", data=data)


public_onboarding_router = APIRouter(
    prefix="/public/centre-onboarding",
    tags=["Public Centre Onboarding"],
)


@public_onboarding_router.get(
    "/{token}",
    response_model=SuccessResponse[PublicCentreOnboardingInfoResponse],
)
async def get_public_centre_onboarding_info(
    token: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PublicCentreOnboardingInfoResponse]:
    """Retrieve organisation and centre-limit status for a shareable onboarding link."""
    data = await SuperAdminService(session).get_public_onboarding_info(token)
    return SuccessResponse(message="Onboarding link details retrieved.", data=data)


@public_onboarding_router.get("/{token}/pincode/{pincode}")
async def lookup_public_onboarding_pincode(
    token: str,
    pincode: str,
    session: AsyncSession = Depends(get_db_session),
):
    """Lookup India Post details for a PIN code using an active onboarding link."""
    from app.modules.owner.service import OwnerService

    await SuperAdminService(session).ensure_public_onboarding_token_valid(token)
    data = await OwnerService(session).lookup_pincode(pincode)
    return SuccessResponse(message="PIN code details retrieved.", data=data)


@public_onboarding_router.post(
    "/{token}/centres",
    response_model=SuccessResponse[PublicCentreOnboardingCreateResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_public_onboarding_centre(
    token: str,
    payload: PublicCentreOnboardingCreateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PublicCentreOnboardingCreateResponse]:
    """Create a centre for an organisation via its shareable onboarding link."""
    data = await SuperAdminService(session).create_public_onboarding_centre(token, payload)
    return SuccessResponse(message="Centre created successfully.", data=data)


# --- Centres ---
@router.get("/centres", response_model=CentreListResponse)
async def list_centres(
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    organisation: str | None = Query(default=None),
    district: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> CentreListResponse:
    """List testing centres with pagination and filters."""
    return await SuperAdminService(session).list_centres(
        PaginationParams(page=page, page_size=page_size),
        search=search,
        status=status_filter,
        organisation_name=organisation,
        district=district,
    )


@router.post(
    "/centres",
    response_model=SuccessResponse[CentreSummaryResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_centre(
    payload: CentreCreateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[CentreSummaryResponse]:
    """Create a new testing centre."""
    centre = await SuperAdminService(session).create_centre(payload)
    return SuccessResponse(message="Centre created successfully.", data=centre)


@router.get("/centres/{identifier}", response_model=SuccessResponse[CentreDetailResponse])
async def get_centre(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[CentreDetailResponse]:
    """Get centre details by UUID or code."""
    centre = await SuperAdminService(session).get_centre(identifier)
    return SuccessResponse(message="Centre retrieved.", data=centre)


@router.patch("/centres/{identifier}", response_model=SuccessResponse[CentreSummaryResponse])
async def update_centre(
    identifier: str,
    payload: CentreUpdateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[CentreSummaryResponse]:
    """Update centre details."""
    centre = await SuperAdminService(session).update_centre(identifier, payload)
    return SuccessResponse(message="Centre updated.", data=centre)


@router.post(
    "/centres/{identifier}/restrict", response_model=SuccessResponse[CentreSummaryResponse]
)
async def restrict_centre(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[CentreSummaryResponse]:
    """Restrict access for a centre."""
    centre = await SuperAdminService(session).set_centre_status(identifier, "Restricted")
    return SuccessResponse(message="Centre access restricted.", data=centre)


@router.post("/centres/{identifier}/restore", response_model=SuccessResponse[CentreSummaryResponse])
async def restore_centre(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[CentreSummaryResponse]:
    """Restore access for a restricted centre."""
    centre = await SuperAdminService(session).set_centre_status(identifier, "Active")
    return SuccessResponse(message="Centre access restored.", data=centre)


# --- Subscriptions ---
@router.get("/subscriptions", response_model=SubscriptionListResponse)
async def list_subscriptions(
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    plan: str | None = Query(default=None),
    billing_cycle: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> SubscriptionListResponse:
    """List organisation subscriptions with pagination and filters."""
    return await SuperAdminService(session).list_subscriptions(
        PaginationParams(page=page, page_size=page_size),
        search=search,
        status=status_filter,
        plan_name=plan,
        billing_cycle=billing_cycle,
    )


@router.post(
    "/subscriptions",
    response_model=SuccessResponse[SubscriptionDetailResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_subscription(
    payload: SubscriptionCreateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[SubscriptionDetailResponse]:
    """Assign a subscription to an organisation."""
    sub = await SuperAdminService(session).create_subscription(payload)
    return SuccessResponse(message="Subscription assigned.", data=sub)


@router.get(
    "/subscriptions/{identifier}", response_model=SuccessResponse[SubscriptionDetailResponse]
)
async def get_subscription(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[SubscriptionDetailResponse]:
    """Get subscription details by UUID or code."""
    sub = await SuperAdminService(session).get_subscription(identifier)
    return SuccessResponse(message="Subscription retrieved.", data=sub)


@router.post(
    "/subscriptions/{identifier}/renew",
    response_model=SuccessResponse[SubscriptionDetailResponse],
)
async def renew_subscription(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[SubscriptionDetailResponse]:
    """Renew a subscription."""
    sub = await SuperAdminService(session).renew_subscription(identifier)
    return SuccessResponse(message="Subscription renewed.", data=sub)


@router.post(
    "/subscriptions/{identifier}/cancel",
    response_model=SuccessResponse[SubscriptionDetailResponse],
)
async def cancel_subscription(
    identifier: str,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[SubscriptionDetailResponse]:
    """Cancel a subscription."""
    sub = await SuperAdminService(session).cancel_subscription(identifier)
    return SuccessResponse(message="Subscription cancelled.", data=sub)


@router.post(
    "/subscriptions/{identifier}/extend",
    response_model=SuccessResponse[SubscriptionDetailResponse],
)
async def extend_subscription(
    identifier: str,
    payload: ExtendSubscriptionRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[SubscriptionDetailResponse]:
    """Extend a subscription or trial validity."""
    sub = await SuperAdminService(session).extend_subscription(identifier, payload)
    return SuccessResponse(message="Subscription validity extended.", data=sub)


@router.post(
    "/subscriptions/{identifier}/change-plan",
    response_model=SuccessResponse[SubscriptionDetailResponse],
)
async def change_subscription_plan(
    identifier: str,
    payload: ChangePlanRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[SubscriptionDetailResponse]:
    """Change the plan or billing cycle on an existing subscription."""
    sub = await SuperAdminService(session).change_subscription_plan(identifier, payload)
    return SuccessResponse(message="Subscription plan updated.", data=sub)


@router.post(
    "/subscriptions/{identifier}/record-payment",
    response_model=SuccessResponse[SubscriptionDetailResponse],
)
async def record_payment(
    identifier: str,
    payload: RecordPaymentRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[SubscriptionDetailResponse]:
    """Record a verified payment against a subscription."""
    sub = await SuperAdminService(session).record_payment(identifier, payload)
    return SuccessResponse(message="Payment recorded.", data=sub)


# --- Platform Settings ---
@router.get("/settings", response_model=SuccessResponse[list[PlatformSettingSectionResponse]])
async def list_settings(
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[list[PlatformSettingSectionResponse]]:
    """Retrieve all persisted platform settings sections."""
    items = await SuperAdminService(session).list_settings()
    return SuccessResponse(message="Settings retrieved.", data=items)


@router.put(
    "/settings/{section_key}",
    response_model=SuccessResponse[PlatformSettingSectionResponse],
)
async def upsert_setting(
    section_key: str,
    payload: PlatformSettingUpdateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PlatformSettingSectionResponse]:
    """Persist configuration for a platform settings section."""
    item = await SuperAdminService(session).upsert_setting(section_key, payload)
    return SuccessResponse(message="Settings saved.", data=item)
