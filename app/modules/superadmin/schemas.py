"""Pydantic request and response schemas for Super Admin platform APIs."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.common.constants import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH


class PlanModuleSchema(BaseModel):
    """Module toggle item inside a subscription plan."""

    id: str
    name: str
    description: str
    enabled: bool = True


class PlanResponse(BaseModel):
    """Public representation of a subscription plan."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    pricing_model: str = "Flat"
    monthly_price: Decimal | None = None
    yearly_price: Decimal | None = None
    is_custom: bool
    trial_enabled: bool
    trial_days: int
    max_centres: int
    max_staff: int
    ocr_scans_per_month: int
    document_storage_gb: int
    modules: list[PlanModuleSchema]
    whatsapp_enabled: bool
    included_messages: int
    extra_message_price: Decimal
    status: str
    subscribers_count: int = 0
    created_at: datetime
    updated_at: datetime


class PlanListResponse(BaseModel):
    """Plan listing with status summary counts."""

    data: list[PlanResponse]
    counts: dict[str, int]


class PlanCreateRequest(BaseModel):
    """Create a new subscription plan."""

    name: str = Field(min_length=1, max_length=100)
    slug: str | None = Field(default=None, max_length=50)
    pricing_model: str = Field(default="Flat", pattern=r"^(Flat|Per-Centre)$")
    monthly_price: Decimal | None = Field(default=None, ge=0)
    yearly_price: Decimal | None = Field(default=None, ge=0)
    is_custom: bool = False
    trial_enabled: bool = True
    trial_days: int = Field(default=14, ge=0)
    max_centres: int = Field(default=5, ge=1)
    max_staff: int = Field(default=15, ge=1)
    ocr_scans_per_month: int = Field(default=1000, ge=0)
    document_storage_gb: int = Field(default=5, ge=1)
    modules: list[PlanModuleSchema] = Field(default_factory=list)
    whatsapp_enabled: bool = False
    included_messages: int = Field(default=0, ge=0)
    extra_message_price: Decimal = Field(default=Decimal("0.80"), ge=0)


class PlanUpdateRequest(BaseModel):
    """Update an existing subscription plan."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    pricing_model: str | None = Field(default=None, pattern=r"^(Flat|Per-Centre)$")
    monthly_price: Decimal | None = Field(default=None, ge=0)
    yearly_price: Decimal | None = Field(default=None, ge=0)
    is_custom: bool | None = None
    trial_enabled: bool | None = None
    trial_days: int | None = Field(default=None, ge=0)
    max_centres: int | None = Field(default=None, ge=1)
    max_staff: int | None = Field(default=None, ge=1)
    ocr_scans_per_month: int | None = Field(default=None, ge=0)
    document_storage_gb: int | None = Field(default=None, ge=1)
    modules: list[PlanModuleSchema] | None = None
    whatsapp_enabled: bool | None = None
    included_messages: int | None = Field(default=None, ge=0)
    extra_message_price: Decimal | None = Field(default=None, ge=0)


class OrganisationSummaryResponse(BaseModel):
    """Organisation row representation for listings and overview."""

    id: uuid.UUID
    code: str
    name: str
    owner_name: str
    owner_phone: str
    owner_email: str | None = None
    owner_user_id: uuid.UUID | None = None
    has_login_account: bool = False
    plan_name: str | None = None
    subscription_id: uuid.UUID | None = None
    subscription_code: str | None = None
    subscription_status: str | None = None
    has_active_subscription: bool = False
    billing_cycle: str | None = None
    expires_at: datetime | None = None
    pricing_model: str = "Flat"
    monthly_price: Decimal | None = None
    yearly_price: Decimal | None = None
    centres_used: int = 0
    centres_limit: int = 0
    purchased_centres: int | None = None
    owners_count: int = 1
    centre_invite_token: str | None = None
    centre_invite_enabled: bool = True
    status: str
    created_at: datetime


class CentreOnboardingLinkRequest(BaseModel):
    """SuperAdmin request to generate, regenerate, or toggle a centre onboarding link."""

    regenerate: bool = False
    enabled: bool | None = None


class CentreOnboardingLinkResponse(BaseModel):
    """Shareable centre onboarding link metadata for an organisation."""

    organisation_id: uuid.UUID
    organisation_name: str
    token: str
    enabled: bool
    centres_used: int
    centres_limit: int


class PublicCentreOnboardingCentreItem(BaseModel):
    """Existing centre summary shown on the public onboarding page."""

    id: uuid.UUID
    code: str
    name: str
    district: str


class PublicCentreOnboardingInfoResponse(BaseModel):
    """Public state for an organisation's shareable centre onboarding link."""

    organisation_name: str
    organisation_code: str
    owner_name: str
    plan_name: str | None = None
    centres_used: int
    centres_limit: int
    remaining_slots: int
    can_create: bool
    blocked_reason: str | None = None
    existing_centres: list[PublicCentreOnboardingCentreItem] = Field(default_factory=list)


class PublicCentreOnboardingCreateRequest(BaseModel):
    """Public request payload to register a new centre via an onboarding link."""

    name: str = Field(min_length=2, max_length=150)
    code: str | None = Field(default=None, max_length=30)
    district: str = Field(min_length=2, max_length=100)
    address: str = Field(min_length=2, max_length=255)
    phone: str = Field(min_length=7, max_length=20)


class PublicCentreOnboardingCreateResponse(BaseModel):
    """Response returned after creating a centre via an onboarding link."""

    centre: PublicCentreOnboardingCentreItem
    centres_used: int
    centres_limit: int
    remaining_slots: int


class OrganisationOwnerResponse(BaseModel):
    """Owner / partner entry belonging to an organisation."""

    user_id: uuid.UUID
    name: str
    phone: str
    email: str | None = None
    is_primary: bool = False
    is_active: bool = True
    created_at: datetime


class OrganisationOwnerCreateRequest(BaseModel):
    """Request payload to add a new co-owner / partner to an organisation."""

    name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=10, max_length=20)
    email: EmailStr | None = None
    password: str = Field(min_length=8, max_length=128)
    is_primary: bool = False


class OrganisationOwnerUpdateRequest(BaseModel):
    """Request payload to toggle active status or primary flag for a co-owner."""

    is_active: bool | None = None
    is_primary: bool | None = None


class OrganisationListResponse(BaseModel):
    """Paginated organisations with status counts."""

    data: list[OrganisationSummaryResponse]
    current_page: int
    page_size: int
    total_records: int
    total_pages: int
    counts: dict[str, int]


class OrganisationCreateRequest(BaseModel):
    """Create a new organisation and its owner login account."""

    name: str = Field(min_length=1, max_length=150)
    owner_name: str = Field(min_length=1, max_length=150)
    owner_phone: str = Field(min_length=10, max_length=20, pattern=r"^\+?\d{10,15}$")
    owner_email: EmailStr | None = None
    owner_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
    status: str = Field(default="Active")
    plan_id: uuid.UUID | None = None
    billing_cycle: str = Field(default="Monthly", pattern=r"^(Monthly|Yearly)$")
    is_trial: bool = False
    purchased_centres: int | None = Field(default=None, ge=1)
    payment_amount: Decimal | None = Field(default=None, ge=0)
    payment_reference: str | None = Field(default=None, max_length=100)


class SetOrganisationPasswordRequest(BaseModel):
    """Create or reset login credentials for an organisation owner."""

    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
    email: EmailStr | None = None


class OrganisationUpdateRequest(BaseModel):
    """Update an existing organisation."""

    name: str | None = Field(default=None, min_length=1, max_length=150)
    owner_name: str | None = Field(default=None, min_length=1, max_length=150)
    owner_phone: str | None = Field(default=None, min_length=10, max_length=20)
    owner_email: EmailStr | None = None


class CentreStaffResponse(BaseModel):
    """Staff member assigned to a centre."""

    id: uuid.UUID
    name: str
    phone: str
    role: str
    last_active_at: datetime | None = None
    is_active: bool


class CentreSummaryResponse(BaseModel):
    """Centre row representation."""

    id: uuid.UUID
    code: str
    name: str
    organisation_id: uuid.UUID
    organisation_name: str
    district: str
    address: str
    phone: str
    staff_count: int = 0
    puc_records_count: int = 0
    last_active_at: datetime | None = None
    status: str
    insurance_enabled: bool = False
    created_at: datetime


class CentreDetailResponse(CentreSummaryResponse):
    """Centre details including weekly records and assigned staff."""

    weekly_records: list[dict[str, Any]] = Field(default_factory=list)
    assigned_staff: list[CentreStaffResponse] = Field(default_factory=list)


class CentreListResponse(BaseModel):
    """Paginated centres with status counts."""

    data: list[CentreSummaryResponse]
    current_page: int
    page_size: int
    total_records: int
    total_pages: int
    counts: dict[str, int]


class CentreCreateRequest(BaseModel):
    """Create a new testing centre."""

    name: str = Field(min_length=1, max_length=150)
    organisation_id: uuid.UUID
    district: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=255)
    phone: str = Field(min_length=10, max_length=20)
    insurance_enabled: bool = False


class CentreUpdateRequest(BaseModel):
    """Update an existing testing centre."""

    name: str | None = Field(default=None, min_length=1, max_length=150)
    district: str | None = Field(default=None, min_length=1, max_length=100)
    address: str | None = Field(default=None, min_length=1, max_length=255)
    phone: str | None = Field(default=None, min_length=10, max_length=20)
    insurance_enabled: bool | None = None


class SubscriptionEventResponse(BaseModel):
    """Payment or lifecycle event for a subscription."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event: str
    amount: Decimal | None = None
    reference: str
    status: str
    created_at: datetime


class SubscriptionSummaryResponse(BaseModel):
    """Subscription row representation."""

    id: uuid.UUID
    code: str
    organisation_id: uuid.UUID
    organisation_name: str
    plan_id: uuid.UUID
    plan_name: str
    billing_cycle: str
    started_at: datetime
    expires_at: datetime
    grace_period_days: int
    access_after_expiry: str
    payment_status: str
    status: str
    purchased_centres: int | None = None


class SubscriptionDetailResponse(SubscriptionSummaryResponse):
    """Subscription details with usage quotas and payment history."""

    centres_used: int = 0
    centres_limit: int = 0
    staff_used: int = 0
    staff_limit: int = 0
    ocr_used: int = 0
    ocr_limit: int = 0
    storage_used_gb: float = 0.0
    storage_limit_gb: int = 0
    history: list[SubscriptionEventResponse] = Field(default_factory=list)


class SubscriptionListResponse(BaseModel):
    """Paginated subscriptions with status counts."""

    data: list[SubscriptionSummaryResponse]
    current_page: int
    page_size: int
    total_records: int
    total_pages: int
    counts: dict[str, int]


class SubscriptionCreateRequest(BaseModel):
    """Assign a subscription to an organisation."""

    organisation_id: uuid.UUID
    plan_id: uuid.UUID
    billing_cycle: str = Field(default="Monthly")
    duration_days: int = Field(default=30, ge=1)
    grace_period_days: int = Field(default=7, ge=0)
    is_trial: bool = False
    purchased_centres: int | None = Field(default=None, ge=1)


class RecordPaymentRequest(BaseModel):
    """Record a verified payment against a subscription."""

    amount: Decimal = Field(gt=0)
    reference: str = Field(min_length=1, max_length=100)


class ExtendSubscriptionRequest(BaseModel):
    """Extend subscription or trial validity by N days."""

    days: int = Field(ge=1, le=365)


class ChangePlanRequest(BaseModel):
    """Change the plan or billing cycle on an existing subscription."""

    plan_id: uuid.UUID
    billing_cycle: str | None = Field(default=None, pattern=r"^(Monthly|Yearly)$")
    purchased_centres: int | None = Field(default=None, ge=1)
    payment_amount: Decimal | None = Field(default=None, ge=0)
    payment_reference: str | None = Field(default=None, max_length=100)
    refund_difference: bool = False


class GrowthPoint(BaseModel):
    """Monthly growth & MRR data point."""

    month: str
    new_orgs: int
    new_centres: int
    mrr: float
    collections: float


class SubscriptionBreakdownItem(BaseModel):
    """Status count for subscription gauge."""

    label: str
    count: int


class OverviewResponse(BaseModel):
    """Super Admin Platform Overview KPIs, charts, and recent organisations."""

    total_organisations: int
    active_centres: int
    mrr: float
    expiring_subscriptions: int
    growth_series: list[GrowthPoint]
    subscription_breakdown: list[SubscriptionBreakdownItem]
    recent_organisations: list[OrganisationSummaryResponse]


class PlanPerformanceRow(BaseModel):
    """Aggregated plan performance row for Reports."""

    plan: str
    active_subscribers: int
    actual_collections: float
    mrr: float
    trial_conversion_pct: int
    renewal_rate_pct: int
    is_total: bool = False


class ReportsResponse(BaseModel):
    """Super Admin Reports KPIs, trends, and plan-wise performance."""

    actual_collections: float
    mrr: float
    arr: float
    refunds: float
    trend_series: list[GrowthPoint]
    plan_performance: list[PlanPerformanceRow]


class PlatformSettingSectionResponse(BaseModel):
    """Persisted configuration for a settings section."""

    section_key: str
    data: dict[str, Any]
    updated_at: datetime | None = None


class PlatformSettingUpdateRequest(BaseModel):
    """Update configuration data for a settings section."""

    data: dict[str, Any]
