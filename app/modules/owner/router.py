"""API endpoints for Organisation Owner overview and PUC record management."""

import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_active_user
from app.common.responses import SuccessResponse
from app.core.exceptions import NotFoundException
from app.db.session import get_db_session
from app.modules.owner.schemas import (
    BillCollectRequest,
    BillCreateRequest,
    BillListResponse,
    BillResponse,
    BulkAssignRenewalsRequest,
    BulkAssignRenewalsResponse,
    CustomerCreateRequest,
    CustomerListResponse,
    CustomerResponse,
    CustomerUpdateRequest,
    DailyClosingConfirmRequest,
    DailyClosingSummary,
    FinanceTransactionCreateRequest,
    FinanceTransactionResponse,
    InsuranceActivityCreateRequest,
    InsuranceAiQueryRequest,
    InsuranceAiQueryResponse,
    InsuranceEnquiryCreateRequest,
    InsuranceEnquiryResponse,
    InsuranceEnquiryStatusRequest,
    InsuranceOverviewResponse,
    InsurancePolicyCreateRequest,
    InsurancePolicyResponse,
    InsurancePolicyUpdateRequest,
    OwnerCentreCreateRequest,
    OwnerCentreDetailResponse,
    OwnerCentreListResponse,
    OwnerCentreStatusRequest,
    OwnerCentreUpdateRequest,
    OwnerFinanceOverviewResponse,
    OwnerLogoUploadResponse,
    OwnerOverviewResponse,
    OwnerPartnerCreateRequest,
    OwnerPartnerItem,
    OwnerPartnerListResponse,
    OwnerPartnerUpdateRequest,
    OwnerProfileUpdateRequest,
    OwnerReportsResponse,
    OwnerSettingSaveRequest,
    OwnerSettingsBundleResponse,
    OwnerSettingSectionResponse,
    OwnerStaffCreateRequest,
    OwnerStaffListResponse,
    OwnerStaffMemberResponse,
    OwnerStaffStatusRequest,
    OwnerStaffUpdateRequest,
    OwnerSubscriptionStatusResponse,
    PincodeLookupResponse,
    PolicyOcrExtractResponse,
    PucOcrExtractResponse,
    PucPhoneLookupResponse,
    PucRecordCreateRequest,
    PucRecordListResponse,
    PucRecordResponse,
    RenewalFollowupUpdateRequest,
    RenewalItemResponse,
    RenewalListResponse,
)
from app.modules.owner.service import OwnerService
from app.modules.users.models import User

router = APIRouter(prefix="/owner", tags=["Organisation Owner"])


@router.get("/overview", response_model=SuccessResponse[OwnerOverviewResponse])
async def get_owner_overview(
    centre_id: uuid.UUID | None = Query(default=None),
    period: str = Query(default="this_month"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerOverviewResponse]:
    """Retrieve live KPIs, centres, and recent PUC records for the owner's organisation."""
    data = await OwnerService(session).get_overview(
        current_user,
        centre_id=centre_id,
        period=period,
        date_from=date_from,
        date_to=date_to,
    )
    return SuccessResponse(message="Owner overview retrieved.", data=data)


@router.post(
    "/puc-records",
    response_model=SuccessResponse[PucRecordResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_puc_record(
    payload: PucRecordCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PucRecordResponse]:
    """Save a new PUC test record for one of the owner's centres."""
    record = await OwnerService(session).create_puc_record(current_user, payload)
    return SuccessResponse(message="PUC record saved successfully.", data=record)


@router.get(
    "/puc-records/lookup-by-phone",
    response_model=SuccessResponse[PucPhoneLookupResponse],
)
async def lookup_puc_by_phone(
    phone: str = Query(min_length=10, max_length=20),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PucPhoneLookupResponse]:
    """Look up customer details and linked vehicles by phone number for PUC entry."""
    data = await OwnerService(session).lookup_by_phone(current_user, phone)
    return SuccessResponse(message="Lookup completed.", data=data)


@router.post(
    "/puc-records/ocr",
    response_model=SuccessResponse[PucOcrExtractResponse],
)
async def extract_puc_certificate_ocr(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PucOcrExtractResponse]:
    """Run local offline OCR on an uploaded PUC certificate image or PDF."""
    content = await file.read()
    data = await OwnerService(session).extract_puc_ocr(
        current_user,
        filename=file.filename or "certificate",
        content=content,
    )
    return SuccessResponse(message="Certificate text extracted.", data=data)


@router.get("/insurance", response_model=SuccessResponse[InsuranceOverviewResponse])
async def get_insurance_overview(
    centre_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[InsuranceOverviewResponse]:
    """Retrieve insurance KPIs, conversion series, enquiries, policies, and renewals."""
    data = await OwnerService(session).get_insurance_overview(current_user, centre_id=centre_id)
    return SuccessResponse(message="Insurance overview retrieved.", data=data)


@router.post(
    "/insurance/enquiries",
    response_model=SuccessResponse[InsuranceEnquiryResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_insurance_enquiry(
    payload: InsuranceEnquiryCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[InsuranceEnquiryResponse]:
    """Create a new vehicle insurance enquiry."""
    enquiry = await OwnerService(session).create_insurance_enquiry(current_user, payload)
    return SuccessResponse(message="Insurance enquiry saved.", data=enquiry)


@router.patch(
    "/insurance/enquiries/{enquiry_id}/status",
    response_model=SuccessResponse[InsuranceEnquiryResponse],
)
async def update_insurance_enquiry_status(
    enquiry_id: uuid.UUID,
    payload: InsuranceEnquiryStatusRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[InsuranceEnquiryResponse]:
    """Update insurance enquiry status."""
    enquiry = await OwnerService(session).update_insurance_enquiry_status(
        current_user, enquiry_id, payload
    )
    return SuccessResponse(message="Enquiry status updated.", data=enquiry)


@router.post(
    "/insurance/enquiries/{enquiry_id}/activities",
    response_model=SuccessResponse[InsuranceEnquiryResponse],
)
async def add_enquiry_activity(
    enquiry_id: uuid.UUID,
    payload: InsuranceActivityCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[InsuranceEnquiryResponse]:
    """Record a call, WhatsApp, or remark entry in an enquiry's activity history."""
    enquiry = await OwnerService(session).add_enquiry_activity(current_user, enquiry_id, payload)
    return SuccessResponse(message="Activity recorded.", data=enquiry)


@router.post(
    "/insurance/enquiries/{enquiry_id}/quotations",
    response_model=SuccessResponse[InsuranceEnquiryResponse],
)
async def upload_enquiry_quotation(
    enquiry_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[InsuranceEnquiryResponse]:
    """Upload a quotation PDF/image to an insurance enquiry."""
    enquiry = await OwnerService(session).upload_enquiry_quotation(current_user, enquiry_id, file)
    return SuccessResponse(message="Quotation attached.", data=enquiry)


@router.get("/uploads/quotations/{filename}")
async def get_uploaded_quotation(filename: str) -> FileResponse:
    """Serve an uploaded quotation file from local storage."""
    safe_name = Path(filename).name
    if safe_name != filename or ".." in filename:
        raise NotFoundException(message="Quotation file not found.", error_code="FILE_NOT_FOUND")
    file_path = Path(__file__).resolve().parents[3] / "uploads" / "quotations" / safe_name
    if not file_path.is_file():
        raise NotFoundException(message="Quotation file not found.", error_code="FILE_NOT_FOUND")
    return FileResponse(file_path)


@router.post(
    "/insurance/policies/ocr",
    response_model=SuccessResponse[PolicyOcrExtractResponse],
)
async def extract_policy_ocr(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
) -> SuccessResponse[PolicyOcrExtractResponse]:
    """Extract policy fields from an uploaded insurance PDF or image."""
    _ = current_user
    data = await OwnerService.__new__(OwnerService).extract_policy_ocr(file)
    return SuccessResponse(message="Policy OCR complete.", data=data)


@router.post(
    "/insurance/policies",
    response_model=SuccessResponse[InsurancePolicyResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_insurance_policy(
    payload: InsurancePolicyCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[InsurancePolicyResponse]:
    """Add a new motor insurance policy."""
    policy = await OwnerService(session).create_insurance_policy(current_user, payload)
    return SuccessResponse(message="Insurance policy saved.", data=policy)


@router.patch(
    "/insurance/policies/{policy_id}",
    response_model=SuccessResponse[InsurancePolicyResponse],
)
async def update_insurance_policy(
    policy_id: uuid.UUID,
    payload: InsurancePolicyUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[InsurancePolicyResponse]:
    """Update an existing motor insurance policy."""
    policy = await OwnerService(session).update_insurance_policy(current_user, policy_id, payload)
    return SuccessResponse(message="Insurance policy updated.", data=policy)


@router.post(
    "/insurance/policies/{policy_id}/document",
    response_model=SuccessResponse[InsurancePolicyResponse],
)
async def upload_policy_document(
    policy_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[InsurancePolicyResponse]:
    """Upload a PDF/image policy document."""
    policy = await OwnerService(session).upload_policy_document(current_user, policy_id, file)
    return SuccessResponse(message="Policy document uploaded.", data=policy)


@router.post(
    "/insurance/renewals/bulk-assign",
    response_model=SuccessResponse[BulkAssignRenewalsResponse],
)
async def bulk_assign_insurance_renewals(
    payload: BulkAssignRenewalsRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[BulkAssignRenewalsResponse]:
    """Bulk-assign or round-robin distribute expiring policies to staff."""
    data = await OwnerService(session).bulk_assign_renewals(current_user, payload)
    return SuccessResponse(message="Renewals assigned successfully.", data=data)


@router.post(
    "/insurance/ai-query",
    response_model=SuccessResponse[InsuranceAiQueryResponse],
)
async def ask_insurance_ai(
    payload: InsuranceAiQueryRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[InsuranceAiQueryResponse]:
    """Ask the Owner Insurance AI assistant a question."""
    data = await OwnerService(session).ask_insurance_ai(current_user, payload)
    return SuccessResponse(message="AI response generated.", data=data)


@router.get("/uploads/policies/{filename}")
async def get_uploaded_policy_document(filename: str) -> FileResponse:
    """Serve an uploaded policy document from local storage."""
    safe_name = Path(filename).name
    if safe_name != filename or ".." in filename:
        raise NotFoundException(message="Policy document not found.", error_code="FILE_NOT_FOUND")
    file_path = Path(__file__).resolve().parents[3] / "uploads" / "policies" / safe_name
    if not file_path.is_file():
        raise NotFoundException(message="Policy document not found.", error_code="FILE_NOT_FOUND")
    return FileResponse(file_path)


@router.get("/puc-records", response_model=SuccessResponse[PucRecordListResponse])
async def list_puc_records(
    search: str | None = Query(default=None),
    centre_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    date_range: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PucRecordListResponse]:
    """List paginated, searchable, and filterable PUC test records for the owner."""
    data = await OwnerService(session).list_puc_records(
        current_user,
        search=search,
        centre_id=centre_id,
        status=status_filter,
        date_range=date_range,
        page=page,
        page_size=page_size,
    )
    return SuccessResponse(message="PUC records retrieved.", data=data)


@router.delete(
    "/puc-records/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_puc_record(
    record_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a PUC test record owned by the current organisation."""
    await OwnerService(session).delete_puc_record(current_user, record_id)


@router.get("/centres", response_model=SuccessResponse[OwnerCentreListResponse])
async def list_owner_centres(
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerCentreListResponse]:
    """List centres belonging to the logged-in owner's organisation."""
    data = await OwnerService(session).list_centres(
        current_user,
        search=search,
        status=status_filter,
    )
    return SuccessResponse(message="Centres retrieved.", data=data)


@router.post(
    "/centres",
    response_model=SuccessResponse[OwnerCentreDetailResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_owner_centre(
    payload: OwnerCentreCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerCentreDetailResponse]:
    """Create a new centre under the owner's organisation."""
    centre = await OwnerService(session).create_centre(current_user, payload)
    return SuccessResponse(message="Centre created successfully.", data=centre)


@router.patch("/centres/{centre_id}", response_model=SuccessResponse[OwnerCentreDetailResponse])
async def update_owner_centre(
    centre_id: uuid.UUID,
    payload: OwnerCentreUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerCentreDetailResponse]:
    """Update centre details for the owner's organisation."""
    centre = await OwnerService(session).update_centre(current_user, centre_id, payload)
    return SuccessResponse(message="Centre updated successfully.", data=centre)


@router.patch(
    "/centres/{centre_id}/status",
    response_model=SuccessResponse[OwnerCentreDetailResponse],
)
async def update_owner_centre_status(
    centre_id: uuid.UUID,
    payload: OwnerCentreStatusRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerCentreDetailResponse]:
    """Activate or deactivate a centre belonging to the owner's organisation."""
    centre = await OwnerService(session).update_centre_status(current_user, centre_id, payload)
    return SuccessResponse(message="Centre status updated.", data=centre)


@router.get("/staff", response_model=SuccessResponse[OwnerStaffListResponse])
async def list_owner_staff(
    search: str | None = Query(default=None),
    role: str | None = Query(default=None),
    centre_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerStaffListResponse]:
    """List staff members and centre assignments for the owner's organisation."""
    data = await OwnerService(session).list_staff(
        current_user,
        search=search,
        role=role,
        centre_id=centre_id,
        status=status_filter,
    )
    return SuccessResponse(message="Staff retrieved.", data=data)


@router.post(
    "/staff",
    response_model=SuccessResponse[OwnerStaffMemberResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_owner_staff(
    payload: OwnerStaffCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerStaffMemberResponse]:
    """Create or invite a staff member and assign them to centres."""
    member = await OwnerService(session).create_staff(current_user, payload)
    return SuccessResponse(message="Staff member saved.", data=member)


@router.patch("/staff/{staff_user_id}", response_model=SuccessResponse[OwnerStaffMemberResponse])
async def update_owner_staff(
    staff_user_id: uuid.UUID,
    payload: OwnerStaffUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerStaffMemberResponse]:
    """Update a staff member's details, role, and assigned centres."""
    member = await OwnerService(session).update_staff(current_user, staff_user_id, payload)
    return SuccessResponse(message="Staff member updated.", data=member)


@router.patch(
    "/staff/{staff_user_id}/status",
    response_model=SuccessResponse[OwnerStaffMemberResponse],
)
async def update_owner_staff_status(
    staff_user_id: uuid.UUID,
    payload: OwnerStaffStatusRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerStaffMemberResponse]:
    """Activate or deactivate a staff member account."""
    member = await OwnerService(session).update_staff_status(current_user, staff_user_id, payload)
    return SuccessResponse(message="Staff status updated.", data=member)


@router.get("/reports", response_model=SuccessResponse[OwnerReportsResponse])
async def get_owner_reports(
    centre_id: uuid.UUID | None = Query(default=None),
    date_range: str | None = Query(default=None),
    group_by: str = Query(default="Monthly"),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerReportsResponse]:
    """Retrieve aggregated PUC test, revenue, vehicle category, and centre-wise reports."""
    data = await OwnerService(session).get_reports(
        current_user,
        centre_id=centre_id,
        date_range=date_range,
        group_by=group_by,
    )
    return SuccessResponse(message="Reports retrieved.", data=data)


@router.get("/finance", response_model=SuccessResponse[OwnerFinanceOverviewResponse])
async def get_owner_finance(
    centre_id: uuid.UUID | None = Query(default=None),
    closing_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerFinanceOverviewResponse]:
    """Retrieve income, expenses, transactions, and daily closing summary."""
    data = await OwnerService(session).get_finance_overview(
        current_user,
        centre_id=centre_id,
        closing_date=closing_date,
    )
    return SuccessResponse(message="Finance overview retrieved.", data=data)


@router.post(
    "/finance/transactions",
    response_model=SuccessResponse[FinanceTransactionResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_finance_transaction(
    payload: FinanceTransactionCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[FinanceTransactionResponse]:
    """Record a manual income or expense transaction."""
    tx = await OwnerService(session).create_finance_transaction(current_user, payload)
    return SuccessResponse(message="Transaction saved.", data=tx)


@router.delete(
    "/finance/transactions/{tx_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_finance_transaction(
    tx_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a manual income or expense transaction."""
    await OwnerService(session).delete_finance_transaction(current_user, tx_id)


@router.post("/finance/daily-closing", response_model=SuccessResponse[DailyClosingSummary])
async def confirm_daily_closing(
    payload: DailyClosingConfirmRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[DailyClosingSummary]:
    """Confirm and persist daily cash closing for a centre and date."""
    summary = await OwnerService(session).confirm_daily_closing(current_user, payload)
    return SuccessResponse(message="Daily closing confirmed.", data=summary)


@router.get("/bills", response_model=SuccessResponse[BillListResponse])
async def list_owner_bills(
    search: str | None = Query(default=None),
    centre_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    payment_mode: str | None = Query(default=None),
    date_range: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[BillListResponse]:
    """List paginated, filtered bills and billing KPIs."""
    data = await OwnerService(session).list_bills(
        current_user,
        search=search,
        centre_id=centre_id,
        status=status_filter,
        payment_mode=payment_mode,
        date_range=date_range,
        page=page,
        page_size=page_size,
    )
    return SuccessResponse(message="Bills retrieved.", data=data)


@router.post(
    "/bills",
    response_model=SuccessResponse[BillResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_owner_bill(
    payload: BillCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[BillResponse]:
    """Create a new customer bill."""
    bill = await OwnerService(session).create_bill(current_user, payload)
    return SuccessResponse(message="Bill created successfully.", data=bill)


@router.post("/bills/{bill_id}/collect", response_model=SuccessResponse[BillResponse])
async def collect_owner_bill(
    bill_id: uuid.UUID,
    payload: BillCollectRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[BillResponse]:
    """Record a payment collection for an existing bill."""
    bill = await OwnerService(session).collect_bill(current_user, bill_id, payload)
    return SuccessResponse(message="Payment collected.", data=bill)


@router.patch("/bills/{bill_id}/void", response_model=SuccessResponse[BillResponse])
async def void_owner_bill(
    bill_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[BillResponse]:
    """Void an existing bill."""
    bill = await OwnerService(session).void_bill(current_user, bill_id)
    return SuccessResponse(message="Bill voided.", data=bill)


@router.get("/customers", response_model=SuccessResponse[CustomerListResponse])
async def list_owner_customers(
    search: str | None = Query(default=None),
    customer_type: str | None = Query(default=None),
    centre_id: uuid.UUID | None = Query(default=None),
    consent: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[CustomerListResponse]:
    """List paginated, filtered customer profiles for the owner's organisation."""
    data = await OwnerService(session).list_customers(
        current_user,
        search=search,
        customer_type=customer_type,
        centre_id=centre_id,
        consent=consent,
        page=page,
        page_size=page_size,
    )
    return SuccessResponse(message="Customers retrieved.", data=data)


@router.post(
    "/customers",
    response_model=SuccessResponse[CustomerResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_owner_customer(
    payload: CustomerCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[CustomerResponse]:
    """Create a new customer profile."""
    customer = await OwnerService(session).create_customer(current_user, payload)
    return SuccessResponse(message="Customer created successfully.", data=customer)


@router.patch("/customers/{customer_id}", response_model=SuccessResponse[CustomerResponse])
async def update_owner_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[CustomerResponse]:
    """Update a customer profile, linked vehicles, or reminder consent."""
    customer = await OwnerService(session).update_customer(current_user, customer_id, payload)
    return SuccessResponse(message="Customer updated successfully.", data=customer)


@router.get("/renewals", response_model=SuccessResponse[RenewalListResponse])
async def list_owner_renewals(
    bucket: str = Query(default="due_today"),
    search: str | None = Query(default=None),
    centre_id: uuid.UUID | None = Query(default=None),
    vehicle_type: str | None = Query(default=None),
    followup_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[RenewalListResponse]:
    """List PUC renewals grouped by expiry bucket with follow-up status."""
    data = await OwnerService(session).list_renewals(
        current_user,
        bucket=bucket,
        search=search,
        centre_id=centre_id,
        vehicle_type=vehicle_type,
        followup_status=followup_status,
        page=page,
        page_size=page_size,
    )
    return SuccessResponse(message="Renewals retrieved.", data=data)


@router.patch(
    "/renewals/{record_id}/followup",
    response_model=SuccessResponse[RenewalItemResponse],
)
async def update_renewal_followup(
    record_id: uuid.UUID,
    payload: RenewalFollowupUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[RenewalItemResponse]:
    """Update follow-up status for a PUC renewal record."""
    item = await OwnerService(session).update_renewal_followup(current_user, record_id, payload)
    return SuccessResponse(message="Follow-up status updated.", data=item)


@router.get(
    "/subscription-status",
    response_model=SuccessResponse[OwnerSubscriptionStatusResponse],
)
async def get_owner_subscription_status(
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerSubscriptionStatusResponse]:
    """Return active/expired subscription status, per-centre pricing, and admin contact details."""
    data = await OwnerService(session).get_subscription_status(current_user)
    return SuccessResponse(message="Subscription status retrieved.", data=data)


@router.get("/settings", response_model=SuccessResponse[OwnerSettingsBundleResponse])
async def get_owner_settings(
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerSettingsBundleResponse]:
    """Retrieve saved organisation settings, centres, and subscription usage."""
    data = await OwnerService(session).get_settings_bundle(current_user)
    return SuccessResponse(message="Settings retrieved.", data=data)


@router.put(
    "/settings/{section_key}",
    response_model=SuccessResponse[OwnerSettingSectionResponse],
)
async def save_owner_setting(
    section_key: str,
    payload: OwnerSettingSaveRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerSettingSectionResponse]:
    """Save configuration for a specific owner settings section."""
    saved = await OwnerService(session).save_setting(current_user, section_key, payload)
    return SuccessResponse(message="Settings saved successfully.", data=saved)


@router.post("/settings/logo", response_model=SuccessResponse[OwnerLogoUploadResponse])
async def upload_business_logo(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerLogoUploadResponse]:
    """Upload business logo to local project storage and save its URL."""
    result = await OwnerService(session).upload_business_logo(current_user, file)
    return SuccessResponse(message="Logo uploaded successfully.", data=result)


@router.get("/uploads/logos/{filename}")
async def get_uploaded_logo(filename: str) -> FileResponse:
    """Serve an uploaded business logo from local project storage."""
    safe_name = Path(filename).name
    if safe_name != filename or ".." in filename:
        raise NotFoundException(message="Logo file not found.", error_code="LOGO_NOT_FOUND")
    file_path = Path(__file__).resolve().parents[3] / "uploads" / "logos" / safe_name
    if not file_path.is_file():
        raise NotFoundException(message="Logo file not found.", error_code="LOGO_NOT_FOUND")
    return FileResponse(file_path)


@router.get("/pincode/{pincode}", response_model=SuccessResponse[PincodeLookupResponse])
async def lookup_pincode(
    pincode: str,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[PincodeLookupResponse]:
    """Look up city, state, and post offices for an Indian PIN code."""
    _ = current_user
    data = await OwnerService(session).lookup_pincode(pincode)
    return SuccessResponse(message="PIN code details retrieved.", data=data)


@router.patch("/settings/profile", response_model=SuccessResponse[dict])
async def update_owner_profile(
    payload: OwnerProfileUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[dict]:
    """Update the logged-in owner's profile details."""
    updated = await OwnerService(session).update_owner_profile(current_user, payload)
    return SuccessResponse(message="Profile updated successfully.", data=updated)


@router.get("/owners", response_model=SuccessResponse[OwnerPartnerListResponse])
async def list_co_owners(
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerPartnerListResponse]:
    """List all owners / partners for the current organisation."""
    data = await OwnerService(session).list_co_owners(current_user)
    return SuccessResponse(message="Organisation owners retrieved.", data=data)


@router.post(
    "/owners",
    response_model=SuccessResponse[OwnerPartnerItem],
    status_code=status.HTTP_201_CREATED,
)
async def add_co_owner(
    payload: OwnerPartnerCreateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerPartnerItem]:
    """Add a new co-owner / partner to the current organisation."""
    data = await OwnerService(session).add_co_owner(current_user, payload)
    return SuccessResponse(message="Co-owner added successfully.", data=data)


@router.patch("/owners/{user_id}", response_model=SuccessResponse[OwnerPartnerItem])
async def update_co_owner(
    user_id: uuid.UUID,
    payload: OwnerPartnerUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_db_session),
) -> SuccessResponse[OwnerPartnerItem]:
    """Update active status or transfer primary ownership for a co-owner."""
    data = await OwnerService(session).update_co_owner(current_user, user_id, payload)
    return SuccessResponse(message="Co-owner updated successfully.", data=data)
