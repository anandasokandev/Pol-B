"""Pydantic schemas for Organisation Owner overview and PUC record entry."""

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


def normalize_rc_number(value: str) -> str:
    """Normalize a vehicle RC number to compact uppercase format (e.g. KL07AB1234)."""
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def normalize_linked_rcs(value: str | None) -> str | None:
    """Normalize comma-separated RC numbers to compact uppercase format."""
    if value is None:
        return None
    parts = [normalize_rc_number(p) for p in value.split(",")]
    cleaned = [p for p in parts if p]
    return ", ".join(cleaned) if cleaned else None


class OwnerCentreOption(BaseModel):
    """Centre option belonging to the owner's organisation."""

    id: uuid.UUID
    code: str
    name: str
    district: str
    status: str
    insurance_enabled: bool = False


class OwnerActivityPoint(BaseModel):
    """Monthly test activity and revenue point."""

    month: str
    tests: int
    revenue: float


class PucRecordResponse(BaseModel):
    """Public representation of a PUC test record."""

    id: uuid.UUID
    centre_id: uuid.UUID
    centre_name: str
    customer_name: str
    customer_phone: str
    rc_number: str
    vehicle_type: str
    bs_norm: str
    fuel_type: str | None = None
    certificate_number: str | None = None
    test_fee: float
    payment_mode: str = "Cash"
    cash_amount: float = 0.0
    online_amount: float = 0.0
    status: str
    tested_at: datetime
    valid_until: datetime | None = None
    notes: str | None = None
    created_by_name: str | None = None


class PucRecordCreateRequest(BaseModel):
    """Create a new PUC test record (supports both core and extended fields)."""

    customer_name: str = Field(min_length=1, max_length=150)
    customer_phone: str = Field(min_length=10, max_length=20)
    rc_number: str = Field(min_length=4, max_length=30)
    bs_norm: str = Field(default="BS VI", min_length=1, max_length=20)
    vehicle_type: str = Field(default="Car / LMV", min_length=1, max_length=50)
    centre_id: uuid.UUID
    fuel_type: str | None = Field(default=None, max_length=30)
    certificate_number: str | None = Field(default=None, max_length=60)
    test_fee: Decimal = Field(default=Decimal("0.00"), ge=0)
    payment_mode: Literal["Cash", "UPI", "Card", "Split"] = Field(default="Cash")
    cash_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    online_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    status: Literal["Passed", "Failed"] = Field(default="Passed")
    valid_until: datetime | None = None
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("customer_name", mode="before")
    @classmethod
    def _strip_required_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("rc_number", mode="before")
    @classmethod
    def _normalize_rc(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_rc_number(value)
        return value


class OwnerOverviewResponse(BaseModel):
    """Organisation Owner Centre Overview KPIs, activity series, and recent records."""

    organisation_id: uuid.UUID
    organisation_name: str
    centres: list[OwnerCentreOption]
    tests_count: int
    pass_rate_pct: float
    collections_total: float
    renewals_due_count: int
    surplus_total: float
    activity_series: list[OwnerActivityPoint]
    recent_records: list[PucRecordResponse]


class PucRecordListResponse(BaseModel):
    """Paginated list of PUC test records for the owner's organisation."""

    items: list[PucRecordResponse]
    centres: list[OwnerCentreOption]
    total: int
    page: int
    page_size: int
    total_pages: int


class OwnerCentreDetailResponse(BaseModel):
    """Detailed centre item for Organisation Owner centre management."""

    id: uuid.UUID
    code: str
    name: str
    district: str
    address: str
    phone: str
    status: str
    staff_count: int
    puc_records_count: int
    created_at: datetime


class OwnerCentreListResponse(BaseModel):
    """Filtered centres list and status tab counts for the owner."""

    items: list[OwnerCentreDetailResponse]
    total_count: int
    active_count: int
    inactive_count: int


class OwnerCentreCreateRequest(BaseModel):
    """Create a new pollution testing centre under the owner's organisation."""

    name: str = Field(min_length=2, max_length=150)
    code: str | None = Field(default=None, max_length=30)
    district: str = Field(min_length=2, max_length=100)
    address: str = Field(min_length=2, max_length=255)
    phone: str = Field(min_length=10, max_length=20)


class OwnerCentreUpdateRequest(BaseModel):
    """Update an existing centre belonging to the owner's organisation."""

    name: str = Field(min_length=2, max_length=150)
    district: str = Field(min_length=2, max_length=100)
    address: str = Field(min_length=2, max_length=255)
    phone: str = Field(min_length=10, max_length=20)


class OwnerCentreStatusRequest(BaseModel):
    """Activate or deactivate an owner's centre."""

    status: str = Field(pattern="^(Active|Inactive)$")


class OwnerStaffCentreBadge(BaseModel):
    """Centre badge assigned to a staff member."""

    id: uuid.UUID
    name: str


class OwnerStaffMemberResponse(BaseModel):
    """Staff member entry in the owner's staff management table."""

    id: uuid.UUID
    name: str
    phone: str
    role: str
    assigned_centres: list[OwnerStaffCentreBadge]
    all_centres: bool = False
    can_renew_insurance: bool = False
    status: str
    last_active_at: datetime | None = None


class OwnerStaffListResponse(BaseModel):
    """Filtered staff list and status tab counts for the owner."""

    items: list[OwnerStaffMemberResponse]
    centres: list[OwnerCentreOption]
    total_count: int
    active_count: int
    invited_count: int
    inactive_count: int


class OwnerStaffCreateRequest(BaseModel):
    """Create or invite a staff member and assign them to centres."""

    name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=10, max_length=20)
    role: str = Field(pattern="^(Manager|Operator)$")
    centre_ids: list[uuid.UUID] = Field(min_length=1)
    can_renew_insurance: bool = False
    password: str | None = Field(default=None, min_length=8, max_length=128)
    invite: bool = False
    can_renew_insurance: bool = False


class OwnerStaffUpdateRequest(BaseModel):
    """Update staff member details, role, and assigned centres."""

    name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=10, max_length=20)
    role: str = Field(pattern="^(Manager|Operator)$")
    centre_ids: list[uuid.UUID] = Field(min_length=1)
    can_renew_insurance: bool = False


class OwnerStaffStatusRequest(BaseModel):
    """Activate or deactivate a staff account."""

    status: str = Field(pattern="^(Active|Inactive)$")


class OwnerPartnerItem(BaseModel):
    """Co-owner / partner entry for an organisation."""

    user_id: uuid.UUID
    name: str
    phone: str
    email: str | None = None
    is_primary: bool = False
    is_active: bool = True
    created_at: datetime


class OwnerPartnerListResponse(BaseModel):
    """List of co-owners / partners and whether the caller is the primary owner."""

    items: list[OwnerPartnerItem]
    is_current_user_primary: bool


class OwnerPartnerCreateRequest(BaseModel):
    """Request payload for an owner to add a co-owner / partner."""

    name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=10, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class OwnerPartnerUpdateRequest(BaseModel):
    """Request payload to activate/deactivate a co-owner or transfer primary ownership."""

    is_active: bool | None = None
    is_primary: bool | None = None


class OwnerIncomeExpensePoint(BaseModel):
    """Income and expense bar point for Reports chart."""

    label: str
    income: float
    expenses: float


class OwnerVehicleCategorySlice(BaseModel):
    """Vehicle category donut slice."""

    category: str
    count: int
    percentage: float


class OwnerCentrePerformanceRow(BaseModel):
    """Per-centre performance metrics row."""

    centre_id: uuid.UUID
    centre_name: str
    tests: int
    pass_rate_pct: float
    collections: float
    expenses: float
    cash_surplus: float
    renewal_rate_pct: float


class OwnerReportsResponse(BaseModel):
    """Aggregated Organisation Owner Reports response."""

    centres: list[OwnerCentreOption]
    puc_tests: int
    pass_rate_pct: float
    collections_total: float
    expenses_total: float
    net_cash_surplus: float
    renewal_conversion_pct: float
    income_expense_series: list[OwnerIncomeExpensePoint]
    vehicle_categories: list[OwnerVehicleCategorySlice]
    centre_performance: list[OwnerCentrePerformanceRow]


class FinanceTransactionResponse(BaseModel):
    """Unified income or expense transaction item."""

    id: str
    centre_id: uuid.UUID
    centre_name: str
    tx_type: str
    category: str
    description: str
    payment_mode: str
    amount: float
    occurred_at: datetime
    notes: str | None = None
    is_auto_puc: bool = False


class DailyClosingSummary(BaseModel):
    """Daily cash closing summary for a centre and date."""

    centre_id: uuid.UUID
    centre_name: str
    closing_date: date
    opening_balance: float
    cash_collections: float
    cash_expenses: float
    expected_closing: float
    actual_closing: float | None = None
    difference: float | None = None
    upi_collections: float
    card_collections: float
    remarks: str | None = None
    is_closed: bool = False
    closed_at: datetime | None = None


class OwnerFinanceOverviewResponse(BaseModel):
    """Income, expenses, transactions, and daily closing state for an owner."""

    centres: list[OwnerCentreOption]
    total_income: float
    total_expenses: float
    net_cash_surplus: float
    transactions: list[FinanceTransactionResponse]
    daily_closing: DailyClosingSummary | None = None


class FinanceTransactionCreateRequest(BaseModel):
    """Create a manual income or expense transaction."""

    centre_id: uuid.UUID
    tx_type: str = Field(default="Expense", pattern="^(Income|Expense)$")
    category: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=200)
    payment_mode: str = Field(default="Cash", pattern="^(Cash|UPI|Card)$")
    amount: Decimal = Field(gt=0)
    occurred_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=255)


class DailyClosingConfirmRequest(BaseModel):
    """Confirm and save daily cash closing for a centre and date."""

    centre_id: uuid.UUID
    closing_date: date
    opening_balance: Decimal = Field(default=Decimal("0.00"), ge=0)
    actual_closing: Decimal = Field(ge=0)
    remarks: str | None = Field(default=None, max_length=255)


class BillResponse(BaseModel):
    """Customer bill item."""

    id: uuid.UUID
    bill_number: str
    centre_id: uuid.UUID
    centre_name: str
    rc_number: str
    customer_name: str
    customer_phone: str | None = None
    payment_mode: str
    billed_amount: float
    paid_amount: float
    balance_amount: float
    status: str
    billed_at: datetime
    notes: str | None = None


class BillListResponse(BaseModel):
    """Paginated bills list with KPI totals and status tab counts."""

    items: list[BillResponse]
    centres: list[OwnerCentreOption]
    total_billed: float
    total_collected: float
    total_outstanding: float
    all_count: int
    paid_count: int
    partial_count: int
    unpaid_count: int
    voided_count: int
    total: int
    page: int
    page_size: int
    total_pages: int


class BillCreateRequest(BaseModel):
    """Create a new customer bill."""

    centre_id: uuid.UUID
    rc_number: str = Field(min_length=4, max_length=30)
    customer_name: str = Field(min_length=1, max_length=150)
    customer_phone: str | None = Field(default=None, max_length=20)
    payment_mode: str = Field(default="Cash", pattern="^(Cash|UPI|Card)$")
    billed_amount: Decimal = Field(gt=0)
    paid_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("rc_number", mode="before")
    @classmethod
    def _normalize_rc(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_rc_number(value)
        return value


class BillCollectRequest(BaseModel):
    """Collect payment towards an existing bill."""

    amount: Decimal = Field(gt=0)
    payment_mode: str = Field(default="Cash", pattern="^(Cash|UPI|Card)$")


class CustomerResponse(BaseModel):
    """Customer profile with linked vehicles and last PUC test info."""

    id: uuid.UUID
    centre_id: uuid.UUID | None = None
    centre_name: str | None = None
    name: str
    phone: str
    location: str | None = None
    customer_type: str
    reminder_consent: str
    linked_vehicles_count: int
    primary_rc: str | None = None
    linked_rc_numbers: str | None = None
    last_puc_test_at: datetime | None = None
    notes: str | None = None


class CustomerListResponse(BaseModel):
    """Paginated customer directory with type tab counts."""

    items: list[CustomerResponse]
    centres: list[OwnerCentreOption]
    all_count: int
    individual_count: int
    business_count: int
    total: int
    page: int
    page_size: int
    total_pages: int


class CustomerCreateRequest(BaseModel):
    """Create a new customer profile."""

    centre_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=10, max_length=20)
    location: str | None = Field(default=None, max_length=150)
    customer_type: str = Field(default="Individual", pattern="^(Individual|Business)$")
    reminder_consent: str = Field(default="Not set", pattern="^(Opted in|Not set|Opted out)$")
    linked_rc_numbers: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("linked_rc_numbers", mode="before")
    @classmethod
    def _normalize_rcs(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_linked_rcs(value)
        return value


class CustomerUpdateRequest(BaseModel):
    """Update customer profile, vehicles, or reminder consent."""

    centre_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=10, max_length=20)
    location: str | None = Field(default=None, max_length=150)
    customer_type: str = Field(default="Individual", pattern="^(Individual|Business)$")
    reminder_consent: str = Field(default="Not set", pattern="^(Opted in|Not set|Opted out)$")
    linked_rc_numbers: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("linked_rc_numbers", mode="before")
    @classmethod
    def _normalize_rcs(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_linked_rcs(value)
        return value


class RenewalItemResponse(BaseModel):
    """PUC renewal and follow-up record."""

    id: uuid.UUID
    centre_id: uuid.UUID
    centre_name: str
    rc_number: str
    customer_name: str
    customer_phone: str
    vehicle_type: str
    expiry_date: datetime | None = None
    followup_status: str
    notes: str | None = None
    next_followup_at: datetime | None = None


class RenewalListResponse(BaseModel):
    """Paginated PUC renewals with bucket counts."""

    items: list[RenewalItemResponse]
    centres: list[OwnerCentreOption]
    due_today_count: int
    next_7_days_count: int
    next_30_days_count: int
    expired_count: int
    renewed_count: int
    total: int
    page: int
    page_size: int
    total_pages: int


class RenewalFollowupUpdateRequest(BaseModel):
    """Update follow-up status for a PUC renewal record."""

    followup_status: str | None = Field(
        default=None, pattern="^(Pending|Contacted|No response|Renewed)$"
    )
    notes: str | None = Field(default=None, max_length=255)
    next_followup_at: datetime | None = None


class OwnerSettingSectionResponse(BaseModel):
    """Saved settings section payload."""

    section_key: str
    data: dict


class AdminContactInfo(BaseModel):
    """Platform administrator contact details shown when subscription renewal is needed."""

    name: str
    phone: str
    email: str | None = None


class OwnerSubscriptionStatusResponse(BaseModel):
    """Live subscription status and pricing breakdown for owner or centre staff."""

    organisation_id: uuid.UUID | None = None
    organisation_name: str | None = None
    has_active_subscription: bool
    is_expiring_soon: bool = False
    days_remaining: int | None = None
    status: str
    plan_name: str | None = None
    pricing_model: str = "Flat"
    monthly_price: float = 0.0
    yearly_price: float = 0.0
    centres_count: int = 0
    calculated_monthly_amount: float = 0.0
    calculated_yearly_amount: float = 0.0
    billing_cycle: str | None = None
    expires_at: datetime | None = None
    is_owner: bool = False
    insurance_enabled: bool = False
    admin_contact: AdminContactInfo


class OwnerSubscriptionInfo(BaseModel):
    """Subscription and usage summary for the owner's Settings -> Subscription tab."""

    plan_name: str
    status: str
    billing_cycle: str
    expires_at: datetime | None = None
    centres_used: int
    centres_limit: int
    staff_used: int
    staff_limit: int


class OwnerSettingsBundleResponse(BaseModel):
    """Complete settings bundle including saved sections, centres, and subscription info."""

    organisation_name: str
    centres: list[OwnerCentreOption]
    sections: list[OwnerSettingSectionResponse]
    subscription: OwnerSubscriptionInfo | None = None


class OwnerSettingSaveRequest(BaseModel):
    """Upsert JSON configuration for a settings section."""

    data: dict


class OwnerLogoUploadResponse(BaseModel):
    """Response returned after uploading an organisation logo."""

    logo_url: str


class PincodePostOfficeItem(BaseModel):
    """Post office entry returned by India Post PIN code lookup."""

    name: str
    block: str | None = None
    district: str
    state: str


class PincodeLookupResponse(BaseModel):
    """Normalized PIN code lookup response for address auto-fill."""

    pincode: str
    city: str
    state: str
    post_offices: list[PincodePostOfficeItem]


class OwnerProfileUpdateRequest(BaseModel):
    """Update the logged-in owner's profile."""

    name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=10, max_length=20)
    email: str | None = Field(default=None, max_length=255)


class PucLinkedVehicleOption(BaseModel):
    """Previously recorded vehicle details linked to a customer's phone number."""

    rc_number: str
    vehicle_type: str
    bs_norm: str
    fuel_type: str | None = None
    centre_id: uuid.UUID | None = None
    test_fee: float | None = None


class PucPhoneLookupResponse(BaseModel):
    """Customer and linked vehicle suggestions for PUC entry phone lookup."""

    found: bool
    customer_name: str | None = None
    customer_phone: str | None = None
    vehicles: list[PucLinkedVehicleOption]


class PucOcrExtractResponse(BaseModel):
    """Structured fields extracted from an uploaded PUC certificate via local OCR."""

    rc_number: str | None = None
    customer_name: str | None = None
    customer_phone: str | None = None
    bs_norm: str | None = None
    vehicle_type: str | None = None
    fuel_type: str | None = None
    certificate_number: str | None = None
    test_fee: float | None = None
    valid_until: str | None = None
    status: str | None = None
    raw_text: str = ""


class InsuranceConversionPoint(BaseModel):
    """Monthly insurance enquiry & conversion series point."""

    month: str
    enquiries: int
    converted: int


class InsuranceActivityItem(BaseModel):
    """Single activity log entry on an insurance enquiry."""

    id: str
    kind: str
    actor: str
    message: str
    created_at: str


class InsuranceQuotationItem(BaseModel):
    """Uploaded quotation file attached to an insurance enquiry."""

    id: str
    filename: str
    file_url: str
    uploaded_at: str


class InsuranceEnquiryResponse(BaseModel):
    """Insurance enquiry and follow-up item."""

    id: uuid.UUID
    code: str
    centre_id: uuid.UUID
    centre_name: str
    customer_name: str
    customer_phone: str
    rc_number: str
    enquiry_type: str = "New Policy"
    source: str = "Direct"
    vehicle_type: str | None = None
    fuel_type: str | None = None
    assigned_to: str | None = None
    followup_at: datetime | None = None
    status: str
    lost_reason: str | None = None
    is_overdue: bool = False
    notes: str | None = None
    has_linked_customer: bool = False
    has_linked_vehicle: bool = False
    activities: list[InsuranceActivityItem] = Field(default_factory=list)
    quotations: list[InsuranceQuotationItem] = Field(default_factory=list)
    created_at: datetime


class InsurancePolicyResponse(BaseModel):
    """Motor insurance policy item."""

    id: uuid.UUID
    centre_id: uuid.UUID
    centre_name: str
    customer_name: str
    customer_phone: str
    rc_number: str
    insurer: str
    policy_number: str | None = None
    policy_type: str
    premium_amount: float
    commission_pct: float = 0.0
    commission_amount: float = 0.0
    expiry_date: date
    od_expiry_date: date | None = None
    tp_expiry_date: date | None = None
    document_url: str | None = None
    document_name: str | None = None
    status: str
    notes: str | None = None


class InsuranceAlertItem(BaseModel):
    """Actionable owner alert for overdue follow-ups or unassigned expiring renewals."""

    id: str
    severity: Literal["critical", "warning", "info"]
    title: str
    detail: str
    target_tab: Literal["Enquiries", "Renewals"] = "Renewals"
    staff_name: str | None = None


class InsuranceDailySummary(BaseModel):
    """Today's insurance team activity & conversion summary."""

    calls_today: int = 0
    whatsapp_today: int = 0
    quotes_today: int = 0
    converted_today: int = 0
    new_enquiries_today: int = 0
    overdue_now: int = 0


class InsuranceLostReasonPoint(BaseModel):
    """Aggregated lost enquiry breakdown by reason."""

    reason: str
    count: int
    premium_lost: float = 0.0


class InsuranceOverviewResponse(BaseModel):
    """Complete Insurance dashboard, enquiries, policies, and renewals."""

    centres: list[OwnerCentreOption]
    staff_names: list[str] = Field(default_factory=list)
    open_enquiries_count: int
    new_enquiries_this_week: int
    followups_today_count: int
    overdue_followups_count: int
    active_policies_count: int
    upcoming_renewals_count: int
    total_commission_earned: float = 0.0
    alerts: list[InsuranceAlertItem] = Field(default_factory=list)
    daily_summary: InsuranceDailySummary | None = None
    lost_reason_breakdown: list[InsuranceLostReasonPoint] = Field(default_factory=list)
    conversion_series: list[InsuranceConversionPoint]
    pending_followups: list[InsuranceEnquiryResponse]
    upcoming_renewals: list[InsurancePolicyResponse]
    enquiries: list[InsuranceEnquiryResponse]
    policies: list[InsurancePolicyResponse]


class InsuranceEnquiryCreateRequest(BaseModel):
    """Create a new vehicle insurance enquiry."""

    centre_id: uuid.UUID
    customer_name: str = Field(min_length=1, max_length=150)
    customer_phone: str = Field(min_length=10, max_length=20)
    rc_number: str = Field(min_length=4, max_length=30)
    enquiry_type: str = Field(default="New Policy", max_length=30)
    source: str = Field(default="Direct", max_length=50)
    vehicle_type: str | None = Field(default=None, max_length=50)
    fuel_type: str | None = Field(default=None, max_length=30)
    assigned_to: str | None = Field(default=None, max_length=100)
    followup_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("rc_number", mode="before")
    @classmethod
    def _normalize_rc(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_rc_number(value)
        return value


class InsuranceEnquiryStatusRequest(BaseModel):
    """Update status, staff assignment, or follow-up date of an insurance enquiry."""

    status: str | None = Field(
        default=None,
        pattern="^(New|Contacted|Quote Shared|Follow-up|Converted|Closed|Open|Lost)$",
    )
    assigned_to: str | None = Field(default=None, max_length=100)
    followup_at: datetime | None = None
    lost_reason: str | None = Field(default=None, max_length=80)
    remark: str | None = Field(default=None, max_length=255)


class InsuranceActivityCreateRequest(BaseModel):
    """Add an activity remark/call/whatsapp entry to an insurance enquiry."""

    kind: str = Field(default="call", pattern="^(call|whatsapp|note|quote)$")
    message: str = Field(min_length=1, max_length=500)
    actor: str | None = Field(default=None, max_length=100)


class InsurancePolicyCreateRequest(BaseModel):
    """Add a new motor insurance policy."""

    centre_id: uuid.UUID
    customer_name: str = Field(min_length=1, max_length=150)
    customer_phone: str = Field(min_length=10, max_length=20)
    rc_number: str = Field(min_length=4, max_length=30)
    insurer: str = Field(min_length=2, max_length=120)
    policy_number: str | None = Field(default=None, max_length=80)
    policy_type: str = Field(default="Comprehensive", max_length=40)
    premium_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    commission_pct: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    commission_amount: Decimal | None = Field(default=None, ge=0)
    expiry_date: date
    od_expiry_date: date | None = None
    tp_expiry_date: date | None = None
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("rc_number", mode="before")
    @classmethod
    def _normalize_rc(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_rc_number(value)
        return value


class InsurancePolicyUpdateRequest(BaseModel):
    """Update an existing motor insurance policy."""

    insurer: str | None = Field(default=None, min_length=2, max_length=120)
    policy_number: str | None = Field(default=None, max_length=80)
    policy_type: str | None = Field(default=None, max_length=40)
    premium_amount: Decimal | None = Field(default=None, ge=0)
    commission_pct: Decimal | None = Field(default=None, ge=0, le=100)
    commission_amount: Decimal | None = Field(default=None, ge=0)
    expiry_date: date | None = None
    od_expiry_date: date | None = None
    tp_expiry_date: date | None = None
    status: str | None = Field(default=None, pattern="^(Active|Cancelled)$")
    notes: str | None = Field(default=None, max_length=255)


class BulkAssignRenewalsRequest(BaseModel):
    """Bulk-assign expiring insurance policies to one or multiple staff members."""

    policy_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    assigned_to: str | None = Field(default=None, max_length=100)
    staff_names: list[str] = Field(default_factory=list)


class BulkAssignRenewalsResponse(BaseModel):
    """Result of bulk renewal assignment."""

    assigned_count: int


class InsuranceAiQueryRequest(BaseModel):
    """Natural-language question for the Owner Insurance AI assistant."""

    question: str = Field(min_length=2, max_length=500)
    centre_id: uuid.UUID | None = None


class InsuranceAiQueryResponse(BaseModel):
    """AI assistant answer backed by Gemini and/or Smart Query Engine."""

    answer: str
    engine: Literal["gemini", "smart_engine"]
    highlights: list[str] = Field(default_factory=list)


class PolicyOcrExtractResponse(BaseModel):
    """Extracted motor insurance policy fields from uploaded PDF or image."""

    rc_number: str | None = None
    customer_name: str | None = None
    insurer: str | None = None
    policy_number: str | None = None
    policy_type: str | None = None
    premium_amount: float | None = None
    od_expiry_date: date | None = None
    tp_expiry_date: date | None = None
    raw_text: str = ""
