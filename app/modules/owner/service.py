"""Business logic for Organisation Owner overview and PUC record entry."""

import asyncio
import math
import secrets
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal

import httpx
from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.utils import utc_now
from app.core.exceptions import (
    BusinessRuleException,
    DuplicateRecordException,
    ForbiddenException,
    NotFoundException,
)
from app.core.security import hash_password
from app.modules.owner.ai_assistant import answer_insurance_query
from app.modules.owner.models import (
    BillRecord,
    CustomerProfile,
    DailyClosing,
    FinanceTransaction,
    InsuranceEnquiry,
    InsurancePolicy,
    PucRecord,
)
from app.modules.owner.ocr import extract_text_from_certificate, parse_puc_certificate_text
from app.modules.owner.repository import OwnerRepository
from app.modules.owner.schemas import (
    AdminContactInfo,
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
    InsuranceActivityItem,
    InsuranceAiQueryRequest,
    InsuranceAiQueryResponse,
    InsuranceAlertItem,
    InsuranceConversionPoint,
    InsuranceDailySummary,
    InsuranceEnquiryCreateRequest,
    InsuranceEnquiryResponse,
    InsuranceEnquiryStatusRequest,
    InsuranceLostReasonPoint,
    InsuranceOverviewResponse,
    InsurancePolicyCreateRequest,
    InsurancePolicyResponse,
    InsurancePolicyUpdateRequest,
    InsuranceQuotationItem,
    OwnerActivityPoint,
    OwnerCentreCreateRequest,
    OwnerCentreDetailResponse,
    OwnerCentreListResponse,
    OwnerCentreOption,
    OwnerCentrePerformanceRow,
    OwnerCentreStatusRequest,
    OwnerCentreUpdateRequest,
    OwnerFinanceOverviewResponse,
    OwnerIncomeExpensePoint,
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
    OwnerStaffCentreBadge,
    OwnerStaffCreateRequest,
    OwnerStaffListResponse,
    OwnerStaffMemberResponse,
    OwnerStaffStatusRequest,
    OwnerStaffUpdateRequest,
    OwnerSubscriptionInfo,
    OwnerSubscriptionStatusResponse,
    OwnerVehicleCategorySlice,
    PincodeLookupResponse,
    PincodePostOfficeItem,
    PolicyOcrExtractResponse,
    PucLinkedVehicleOption,
    PucOcrExtractResponse,
    PucPhoneLookupResponse,
    PucRecordCreateRequest,
    PucRecordListResponse,
    PucRecordResponse,
    RenewalFollowupUpdateRequest,
    RenewalItemResponse,
    RenewalListResponse,
)
from app.modules.superadmin.models import Centre, CentreStaff, Organisation, OrganisationOwner
from app.modules.users.models import User


@dataclass(frozen=True)
class OrgAccessContext:
    """Resolved organisation, desk role, and allowed centre IDs for the active user."""

    org: Organisation
    role: Literal["Owner", "Manager", "Operator"]
    allowed_centre_ids: set[uuid.UUID] | None
    can_renew_insurance: bool = True


class OwnerService:
    """Service layer for organisation-owner scoped operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = OwnerRepository(session)

    async def _get_org_context(
        self,
        current_user: User,
        *,
        allowed_roles: tuple[str, ...] | None = None,
    ) -> OrgAccessContext:
        org = await self.repo.get_owned_organisation(current_user.id)
        if org is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )
        desk_role, assigned_ids = await self.repo.get_desk_access_for_user(current_user)
        if desk_role is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )
        if allowed_roles is not None and desk_role not in allowed_roles:
            raise ForbiddenException(
                message="You do not have permission to perform this action.",
                error_code="INSUFFICIENT_ROLE_PERMISSION",
            )
        allowed_set = None if desk_role == "Owner" else set(assigned_ids)
        can_renew_ins = (
            True
            if desk_role in ("Owner", "Manager")
            else await self.repo.get_staff_can_renew_insurance(current_user)
        )
        return OrgAccessContext(
            org=org,
            role=desk_role,  # type: ignore[arg-type]
            allowed_centre_ids=allowed_set,
            can_renew_insurance=can_renew_ins,
        )

    def _ensure_centre_allowed(self, ctx: OrgAccessContext, centre_id: uuid.UUID) -> None:
        if ctx.allowed_centre_ids is not None and centre_id not in ctx.allowed_centre_ids:
            raise ForbiddenException(
                message="You do not have access to this centre.",
                error_code="CENTRE_ACCESS_DENIED",
            )

    def _visible_centres(self, ctx: OrgAccessContext) -> list[Centre]:
        if ctx.allowed_centre_ids is None:
            return list(ctx.org.centres)
        return [c for c in ctx.org.centres if c.id in ctx.allowed_centre_ids]

    def _ensure_insurance_enabled(
        self, ctx: OrgAccessContext, centre_id: uuid.UUID | None = None
    ) -> set[uuid.UUID]:
        enabled_ids = {c.id for c in self._visible_centres(ctx) if c.insurance_enabled}
        if centre_id is not None:
            if centre_id not in enabled_ids:
                raise ForbiddenException(
                    message="Insurance module is not enabled for this centre. Contact Super Admin.",
                    error_code="INSURANCE_NOT_ENABLED",
                )
        elif not enabled_ids:
            raise ForbiddenException(
                message=(
                    "Insurance module is not enabled for any of your centres. Contact Super Admin."
                ),
                error_code="INSURANCE_NOT_ENABLED",
            )
        return enabled_ids

    def _map_record(self, rec: PucRecord, centre_name: str | None = None) -> PucRecordResponse:
        return PucRecordResponse(
            id=rec.id,
            centre_id=rec.centre_id,
            centre_name=centre_name or (rec.centre.name if rec.centre else ""),
            customer_name=rec.customer_name,
            customer_phone=rec.customer_phone,
            rc_number=rec.rc_number,
            vehicle_type=rec.vehicle_type,
            bs_norm=rec.bs_norm,
            fuel_type=rec.fuel_type,
            certificate_number=rec.certificate_number,
            test_fee=float(rec.test_fee),
            payment_mode=rec.payment_mode,
            cash_amount=float(rec.cash_amount),
            online_amount=float(rec.online_amount),
            status=rec.status,
            tested_at=rec.tested_at,
            valid_until=rec.valid_until,
            notes=rec.notes,
            created_by_name=rec.created_by_name,
        )

    @staticmethod
    def _resolve_overview_range(
        period: str,
        date_from: date | None,
        date_to: date | None,
    ) -> tuple[datetime | None, datetime | None]:
        ist = timezone(timedelta(hours=5, minutes=30))
        now_ist = utc_now().astimezone(ist)
        today_start = now_ist.replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = now_ist.replace(hour=23, minute=59, second=59, microsecond=999999)

        if period == "today":
            return today_start, today_end
        if period == "this_week":
            week_start = today_start - timedelta(days=today_start.weekday())
            return week_start, today_end
        if period == "this_month":
            return today_start.replace(day=1), today_end
        if period == "previous_month":
            first_of_this = today_start.replace(day=1)
            prev_end = first_of_this - timedelta(microseconds=1)
            prev_start = prev_end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            return prev_start, prev_end
        if period == "this_year":
            return today_start.replace(month=1, day=1), today_end
        if period == "custom":
            start_dt = datetime.combine(date_from, time.min, tzinfo=ist) if date_from else None
            end_dt = datetime.combine(date_to, time.max, tzinfo=ist) if date_to else None
            return start_dt, end_dt
        return None, None

    async def get_overview(
        self,
        current_user: User,
        *,
        centre_id: uuid.UUID | None = None,
        period: str = "this_month",
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> OwnerOverviewResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org

        if centre_id is not None:
            owned_centre = await self.repo.get_owned_centre(org.id, centre_id)
            if owned_centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            self._ensure_centre_allowed(ctx, centre_id)

        effective_centre_id = centre_id
        if (
            effective_centre_id is None
            and ctx.allowed_centre_ids is not None
            and len(ctx.allowed_centre_ids) == 1
        ):
            effective_centre_id = next(iter(ctx.allowed_centre_ids))

        start_dt, end_dt = self._resolve_overview_range(period, date_from, date_to)
        stats = await self.repo.get_overview_stats(
            org.id,
            centre_id=effective_centre_id,
            start_dt=start_dt,
            end_dt=end_dt,
        )
        all_records = await self.repo.get_records_for_reports(org.id, centre_id=effective_centre_id)
        if start_dt is not None:
            all_records = [r for r in all_records if r.tested_at >= start_dt]
        if end_dt is not None:
            all_records = [r for r in all_records if r.tested_at <= end_dt]
        monthly_buckets: dict[str, dict[str, float]] = {}
        for r in all_records:
            m_label = r.tested_at.strftime("%b")
            bucket = monthly_buckets.setdefault(m_label, {"tests": 0.0, "revenue": 0.0})
            bucket["tests"] += 1.0
            bucket["revenue"] = round(bucket["revenue"] + float(r.test_fee), 2)

        activity_series = [
            OwnerActivityPoint(
                month=month_lbl,
                tests=int(vals["tests"]),
                revenue=vals["revenue"],
            )
            for month_lbl, vals in monthly_buckets.items()
        ]

        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
                insurance_enabled=c.insurance_enabled,
            )
            for c in self._visible_centres(ctx)
        ]

        is_operator = ctx.role == "Operator"
        return OwnerOverviewResponse(
            organisation_id=org.id,
            organisation_name=org.name,
            centres=centres,
            tests_count=0 if is_operator else stats["tests_count"],
            pass_rate_pct=0.0 if is_operator else stats["pass_rate_pct"],
            collections_total=0.0 if is_operator else stats["collections_total"],
            renewals_due_count=0 if is_operator else stats["renewals_due_count"],
            surplus_total=0.0 if is_operator else stats["surplus_total"],
            activity_series=[] if is_operator else activity_series,
            recent_records=[self._map_record(r) for r in stats["recent"]],
        )

    async def create_puc_record(
        self,
        current_user: User,
        payload: PucRecordCreateRequest,
    ) -> PucRecordResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org

        centre = await self.repo.get_owned_centre(org.id, payload.centre_id)
        if centre is None:
            raise NotFoundException("Selected centre does not belong to your organisation.")
        self._ensure_centre_allowed(ctx, centre.id)
        if centre.status != "Active":
            raise BusinessRuleException(
                "Cannot record a PUC test for an inactive or suspended centre."
            )

        cert_number = payload.certificate_number.strip() if payload.certificate_number else None
        if cert_number:
            dup = await self.repo.get_owned_record_by_certificate_number(org.id, cert_number)
            if dup is not None:
                raise DuplicateRecordException(
                    "A PUC record with this certificate number already exists."
                )

        now = utc_now()
        valid_until = payload.valid_until or (now + timedelta(days=180))

        if payload.payment_mode == "Cash":
            cash_amount = payload.test_fee
            online_amount = Decimal("0.00")
        elif payload.payment_mode in ("UPI", "Card"):
            cash_amount = Decimal("0.00")
            online_amount = payload.test_fee
        else:
            cash_amount = payload.cash_amount
            online_amount = payload.online_amount
            if cash_amount + online_amount != payload.test_fee:
                raise BusinessRuleException(
                    "For Split payment, Cash + Online amount must equal Test Fee."
                )

        record = PucRecord(
            organisation_id=org.id,
            centre_id=centre.id,
            customer_name=payload.customer_name.strip(),
            customer_phone=payload.customer_phone.strip(),
            rc_number=payload.rc_number.strip().upper(),
            vehicle_type=payload.vehicle_type.strip(),
            bs_norm=payload.bs_norm.strip(),
            fuel_type=payload.fuel_type.strip() if payload.fuel_type else None,
            certificate_number=cert_number,
            test_fee=payload.test_fee,
            payment_mode=payload.payment_mode,
            cash_amount=cash_amount,
            online_amount=online_amount,
            status=payload.status,
            tested_at=now,
            valid_until=valid_until,
            notes=payload.notes.strip() if payload.notes else None,
            created_by_user_id=current_user.id,
            created_by_name=(
                f"{current_user.name} ({ctx.role})" if ctx.role else current_user.name
            ),
        )
        self.session.add(record)
        centre.puc_records_count = (centre.puc_records_count or 0) + 1
        centre.last_active_at = now

        # Auto-upsert customer profile for this PUC record
        existing_customer = await self.repo.get_owned_customer_by_phone(
            org.id, record.customer_phone
        )
        if existing_customer is None:
            self.session.add(
                CustomerProfile(
                    organisation_id=org.id,
                    centre_id=centre.id,
                    name=record.customer_name,
                    phone=record.customer_phone,
                    location=centre.district,
                    customer_type="Individual",
                    reminder_consent="Not set",
                    linked_rc_numbers=record.rc_number,
                )
            )
        else:
            existing_rcs = [
                rc.strip().upper()
                for rc in (existing_customer.linked_rc_numbers or "").split(",")
                if rc.strip()
            ]
            if record.rc_number not in existing_rcs:
                existing_rcs.append(record.rc_number)
                existing_customer.linked_rc_numbers = ", ".join(existing_rcs)

        await self.session.commit()
        await self.session.refresh(record)
        return self._map_record(record, centre_name=centre.name)

    async def list_puc_records(
        self,
        current_user: User,
        *,
        search: str | None = None,
        centre_id: uuid.UUID | None = None,
        status: str | None = None,
        date_range: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> PucRecordListResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org

        if centre_id is not None:
            owned_centre = await self.repo.get_owned_centre(org.id, centre_id)
            if owned_centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            self._ensure_centre_allowed(ctx, centre_id)

        effective_centre_id = centre_id
        if (
            effective_centre_id is None
            and ctx.allowed_centre_ids is not None
            and len(ctx.allowed_centre_ids) == 1
        ):
            effective_centre_id = next(iter(ctx.allowed_centre_ids))

        rows, total = await self.repo.list_puc_records(
            org.id,
            search=search,
            centre_id=effective_centre_id,
            status=status,
            date_range=date_range,
            page=page,
            page_size=page_size,
        )
        if (
            ctx.allowed_centre_ids is not None
            and centre_id is None
            and len(ctx.allowed_centre_ids) > 1
        ):
            rows = [r for r in rows if r.centre_id in ctx.allowed_centre_ids]
            total = len(rows)
        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
                insurance_enabled=c.insurance_enabled,
            )
            for c in self._visible_centres(ctx)
        ]
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

        return PucRecordListResponse(
            items=[self._map_record(r) for r in rows],
            centres=centres,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def delete_puc_record(self, current_user: User, record_id: uuid.UUID) -> None:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner",))
        org = ctx.org

        record = await self.repo.get_owned_record(org.id, record_id)
        if record is None:
            raise NotFoundException("PUC record not found.")

        if record.centre and (record.centre.puc_records_count or 0) > 0:
            record.centre.puc_records_count -= 1

        await self.session.delete(record)
        await self.session.commit()

    def _map_centre(
        self, centre: Centre, staff_count: int | None = None
    ) -> OwnerCentreDetailResponse:
        computed_staff = (
            staff_count
            if staff_count is not None
            else sum(1 for s in centre.staff_assignments if s.is_active)
        )
        return OwnerCentreDetailResponse(
            id=centre.id,
            code=centre.code,
            name=centre.name,
            district=centre.district,
            address=centre.address,
            phone=centre.phone,
            status=centre.status,
            staff_count=computed_staff,
            puc_records_count=centre.puc_records_count,
            created_at=centre.created_at,
        )

    async def list_centres(
        self,
        current_user: User,
        *,
        search: str | None = None,
        status: str | None = None,
    ) -> OwnerCentreListResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org

        rows, total_count, active_count, inactive_count = await self.repo.list_owned_centres(
            org.id,
            search=search,
            status=status,
        )
        if ctx.allowed_centre_ids is not None:
            rows = [c for c in rows if c.id in ctx.allowed_centre_ids]
            total_count = len(rows)
            active_count = sum(1 for c in rows if c.status == "Active")
            inactive_count = total_count - active_count
        return OwnerCentreListResponse(
            items=[self._map_centre(c) for c in rows],
            total_count=total_count,
            active_count=active_count,
            inactive_count=inactive_count,
        )

    async def create_centre(
        self,
        current_user: User,
        payload: OwnerCentreCreateRequest,
    ) -> OwnerCentreDetailResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner",))
        org = ctx.org

        sub = await self.repo.get_latest_subscription(org.id)
        now = utc_now()
        if (
            sub is None
            or sub.status not in ("Active", "Trial", "Expiring Soon")
            or sub.expires_at < now
        ):
            raise BusinessRuleException(
                message=(
                    "Cannot create a centre without an active subscription. "
                    "Please renew your subscription first."
                ),
                error_code="NO_ACTIVE_SUBSCRIPTION",
            )
        effective_max_centres = (
            sub.purchased_centres
            if (
                sub.plan
                and sub.plan.pricing_model == "Per-Centre"
                and sub.purchased_centres is not None
            )
            else (sub.plan.max_centres if sub.plan else 0)
        )
        if sub.plan and len(org.centres) >= effective_max_centres:
            raise BusinessRuleException(
                message=(
                    f"Centre limit ({effective_max_centres}) reached for your "
                    f"current plan ({sub.plan.name})."
                ),
                error_code="CENTRE_LIMIT_REACHED",
            )

        if payload.code and payload.code.strip():
            code = payload.code.strip().upper()
            existing = await self.repo.get_centre_by_code(code)
            if existing is not None:
                raise DuplicateRecordException(
                    message=f"Centre code '{code}' is already in use.",
                    error_code="CENTRE_CODE_CONFLICT",
                )
        else:
            seq = len(org.centres) + 1
            code = f"PUC-{str(seq).zfill(3)}"
            while await self.repo.get_centre_by_code(code) is not None:
                seq += 1
                code = f"PUC-{str(seq).zfill(3)}"

        centre = Centre(
            code=code,
            name=payload.name.strip(),
            organisation_id=org.id,
            district=payload.district.strip(),
            address=payload.address.strip(),
            phone=payload.phone.strip(),
            status="Active",
        )
        self.session.add(centre)
        await self.session.commit()
        await self.session.refresh(centre)
        return self._map_centre(centre, staff_count=0)

    async def update_centre(
        self,
        current_user: User,
        centre_id: uuid.UUID,
        payload: OwnerCentreUpdateRequest,
    ) -> OwnerCentreDetailResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org

        centre = await self.repo.get_owned_centre(org.id, centre_id)
        if centre is None:
            raise NotFoundException("Centre not found in your organisation.")
        self._ensure_centre_allowed(ctx, centre_id)

        centre.name = payload.name.strip()
        centre.district = payload.district.strip()
        centre.address = payload.address.strip()
        centre.phone = payload.phone.strip()
        await self.session.commit()
        await self.session.refresh(centre)
        rows, _, _, _ = await self.repo.list_owned_centres(org.id)
        refreshed = next((c for c in rows if c.id == centre.id), None)
        return self._map_centre(refreshed or centre, staff_count=0 if refreshed is None else None)

    async def update_centre_status(
        self,
        current_user: User,
        centre_id: uuid.UUID,
        payload: OwnerCentreStatusRequest,
    ) -> OwnerCentreDetailResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner",))
        org = ctx.org

        centre = await self.repo.get_owned_centre(org.id, centre_id)
        if centre is None:
            raise NotFoundException("Centre not found in your organisation.")

        centre.status = payload.status
        await self.session.commit()
        await self.session.refresh(centre)
        rows, _, _, _ = await self.repo.list_owned_centres(org.id)
        refreshed = next((c for c in rows if c.id == centre.id), None)
        return self._map_centre(refreshed or centre, staff_count=0 if refreshed is None else None)

    def _build_staff_members(
        self,
        owner_user: User,
        assignments: list[CentreStaff],
    ) -> list[OwnerStaffMemberResponse]:
        grouped: dict[uuid.UUID, list[CentreStaff]] = {}
        for row in assignments:
            if row.user is None:
                continue
            grouped.setdefault(row.user_id, []).append(row)

        members: list[OwnerStaffMemberResponse] = [
            OwnerStaffMemberResponse(
                id=owner_user.id,
                name=owner_user.name,
                phone=owner_user.phone,
                role="Owner",
                assigned_centres=[],
                all_centres=True,
                can_renew_insurance=True,
                status="Active" if owner_user.is_active else "Inactive",
                last_active_at=owner_user.last_login_at,
            )
        ]

        for uid, rows in grouped.items():
            if uid == owner_user.id:
                continue
            staff_user = rows[0].user
            if staff_user is None:
                continue
            any_assignment_active = any(r.is_active for r in rows)
            if staff_user.is_active and any_assignment_active:
                status_label = "Active"
            elif not staff_user.is_active and any_assignment_active:
                status_label = "Invited"
            else:
                status_label = "Inactive"

            centres_list = [
                OwnerStaffCentreBadge(id=r.centre.id, name=r.centre.name)
                for r in rows
                if r.centre is not None
            ]
            members.append(
                OwnerStaffMemberResponse(
                    id=staff_user.id,
                    name=staff_user.name,
                    phone=staff_user.phone,
                    role=rows[0].role,
                    assigned_centres=centres_list,
                    all_centres=False,
                    can_renew_insurance=rows[0].role == "Manager"
                    or any(bool(r.can_renew_insurance) for r in rows),
                    status=status_label,
                    last_active_at=staff_user.last_login_at,
                )
            )
        return members

    async def list_staff(
        self,
        current_user: User,
        *,
        search: str | None = None,
        role: str | None = None,
        centre_id: uuid.UUID | None = None,
        status: str | None = None,
    ) -> OwnerStaffListResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org
        if centre_id is not None:
            self._ensure_centre_allowed(ctx, centre_id)

        assignments = await self.repo.get_org_staff_assignments(org.id)
        if ctx.allowed_centre_ids is not None:
            assignments = [a for a in assignments if a.centre_id in ctx.allowed_centre_ids]
        all_members = self._build_staff_members(current_user, assignments)
        if ctx.role == "Manager":
            all_members = [m for m in all_members if m.role == "Operator"]

        total_count = len(all_members)
        active_count = sum(1 for m in all_members if m.status == "Active")
        invited_count = sum(1 for m in all_members if m.status == "Invited")
        inactive_count = sum(1 for m in all_members if m.status == "Inactive")

        filtered = all_members
        if status and status != "ALL":
            filtered = [m for m in filtered if m.status == status]
        if role and role != "ALL":
            filtered = [m for m in filtered if m.role == role]
        if centre_id is not None:
            filtered = [
                m
                for m in filtered
                if m.all_centres or any(c.id == centre_id for c in m.assigned_centres)
            ]
        if search and search.strip():
            term = search.strip().lower()
            filtered = [m for m in filtered if term in m.name.lower() or term in m.phone.lower()]

        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
                insurance_enabled=c.insurance_enabled,
            )
            for c in self._visible_centres(ctx)
        ]

        return OwnerStaffListResponse(
            items=filtered,
            centres=centres,
            total_count=total_count,
            active_count=active_count,
            invited_count=invited_count,
            inactive_count=inactive_count,
        )

    async def create_staff(
        self,
        current_user: User,
        payload: OwnerStaffCreateRequest,
    ) -> OwnerStaffMemberResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org
        if ctx.role == "Manager" and payload.role != "Operator":
            raise ForbiddenException(
                message="Managers can only create Operator accounts.",
                error_code="INSUFFICIENT_ROLE_PERMISSION",
            )

        owned_centre_ids = {c.id: c for c in org.centres}
        for cid in payload.centre_ids:
            if cid not in owned_centre_ids:
                raise NotFoundException("One or more selected centres do not belong to you.")
            self._ensure_centre_allowed(ctx, cid)

        clean_phone = payload.phone.strip()
        existing = await self.repo.get_user_by_phone(clean_phone)
        if existing is not None:
            raise DuplicateRecordException(
                message="A user with this mobile number already exists.",
                error_code="PHONE_ALREADY_EXISTS",
            )

        if not payload.invite and not payload.password:
            raise BusinessRuleException("Password is required when adding active staff.")

        raw_password = payload.password or secrets.token_urlsafe(24)
        staff_user = User(
            name=payload.name.strip(),
            phone=clean_phone,
            password_hash=hash_password(raw_password),
            is_superadmin=False,
            is_active=not payload.invite,
        )
        self.session.add(staff_user)
        await self.session.flush()

        for cid in dict.fromkeys(payload.centre_ids):
            self.session.add(
                CentreStaff(
                    centre_id=cid,
                    user_id=staff_user.id,
                    role=payload.role,
                    is_active=True,
                    can_renew_insurance=payload.role == "Manager" or payload.can_renew_insurance,
                )
            )
        await self.session.commit()

        return OwnerStaffMemberResponse(
            id=staff_user.id,
            name=staff_user.name,
            phone=staff_user.phone,
            role=payload.role,
            assigned_centres=[
                OwnerStaffCentreBadge(id=cid, name=owned_centre_ids[cid].name)
                for cid in dict.fromkeys(payload.centre_ids)
            ],
            all_centres=False,
            can_renew_insurance=payload.role == "Manager" or payload.can_renew_insurance,
            status="Invited" if payload.invite else "Active",
            last_active_at=None,
        )

    async def update_staff(
        self,
        current_user: User,
        staff_user_id: uuid.UUID,
        payload: OwnerStaffUpdateRequest,
    ) -> OwnerStaffMemberResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org
        if ctx.role == "Manager" and payload.role != "Operator":
            raise ForbiddenException(
                message="Managers can only assign Operator role.",
                error_code="INSUFFICIENT_ROLE_PERMISSION",
            )

        if staff_user_id == current_user.id:
            raise BusinessRuleException("Owner account cannot be modified from staff management.")

        owned_centre_ids = {c.id: c for c in org.centres}
        for cid in payload.centre_ids:
            if cid not in owned_centre_ids:
                raise NotFoundException("One or more selected centres do not belong to you.")
            self._ensure_centre_allowed(ctx, cid)

        assignments = await self.repo.get_org_staff_assignments(org.id)
        staff_rows = [r for r in assignments if r.user_id == staff_user_id]
        if not staff_rows or staff_rows[0].user is None:
            raise NotFoundException("Staff member not found in your organisation.")
        if ctx.role == "Manager":
            if any(r.role != "Operator" for r in staff_rows):
                raise ForbiddenException(
                    message="Managers can only manage Operator accounts.",
                    error_code="INSUFFICIENT_ROLE_PERMISSION",
                )
            if ctx.allowed_centre_ids is not None and not any(
                r.centre_id in ctx.allowed_centre_ids for r in staff_rows
            ):
                raise ForbiddenException(
                    message="You do not have access to manage this staff member.",
                    error_code="CENTRE_ACCESS_DENIED",
                )

        staff_user = staff_rows[0].user
        clean_phone = payload.phone.strip()
        if clean_phone != staff_user.phone:
            conflict = await self.repo.get_user_by_phone(clean_phone)
            if conflict is not None:
                raise DuplicateRecordException(
                    message="A user with this mobile number already exists.",
                    error_code="PHONE_ALREADY_EXISTS",
                )

        staff_user.name = payload.name.strip()
        staff_user.phone = clean_phone

        current_active_flag = any(r.is_active for r in staff_rows)
        for row in staff_rows:
            await self.session.delete(row)
        await self.session.flush()

        for cid in dict.fromkeys(payload.centre_ids):
            self.session.add(
                CentreStaff(
                    centre_id=cid,
                    user_id=staff_user.id,
                    role=payload.role,
                    is_active=current_active_flag,
                    can_renew_insurance=payload.role == "Manager" or payload.can_renew_insurance,
                )
            )
        await self.session.commit()

        status_label = (
            "Active"
            if staff_user.is_active and current_active_flag
            else ("Invited" if not staff_user.is_active and current_active_flag else "Inactive")
        )
        return OwnerStaffMemberResponse(
            id=staff_user.id,
            name=staff_user.name,
            phone=staff_user.phone,
            role=payload.role,
            assigned_centres=[
                OwnerStaffCentreBadge(id=cid, name=owned_centre_ids[cid].name)
                for cid in dict.fromkeys(payload.centre_ids)
            ],
            all_centres=False,
            can_renew_insurance=payload.role == "Manager" or payload.can_renew_insurance,
            status=status_label,
            last_active_at=staff_user.last_login_at,
        )

    async def update_staff_status(
        self,
        current_user: User,
        staff_user_id: uuid.UUID,
        payload: OwnerStaffStatusRequest,
    ) -> OwnerStaffMemberResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org

        if staff_user_id == current_user.id:
            raise BusinessRuleException("Owner account cannot be deactivated.")

        assignments = await self.repo.get_org_staff_assignments(org.id)
        staff_rows = [r for r in assignments if r.user_id == staff_user_id]
        if not staff_rows or staff_rows[0].user is None:
            raise NotFoundException("Staff member not found in your organisation.")
        if ctx.role == "Manager":
            if any(r.role != "Operator" for r in staff_rows):
                raise ForbiddenException(
                    message="Managers can only manage Operator accounts.",
                    error_code="INSUFFICIENT_ROLE_PERMISSION",
                )
            if ctx.allowed_centre_ids is not None and not any(
                r.centre_id in ctx.allowed_centre_ids for r in staff_rows
            ):
                raise ForbiddenException(
                    message="You do not have access to manage this staff member.",
                    error_code="CENTRE_ACCESS_DENIED",
                )

        staff_user = staff_rows[0].user
        if payload.status == "Active":
            staff_user.is_active = True
            for r in staff_rows:
                r.is_active = True
        else:
            staff_user.is_active = False
            for r in staff_rows:
                r.is_active = False

        await self.session.commit()
        return self._build_staff_members(current_user, staff_rows)[-1]

    # --- Co-Owners / Partners ---
    @staticmethod
    def _map_partner_item(row: OrganisationOwner) -> OwnerPartnerItem:
        assert row.user is not None
        return OwnerPartnerItem(
            user_id=row.user_id,
            name=row.user.name,
            phone=row.user.phone,
            email=row.user.email,
            is_primary=row.is_primary,
            is_active=row.is_active,
            created_at=row.created_at,
        )

    async def list_co_owners(self, current_user: User) -> OwnerPartnerListResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner",))
        rows = await self.repo.list_org_owners(ctx.org.id)
        items = [self._map_partner_item(r) for r in rows if r.user is not None]
        is_primary = any(r.user_id == current_user.id and r.is_primary for r in rows) or (
            ctx.org.owner_user_id == current_user.id
        )
        return OwnerPartnerListResponse(items=items, is_current_user_primary=is_primary)

    async def add_co_owner(
        self, current_user: User, payload: OwnerPartnerCreateRequest
    ) -> OwnerPartnerItem:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner",))
        org = ctx.org

        clean_phone = payload.phone.strip()
        if await self.repo.get_user_by_phone(clean_phone) is not None:
            raise DuplicateRecordException(
                message="A user with this mobile number already exists.",
                error_code="PHONE_ALREADY_EXISTS",
            )
        normalized_email = (
            payload.email.strip().lower() if payload.email and payload.email.strip() else None
        )
        if normalized_email:
            from app.modules.users.repository import UserRepository

            if await UserRepository(self.session).get_by_email(normalized_email) is not None:
                raise DuplicateRecordException(
                    message="A user with this email already exists.",
                    error_code="EMAIL_ALREADY_EXISTS",
                )

        new_user = User(
            name=payload.name.strip(),
            phone=clean_phone,
            email=normalized_email,
            password_hash=hash_password(payload.password),
            is_superadmin=False,
            is_active=org.status != "Suspended",
        )
        self.session.add(new_user)
        await self.session.flush()

        mapping = OrganisationOwner(
            organisation_id=org.id,
            user_id=new_user.id,
            is_primary=False,
            is_active=True,
        )
        self.session.add(mapping)
        await self.session.commit()
        refreshed = await self.repo.get_org_owner(org.id, new_user.id)
        assert refreshed is not None
        return self._map_partner_item(refreshed)

    async def update_co_owner(
        self,
        current_user: User,
        target_user_id: uuid.UUID,
        payload: OwnerPartnerUpdateRequest,
    ) -> OwnerPartnerItem:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner",))
        org = ctx.org
        rows = await self.repo.list_org_owners(org.id)
        is_caller_primary = any(r.user_id == current_user.id and r.is_primary for r in rows) or (
            org.owner_user_id == current_user.id
        )
        if not is_caller_primary:
            raise ForbiddenException(
                message="Only the primary owner can modify co-owner status or primary ownership.",
                error_code="INSUFFICIENT_ROLE_PERMISSION",
            )

        target = next((r for r in rows if r.user_id == target_user_id), None)
        if target is None or target.user is None:
            raise NotFoundException("Co-owner not found in your organisation.")

        if payload.is_primary is True:
            for r in rows:
                r.is_primary = r.user_id == target_user_id
            target.is_active = True
            target.user.is_active = org.status != "Suspended"
            org.owner_user_id = target.user_id
            org.owner_name = target.user.name
            org.owner_phone = target.user.phone

        if payload.is_active is not None:
            if not payload.is_active:
                if target.is_primary:
                    raise BusinessRuleException(
                        "Transfer primary ownership before deactivating the primary owner."
                    )
                if sum(1 for r in rows if r.user_id != target_user_id and r.is_active) == 0:
                    raise BusinessRuleException(
                        "An organisation must have at least one active owner."
                    )
            target.is_active = payload.is_active
            if not target.user.is_superadmin:
                target.user.is_active = payload.is_active and org.status != "Suspended"

        await self.session.commit()
        refreshed = await self.repo.get_org_owner(org.id, target_user_id)
        assert refreshed is not None
        return self._map_partner_item(refreshed)

    async def get_reports(
        self,
        current_user: User,
        *,
        centre_id: uuid.UUID | None = None,
        date_range: str | None = None,
        group_by: str = "Monthly",
    ) -> OwnerReportsResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org

        if centre_id is not None:
            owned_centre = await self.repo.get_owned_centre(org.id, centre_id)
            if owned_centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            self._ensure_centre_allowed(ctx, centre_id)

        effective_centre_id = centre_id
        if (
            effective_centre_id is None
            and ctx.allowed_centre_ids is not None
            and len(ctx.allowed_centre_ids) == 1
        ):
            effective_centre_id = next(iter(ctx.allowed_centre_ids))

        records = await self.repo.get_records_for_reports(
            org.id,
            centre_id=effective_centre_id,
            date_range=date_range,
        )
        if ctx.allowed_centre_ids is not None and centre_id is None:
            records = [r for r in records if r.centre_id in ctx.allowed_centre_ids]

        puc_tests = len(records)
        passed = sum(1 for r in records if r.status == "Passed")
        pass_rate_pct = round((passed / puc_tests) * 100, 1) if puc_tests > 0 else 0.0
        collections_total = round(sum(float(r.test_fee) for r in records), 2)
        expenses_total = 0.0
        net_cash_surplus = round(collections_total - expenses_total, 2)

        # Income & expense series
        buckets: dict[str, float] = {}
        for r in records:
            if group_by == "Weekly":
                label = f"W{r.tested_at.isocalendar().week}"
            else:
                label = r.tested_at.strftime("%b")
            buckets[label] = round(buckets.get(label, 0.0) + float(r.test_fee), 2)

        income_expense_series = [
            OwnerIncomeExpensePoint(label=lbl, income=val, expenses=0.0)
            for lbl, val in buckets.items()
        ]

        # Vehicle categories
        cat_counts: dict[str, int] = {
            "Two Wheelers": 0,
            "Cars": 0,
            "Three Wheelers": 0,
            "Other": 0,
        }
        for r in records:
            vt = r.vehicle_type.lower()
            if "two" in vt or "bike" in vt or "scooter" in vt:
                cat_counts["Two Wheelers"] += 1
            elif "car" in vt or "lmv" in vt:
                cat_counts["Cars"] += 1
            elif "three" in vt or "auto" in vt:
                cat_counts["Three Wheelers"] += 1
            else:
                cat_counts["Other"] += 1

        vehicle_categories = [
            OwnerVehicleCategorySlice(
                category=cat,
                count=cnt,
                percentage=round((cnt / puc_tests) * 100, 1) if puc_tests > 0 else 0.0,
            )
            for cat, cnt in cat_counts.items()
        ]

        # Centre-wise performance
        visible_centres = self._visible_centres(ctx)
        centres_to_show = (
            [c for c in visible_centres if c.id == centre_id]
            if centre_id is not None
            else visible_centres
        )
        centre_performance: list[OwnerCentrePerformanceRow] = []
        for c in centres_to_show:
            c_records = [r for r in records if r.centre_id == c.id]
            c_tests = len(c_records)
            c_passed = sum(1 for r in c_records if r.status == "Passed")
            c_pass_rate = round((c_passed / c_tests) * 100, 1) if c_tests > 0 else 0.0
            c_collections = round(sum(float(r.test_fee) for r in c_records), 2)
            centre_performance.append(
                OwnerCentrePerformanceRow(
                    centre_id=c.id,
                    centre_name=c.name,
                    tests=c_tests,
                    pass_rate_pct=c_pass_rate,
                    collections=c_collections,
                    expenses=0.0,
                    cash_surplus=c_collections,
                    renewal_rate_pct=0.0,
                )
            )

        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
            )
            for c in visible_centres
        ]

        return OwnerReportsResponse(
            centres=centres,
            puc_tests=puc_tests,
            pass_rate_pct=pass_rate_pct,
            collections_total=collections_total,
            expenses_total=expenses_total,
            net_cash_surplus=net_cash_surplus,
            renewal_conversion_pct=0.0,
            income_expense_series=income_expense_series,
            vehicle_categories=vehicle_categories,
            centre_performance=centre_performance,
        )

    async def get_finance_overview(
        self,
        current_user: User,
        *,
        centre_id: uuid.UUID | None = None,
        closing_date: date | None = None,
    ) -> OwnerFinanceOverviewResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org

        if centre_id is not None:
            owned_centre = await self.repo.get_owned_centre(org.id, centre_id)
            if owned_centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            self._ensure_centre_allowed(ctx, centre_id)

        effective_centre_id = centre_id
        if (
            effective_centre_id is None
            and ctx.allowed_centre_ids is not None
            and len(ctx.allowed_centre_ids) == 1
        ):
            effective_centre_id = next(iter(ctx.allowed_centre_ids))

        puc_records = await self.repo.get_records_for_reports(org.id, centre_id=effective_centre_id)
        manual_txs = await self.repo.list_finance_transactions(
            org.id, centre_id=effective_centre_id
        )
        if ctx.allowed_centre_ids is not None and centre_id is None:
            puc_records = [r for r in puc_records if r.centre_id in ctx.allowed_centre_ids]
            manual_txs = [t for t in manual_txs if t.centre_id in ctx.allowed_centre_ids]

        puc_income = sum(float(r.test_fee) for r in puc_records)
        manual_income = sum(float(t.amount) for t in manual_txs if t.tx_type == "Income")
        total_income = round(puc_income + manual_income, 2)
        total_expenses = round(
            sum(float(t.amount) for t in manual_txs if t.tx_type == "Expense"), 2
        )
        net_cash_surplus = round(total_income - total_expenses, 2)

        transactions: list[FinanceTransactionResponse] = [
            FinanceTransactionResponse(
                id=str(t.id),
                centre_id=t.centre_id,
                centre_name=t.centre.name if t.centre else "",
                tx_type=t.tx_type,
                category=t.category,
                description=t.description,
                payment_mode=t.payment_mode,
                amount=float(t.amount),
                occurred_at=t.occurred_at,
                notes=t.notes,
                is_auto_puc=False,
            )
            for t in manual_txs
        ]

        for r in reversed(puc_records[-50:]):
            if float(r.test_fee) <= 0:
                continue
            transactions.append(
                FinanceTransactionResponse(
                    id=f"puc-{r.id}",
                    centre_id=r.centre_id,
                    centre_name=r.centre.name if r.centre else "",
                    tx_type="Income",
                    category="PUC Test Fee",
                    description=f"{r.rc_number} ({r.customer_name})",
                    payment_mode="Cash",
                    amount=float(r.test_fee),
                    occurred_at=r.tested_at,
                    notes=r.notes,
                    is_auto_puc=True,
                )
            )
        transactions.sort(key=lambda item: item.occurred_at, reverse=True)

        visible_centres = self._visible_centres(ctx)
        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
            )
            for c in visible_centres
        ]

        target_date = closing_date or utc_now().date()
        target_centre = (
            next((c for c in visible_centres if c.id == centre_id), None)
            if centre_id is not None
            else (visible_centres[0] if visible_centres else None)
        )

        daily_closing_summary: DailyClosingSummary | None = None
        if target_centre is not None:
            existing = await self.repo.get_daily_closing(target_centre.id, target_date)
            if existing is not None:
                daily_closing_summary = DailyClosingSummary(
                    centre_id=target_centre.id,
                    centre_name=target_centre.name,
                    closing_date=existing.closing_date,
                    opening_balance=float(existing.opening_balance),
                    cash_collections=float(existing.cash_collections),
                    cash_expenses=float(existing.cash_expenses),
                    expected_closing=float(existing.expected_closing),
                    actual_closing=float(existing.actual_closing),
                    difference=float(existing.difference),
                    upi_collections=float(existing.upi_collections),
                    card_collections=float(existing.card_collections),
                    remarks=existing.remarks,
                    is_closed=existing.is_closed,
                    closed_at=existing.closed_at,
                )
            else:
                prev = await self.repo.get_previous_closing(target_centre.id, target_date)
                opening = float(prev.actual_closing) if prev is not None else 0.0
                totals = await self.repo.get_day_cash_totals(org.id, target_centre.id, target_date)
                expected = round(opening + totals["cash_collections"] - totals["cash_expenses"], 2)
                daily_closing_summary = DailyClosingSummary(
                    centre_id=target_centre.id,
                    centre_name=target_centre.name,
                    closing_date=target_date,
                    opening_balance=opening,
                    cash_collections=totals["cash_collections"],
                    cash_expenses=totals["cash_expenses"],
                    expected_closing=expected,
                    actual_closing=None,
                    difference=None,
                    upi_collections=totals["upi_collections"],
                    card_collections=totals["card_collections"],
                    remarks=None,
                    is_closed=False,
                    closed_at=None,
                )

        return OwnerFinanceOverviewResponse(
            centres=centres,
            total_income=total_income,
            total_expenses=total_expenses,
            net_cash_surplus=net_cash_surplus,
            transactions=transactions,
            daily_closing=daily_closing_summary,
        )

    async def create_finance_transaction(
        self,
        current_user: User,
        payload: FinanceTransactionCreateRequest,
    ) -> FinanceTransactionResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org

        centre = await self.repo.get_owned_centre(org.id, payload.centre_id)
        if centre is None:
            raise NotFoundException("Centre not found in your organisation.")
        self._ensure_centre_allowed(ctx, centre.id)

        tx = FinanceTransaction(
            organisation_id=org.id,
            centre_id=centre.id,
            tx_type=payload.tx_type,
            category=payload.category.strip(),
            description=payload.description.strip(),
            payment_mode=payload.payment_mode,
            amount=payload.amount,
            occurred_at=payload.occurred_at or utc_now(),
            notes=payload.notes.strip() if payload.notes else None,
        )
        self.session.add(tx)
        await self.session.commit()
        await self.session.refresh(tx)

        return FinanceTransactionResponse(
            id=str(tx.id),
            centre_id=centre.id,
            centre_name=centre.name,
            tx_type=tx.tx_type,
            category=tx.category,
            description=tx.description,
            payment_mode=tx.payment_mode,
            amount=float(tx.amount),
            occurred_at=tx.occurred_at,
            notes=tx.notes,
            is_auto_puc=False,
        )

    async def delete_finance_transaction(
        self,
        current_user: User,
        tx_id: uuid.UUID,
    ) -> None:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org

        tx = await self.repo.get_owned_finance_transaction(org.id, tx_id)
        if tx is None:
            raise NotFoundException("Transaction not found.")
        self._ensure_centre_allowed(ctx, tx.centre_id)
        await self.session.delete(tx)
        await self.session.commit()

    async def confirm_daily_closing(
        self,
        current_user: User,
        payload: DailyClosingConfirmRequest,
    ) -> DailyClosingSummary:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org

        centre = await self.repo.get_owned_centre(org.id, payload.centre_id)
        if centre is None:
            raise NotFoundException("Centre not found in your organisation.")
        self._ensure_centre_allowed(ctx, centre.id)

        totals = await self.repo.get_day_cash_totals(org.id, centre.id, payload.closing_date)
        cash_col = Decimal(str(totals["cash_collections"]))
        cash_exp = Decimal(str(totals["cash_expenses"]))
        upi_col = Decimal(str(totals["upi_collections"]))
        card_col = Decimal(str(totals["card_collections"]))
        expected = payload.opening_balance + cash_col - cash_exp
        difference = payload.actual_closing - expected
        now = utc_now()

        existing = await self.repo.get_daily_closing(centre.id, payload.closing_date)
        if existing is not None:
            existing.opening_balance = payload.opening_balance
            existing.cash_collections = cash_col
            existing.cash_expenses = cash_exp
            existing.expected_closing = expected
            existing.actual_closing = payload.actual_closing
            existing.difference = difference
            existing.upi_collections = upi_col
            existing.card_collections = card_col
            existing.remarks = payload.remarks.strip() if payload.remarks else None
            existing.is_closed = True
            existing.closed_at = now
            record = existing
        else:
            record = DailyClosing(
                organisation_id=org.id,
                centre_id=centre.id,
                closing_date=payload.closing_date,
                opening_balance=payload.opening_balance,
                cash_collections=cash_col,
                cash_expenses=cash_exp,
                expected_closing=expected,
                actual_closing=payload.actual_closing,
                difference=difference,
                upi_collections=upi_col,
                card_collections=card_col,
                remarks=payload.remarks.strip() if payload.remarks else None,
                is_closed=True,
                closed_at=now,
            )
            self.session.add(record)

        await self.session.commit()
        await self.session.refresh(record)

        return DailyClosingSummary(
            centre_id=centre.id,
            centre_name=centre.name,
            closing_date=record.closing_date,
            opening_balance=float(record.opening_balance),
            cash_collections=float(record.cash_collections),
            cash_expenses=float(record.cash_expenses),
            expected_closing=float(record.expected_closing),
            actual_closing=float(record.actual_closing),
            difference=float(record.difference),
            upi_collections=float(record.upi_collections),
            card_collections=float(record.card_collections),
            remarks=record.remarks,
            is_closed=record.is_closed,
            closed_at=record.closed_at,
        )

    def _map_bill(self, bill: BillRecord, centre_name: str | None = None) -> BillResponse:
        billed = float(bill.billed_amount)
        paid = float(bill.paid_amount)
        balance = round(max(0.0, billed - paid), 2)
        return BillResponse(
            id=bill.id,
            bill_number=bill.bill_number,
            centre_id=bill.centre_id,
            centre_name=centre_name or (bill.centre.name if bill.centre else ""),
            rc_number=bill.rc_number,
            customer_name=bill.customer_name,
            customer_phone=bill.customer_phone,
            payment_mode=bill.payment_mode,
            billed_amount=billed,
            paid_amount=paid,
            balance_amount=balance,
            status=bill.status,
            billed_at=bill.billed_at,
            notes=bill.notes,
        )

    async def list_bills(
        self,
        current_user: User,
        *,
        search: str | None = None,
        centre_id: uuid.UUID | None = None,
        status: str | None = None,
        payment_mode: str | None = None,
        date_range: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> BillListResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org

        if centre_id is not None:
            owned_centre = await self.repo.get_owned_centre(org.id, centre_id)
            if owned_centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            self._ensure_centre_allowed(ctx, centre_id)

        res = await self.repo.list_bills(
            org.id,
            search=search,
            centre_id=centre_id,
            status=status,
            payment_mode=payment_mode,
            date_range=date_range,
            page=page,
            page_size=page_size,
        )
        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
                insurance_enabled=c.insurance_enabled,
            )
            for c in self._visible_centres(ctx)
        ]
        total = res["total"]
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

        return BillListResponse(
            items=[self._map_bill(b) for b in res["rows"]],
            centres=centres,
            total_billed=res["total_billed"],
            total_collected=res["total_collected"],
            total_outstanding=res["total_outstanding"],
            all_count=res["all_count"],
            paid_count=res["paid_count"],
            partial_count=res["partial_count"],
            unpaid_count=res["unpaid_count"],
            voided_count=res["voided_count"],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def create_bill(
        self,
        current_user: User,
        payload: BillCreateRequest,
    ) -> BillResponse:
        org = await self.repo.get_owned_organisation(current_user.id)
        if org is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )

        centre = await self.repo.get_owned_centre(org.id, payload.centre_id)
        if centre is None:
            raise NotFoundException("Centre not found in your organisation.")

        paid = min(payload.paid_amount, payload.billed_amount)
        if paid >= payload.billed_amount:
            bill_status = "Paid"
        elif paid > Decimal("0.00"):
            bill_status = "Partial"
        else:
            bill_status = "Unpaid"

        bill_number = await self.repo.get_next_bill_number()
        bill = BillRecord(
            organisation_id=org.id,
            centre_id=centre.id,
            bill_number=bill_number,
            rc_number=payload.rc_number.strip().upper(),
            customer_name=payload.customer_name.strip(),
            customer_phone=payload.customer_phone.strip() if payload.customer_phone else None,
            payment_mode=payload.payment_mode,
            billed_amount=payload.billed_amount,
            paid_amount=paid,
            status=bill_status,
            billed_at=utc_now(),
            notes=payload.notes.strip() if payload.notes else None,
        )
        self.session.add(bill)
        await self.session.commit()
        await self.session.refresh(bill)
        return self._map_bill(bill, centre_name=centre.name)

    async def collect_bill(
        self,
        current_user: User,
        bill_id: uuid.UUID,
        payload: BillCollectRequest,
    ) -> BillResponse:
        org = await self.repo.get_owned_organisation(current_user.id)
        if org is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )

        bill = await self.repo.get_owned_bill(org.id, bill_id)
        if bill is None:
            raise NotFoundException("Bill not found.")
        if bill.status == "Voided":
            raise BusinessRuleException("Cannot collect payment on a voided bill.")

        new_paid = min(bill.billed_amount, bill.paid_amount + payload.amount)
        bill.paid_amount = new_paid
        bill.payment_mode = payload.payment_mode
        bill.status = "Paid" if new_paid >= bill.billed_amount else "Partial"

        await self.session.commit()
        await self.session.refresh(bill)
        return self._map_bill(bill)

    async def void_bill(
        self,
        current_user: User,
        bill_id: uuid.UUID,
    ) -> BillResponse:
        org = await self.repo.get_owned_organisation(current_user.id)
        if org is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )

        bill = await self.repo.get_owned_bill(org.id, bill_id)
        if bill is None:
            raise NotFoundException("Bill not found.")

        bill.status = "Voided"
        await self.session.commit()
        await self.session.refresh(bill)
        return self._map_bill(bill)

    def _map_customer(
        self,
        customer: CustomerProfile,
        puc_records: list[PucRecord] | None = None,
        centre_name: str | None = None,
    ) -> CustomerResponse:
        manual_rcs = [
            rc.strip().upper() for rc in (customer.linked_rc_numbers or "").split(",") if rc.strip()
        ]
        puc_rcs = [p.rc_number.strip().upper() for p in (puc_records or []) if p.rc_number]
        unique_rcs = list(dict.fromkeys([*manual_rcs, *puc_rcs]))
        last_puc = puc_records[0].tested_at if puc_records else None

        return CustomerResponse(
            id=customer.id,
            centre_id=customer.centre_id,
            centre_name=centre_name or (customer.centre.name if customer.centre else None),
            name=customer.name,
            phone=customer.phone,
            location=customer.location,
            customer_type=customer.customer_type,
            reminder_consent=customer.reminder_consent,
            linked_vehicles_count=len(unique_rcs),
            primary_rc=unique_rcs[0] if unique_rcs else None,
            linked_rc_numbers=", ".join(unique_rcs) if unique_rcs else None,
            last_puc_test_at=last_puc,
            notes=customer.notes,
        )

    async def list_customers(
        self,
        current_user: User,
        *,
        search: str | None = None,
        customer_type: str | None = None,
        centre_id: uuid.UUID | None = None,
        consent: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> CustomerListResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org

        if centre_id is not None:
            owned_centre = await self.repo.get_owned_centre(org.id, centre_id)
            if owned_centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            self._ensure_centre_allowed(ctx, centre_id)

        res = await self.repo.list_customers(
            org.id,
            search=search,
            customer_type=customer_type,
            centre_id=centre_id,
            consent=consent,
            page=page,
            page_size=page_size,
        )
        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
                insurance_enabled=c.insurance_enabled,
            )
            for c in self._visible_centres(ctx)
        ]
        total = res["total"]
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

        return CustomerListResponse(
            items=[self._map_customer(c, res["puc_by_phone"].get(c.phone)) for c in res["rows"]],
            centres=centres,
            all_count=res["all_count"],
            individual_count=res["individual_count"],
            business_count=res["business_count"],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def create_customer(
        self,
        current_user: User,
        payload: CustomerCreateRequest,
    ) -> CustomerResponse:
        org = await self.repo.get_owned_organisation(current_user.id)
        if org is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )

        existing_customer = await self.repo.get_owned_customer_by_phone(
            org.id, payload.phone.strip()
        )
        if existing_customer is not None:
            raise DuplicateRecordException("A customer with this phone number already exists.")

        centre_name: str | None = None
        if payload.centre_id is not None:
            centre = await self.repo.get_owned_centre(org.id, payload.centre_id)
            if centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            centre_name = centre.name

        customer = CustomerProfile(
            organisation_id=org.id,
            centre_id=payload.centre_id,
            name=payload.name.strip(),
            phone=payload.phone.strip(),
            location=payload.location.strip() if payload.location else None,
            customer_type=payload.customer_type,
            reminder_consent=payload.reminder_consent,
            linked_rc_numbers=(
                payload.linked_rc_numbers.strip().upper() if payload.linked_rc_numbers else None
            ),
            notes=payload.notes.strip() if payload.notes else None,
        )
        self.session.add(customer)
        await self.session.commit()
        await self.session.refresh(customer)
        return self._map_customer(customer, centre_name=centre_name)

    async def update_customer(
        self,
        current_user: User,
        customer_id: uuid.UUID,
        payload: CustomerUpdateRequest,
    ) -> CustomerResponse:
        org = await self.repo.get_owned_organisation(current_user.id)
        if org is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )

        customer = await self.repo.get_owned_customer(org.id, customer_id)
        if customer is None:
            raise NotFoundException("Customer not found.")

        centre_name: str | None = None
        if payload.centre_id is not None:
            centre = await self.repo.get_owned_centre(org.id, payload.centre_id)
            if centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            centre_name = centre.name

        customer.centre_id = payload.centre_id
        customer.name = payload.name.strip()
        customer.phone = payload.phone.strip()
        customer.location = payload.location.strip() if payload.location else None
        customer.customer_type = payload.customer_type
        customer.reminder_consent = payload.reminder_consent
        customer.linked_rc_numbers = (
            payload.linked_rc_numbers.strip().upper() if payload.linked_rc_numbers else None
        )
        customer.notes = payload.notes.strip() if payload.notes else None

        await self.session.commit()
        await self.session.refresh(customer)
        return self._map_customer(customer, centre_name=centre_name)

    async def list_renewals(
        self,
        current_user: User,
        *,
        bucket: str = "due_today",
        search: str | None = None,
        centre_id: uuid.UUID | None = None,
        vehicle_type: str | None = None,
        followup_status: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> RenewalListResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org

        if centre_id is not None:
            owned_centre = await self.repo.get_owned_centre(org.id, centre_id)
            if owned_centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            self._ensure_centre_allowed(ctx, centre_id)

        res = await self.repo.list_renewals(
            org.id,
            bucket=bucket,
            search=search,
            centre_id=centre_id,
            vehicle_type=vehicle_type,
            followup_status=followup_status,
            page=page,
            page_size=page_size,
        )
        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
                insurance_enabled=c.insurance_enabled,
            )
            for c in self._visible_centres(ctx)
        ]
        total = res["total"]
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

        return RenewalListResponse(
            items=[
                RenewalItemResponse(
                    id=r.id,
                    centre_id=r.centre_id,
                    centre_name=r.centre.name if r.centre else "",
                    rc_number=r.rc_number,
                    customer_name=r.customer_name,
                    customer_phone=r.customer_phone,
                    vehicle_type=r.vehicle_type,
                    expiry_date=r.valid_until,
                    followup_status=r.followup_status,
                    notes=r.notes,
                    next_followup_at=r.next_followup_at,
                )
                for r in res["rows"]
            ],
            centres=centres,
            due_today_count=res["due_today_count"],
            next_7_days_count=res["next_7_days_count"],
            next_30_days_count=res["next_30_days_count"],
            expired_count=res["expired_count"],
            renewed_count=res["renewed_count"],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def update_renewal_followup(
        self,
        current_user: User,
        record_id: uuid.UUID,
        payload: RenewalFollowupUpdateRequest,
    ) -> RenewalItemResponse:
        org = await self.repo.get_owned_organisation(current_user.id)
        if org is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )

        record = await self.repo.get_owned_record(org.id, record_id)
        if record is None:
            raise NotFoundException("PUC record not found.")

        if payload.followup_status is not None:
            record.followup_status = payload.followup_status
        if payload.notes is not None:
            record.notes = payload.notes.strip() or None
        if payload.next_followup_at is not None:
            record.next_followup_at = payload.next_followup_at
        await self.session.commit()
        await self.session.refresh(record)
        return RenewalItemResponse(
            id=record.id,
            centre_id=record.centre_id,
            centre_name=record.centre.name if record.centre else "",
            rc_number=record.rc_number,
            customer_name=record.customer_name,
            customer_phone=record.customer_phone,
            vehicle_type=record.vehicle_type,
            expiry_date=record.valid_until,
            followup_status=record.followup_status,
            notes=record.notes,
            next_followup_at=record.next_followup_at,
        )

    async def get_subscription_status(
        self,
        current_user: User,
    ) -> OwnerSubscriptionStatusResponse:
        org, is_owner = await self.repo.get_user_organisation(current_user.id)
        admin_user = await self.repo.get_superadmin_contact()
        admin_contact = AdminContactInfo(
            name=admin_user.name if admin_user else "Platform Admin",
            phone=admin_user.phone if admin_user else "Contact Support",
            email=admin_user.email if admin_user else None,
        )

        if org is None:
            return OwnerSubscriptionStatusResponse(
                has_active_subscription=False,
                status="None",
                is_owner=False,
                admin_contact=admin_contact,
            )

        sub = await self.repo.get_latest_subscription(org.id)
        centres_count = len(org.centres)
        now = utc_now()
        if is_owner:
            insurance_enabled = any(c.insurance_enabled for c in org.centres)
        else:
            _, assigned_ids = await self.repo.get_desk_access_for_user(current_user)
            assigned_set = set(assigned_ids)
            insurance_enabled = any(
                c.insurance_enabled for c in org.centres if c.id in assigned_set
            )

        if sub is None:
            return OwnerSubscriptionStatusResponse(
                organisation_id=org.id,
                organisation_name=org.name,
                has_active_subscription=False,
                status="None",
                centres_count=centres_count,
                is_owner=is_owner,
                insurance_enabled=insurance_enabled,
                admin_contact=admin_contact,
            )

        is_expired = sub.expires_at < now
        has_active = sub.status in {"Active", "Trial", "Expiring Soon"} and not is_expired
        days_remaining = max(0, (sub.expires_at.date() - now.date()).days) if not is_expired else 0
        is_expiring_soon = has_active and days_remaining <= 7

        plan = sub.plan
        pricing_model = plan.pricing_model if plan else "Flat"
        monthly_price = float(plan.monthly_price or 0) if plan else 0.0
        yearly_price = float(plan.yearly_price or 0) if plan else 0.0
        multiplier = (
            max(1, sub.purchased_centres or centres_count) if pricing_model == "Per-Centre" else 1
        )

        effective_status = "Expired" if is_expired else sub.status
        if is_expiring_soon and effective_status == "Active":
            effective_status = "Expiring Soon"

        return OwnerSubscriptionStatusResponse(
            organisation_id=org.id,
            organisation_name=org.name,
            has_active_subscription=has_active,
            is_expiring_soon=is_expiring_soon,
            days_remaining=days_remaining,
            status=effective_status,
            plan_name=plan.name if plan else None,
            pricing_model=pricing_model,
            monthly_price=monthly_price,
            yearly_price=yearly_price,
            centres_count=centres_count,
            calculated_monthly_amount=round(monthly_price * multiplier, 2),
            calculated_yearly_amount=round(yearly_price * multiplier, 2),
            billing_cycle=sub.billing_cycle,
            expires_at=sub.expires_at,
            is_owner=is_owner,
            insurance_enabled=insurance_enabled,
            admin_contact=admin_contact,
        )

    async def get_settings_bundle(self, current_user: User) -> OwnerSettingsBundleResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org

        saved = await self.repo.list_owner_settings(org.id)
        sub = await self.repo.get_latest_subscription(org.id)
        assignments = await self.repo.get_org_staff_assignments(org.id)
        unique_staff = {a.user_id for a in assignments}

        sub_info: OwnerSubscriptionInfo | None = None
        if sub is not None and sub.plan is not None:
            sub_info = OwnerSubscriptionInfo(
                plan_name=sub.plan.name,
                status=sub.status,
                billing_cycle=sub.billing_cycle,
                expires_at=sub.expires_at,
                centres_used=len(org.centres),
                centres_limit=(
                    sub.purchased_centres
                    if sub.plan.pricing_model == "Per-Centre" and sub.purchased_centres is not None
                    else sub.plan.max_centres
                ),
                staff_used=len(unique_staff) + 1,
                staff_limit=(
                    sub.plan.max_staff * max(1, sub.purchased_centres or len(org.centres))
                    if sub.plan.pricing_model == "Per-Centre"
                    else sub.plan.max_staff
                ),
            )

        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
                insurance_enabled=c.insurance_enabled,
            )
            for c in self._visible_centres(ctx)
        ]

        return OwnerSettingsBundleResponse(
            organisation_name=org.name,
            centres=centres,
            sections=[
                OwnerSettingSectionResponse(section_key=s.section_key, data=s.data) for s in saved
            ],
            subscription=sub_info,
        )

    async def save_setting(
        self,
        current_user: User,
        section_key: str,
        payload: OwnerSettingSaveRequest,
    ) -> OwnerSettingSectionResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner",))
        org = ctx.org

        allowed_sections = {
            "business-profile",
            "service-rates",
            "renewal-reminders",
            "expense-categories",
            "payment-methods",
            "account-security",
            "subscription",
            "data-export",
        }
        if section_key not in allowed_sections:
            raise BusinessRuleException(f"Invalid settings section: {section_key}")

        if section_key == "business-profile":
            business_name = str(payload.data.get("businessName") or "").strip()
            if business_name:
                org.name = business_name[:150]
        record = await self.repo.upsert_owner_setting(org.id, section_key, payload.data)
        await self.session.commit()
        await self.session.refresh(record)
        return OwnerSettingSectionResponse(section_key=record.section_key, data=record.data)

    async def upload_business_logo(
        self,
        current_user: User,
        file: UploadFile,
    ) -> OwnerLogoUploadResponse:
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner",))
        org = ctx.org

        allowed_types = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/webp": ".webp",
            "image/svg+xml": ".svg",
        }
        content_type = (file.content_type or "").lower()
        ext = allowed_types.get(content_type)
        if ext is None:
            raise BusinessRuleException(
                message="Only PNG, JPG, WEBP, or SVG logo images are supported.",
                error_code="INVALID_LOGO_TYPE",
            )

        raw_bytes = await file.read()
        if not raw_bytes:
            raise BusinessRuleException(
                message="Uploaded logo file is empty.",
                error_code="EMPTY_LOGO_FILE",
            )
        if len(raw_bytes) > 2 * 1024 * 1024:
            raise BusinessRuleException(
                message="Logo image must be 2 MB or smaller.",
                error_code="LOGO_TOO_LARGE",
            )

        logos_dir = Path(__file__).resolve().parents[3] / "uploads" / "logos"
        logos_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{org.id}_{uuid.uuid4().hex[:12]}{ext}"
        (logos_dir / filename).write_bytes(raw_bytes)

        logo_url = f"/api/v1/owner/uploads/logos/{filename}"

        # Persist logoUrl into business-profile settings so it survives page reloads immediately.
        existing = await self.repo.list_owner_settings(org.id)
        current_data: dict = {}
        for section in existing:
            if section.section_key == "business-profile":
                current_data = dict(section.data)
                break
        current_data["logoUrl"] = logo_url
        await self.repo.upsert_owner_setting(org.id, "business-profile", current_data)
        await self.session.commit()

        return OwnerLogoUploadResponse(logo_url=logo_url)

    async def lookup_pincode(self, pincode: str) -> PincodeLookupResponse:
        clean_pin = pincode.strip()
        if len(clean_pin) != 6 or not clean_pin.isdigit():
            raise BusinessRuleException(
                message="Enter a valid 6-digit PIN code.",
                error_code="INVALID_PINCODE",
            )

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(f"https://api.postalpincode.in/pincode/{clean_pin}")
                resp.raise_for_status()
                payload = resp.json()
        except httpx.HTTPError as exc:
            raise BusinessRuleException(
                message="Unable to reach India Post PIN code service right now.",
                error_code="PINCODE_SERVICE_UNAVAILABLE",
            ) from exc

        if not isinstance(payload, list) or not payload:
            raise NotFoundException(
                message="No address details found for this PIN code.",
                error_code="PINCODE_NOT_FOUND",
            )

        first = payload[0]
        if first.get("Status") != "Success" or not first.get("PostOffice"):
            raise NotFoundException(
                message="No post office found for this PIN code.",
                error_code="PINCODE_NOT_FOUND",
            )

        offices: list[PincodePostOfficeItem] = []
        for po in first["PostOffice"]:
            name = str(po.get("Name") or "").strip()
            district = str(po.get("District") or "").strip()
            state = str(po.get("State") or "").strip()
            block_raw = str(po.get("Block") or "").strip()
            block = None if block_raw in {"", "NA"} else block_raw
            if name and district and state:
                offices.append(
                    PincodePostOfficeItem(
                        name=name,
                        block=block,
                        district=district,
                        state=state,
                    )
                )

        if not offices:
            raise NotFoundException(
                message="No post office found for this PIN code.",
                error_code="PINCODE_NOT_FOUND",
            )

        return PincodeLookupResponse(
            pincode=clean_pin,
            city=offices[0].district,
            state=offices[0].state,
            post_offices=offices,
        )

    async def update_owner_profile(
        self,
        current_user: User,
        payload: OwnerProfileUpdateRequest,
    ) -> dict[str, str | None]:
        clean_phone = payload.phone.strip()
        if clean_phone != current_user.phone:
            conflict = await self.repo.get_user_by_phone(clean_phone)
            if conflict is not None:
                raise DuplicateRecordException(
                    message="Phone number is already registered to another user.",
                    error_code="PHONE_ALREADY_EXISTS",
                )
        current_user.name = payload.name.strip()
        current_user.phone = clean_phone
        current_user.email = payload.email.strip() if payload.email else None
        await self.session.commit()
        return {
            "name": current_user.name,
            "phone": current_user.phone,
            "email": current_user.email,
        }

    async def lookup_by_phone(
        self,
        current_user: User,
        phone: str,
    ) -> PucPhoneLookupResponse:
        org = await self.repo.get_owned_organisation(current_user.id)
        if org is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )

        digits = "".join(ch for ch in phone if ch.isdigit())
        if len(digits) < 10:
            return PucPhoneLookupResponse(found=False, vehicles=[])

        last10 = digits[-10:]
        customer, records = await self.repo.lookup_puc_history_by_phone(org.id, last10)
        if customer is None and not records:
            return PucPhoneLookupResponse(found=False, vehicles=[])

        customer_name = (
            customer.name if customer else (records[0].customer_name if records else None)
        )
        customer_phone = (
            customer.phone if customer else (records[0].customer_phone if records else None)
        )

        vehicles_by_rc: dict[str, PucLinkedVehicleOption] = {}
        for rec in records:
            rc = rec.rc_number.strip().upper()
            if rc not in vehicles_by_rc:
                vehicles_by_rc[rc] = PucLinkedVehicleOption(
                    rc_number=rc,
                    vehicle_type=rec.vehicle_type,
                    bs_norm=rec.bs_norm,
                    fuel_type=rec.fuel_type,
                    centre_id=rec.centre_id,
                    test_fee=float(rec.test_fee),
                )

        if customer and customer.linked_rc_numbers:
            for raw_rc in customer.linked_rc_numbers.split(","):
                rc = raw_rc.strip().upper()
                if rc and rc not in vehicles_by_rc:
                    vehicles_by_rc[rc] = PucLinkedVehicleOption(
                        rc_number=rc,
                        vehicle_type="Car / LMV",
                        bs_norm="BS VI",
                        fuel_type="Petrol",
                        centre_id=customer.centre_id,
                        test_fee=150.0,
                    )

        return PucPhoneLookupResponse(
            found=True,
            customer_name=customer_name,
            customer_phone=customer_phone,
            vehicles=list(vehicles_by_rc.values()),
        )

    async def extract_puc_ocr(
        self,
        current_user: User,
        *,
        filename: str,
        content: bytes,
    ) -> PucOcrExtractResponse:
        org = await self.repo.get_owned_organisation(current_user.id)
        if org is None:
            raise ForbiddenException(
                message="No organisation is assigned to this account.",
                error_code="NO_OWNED_ORGANISATION",
            )

        if not content:
            raise BusinessRuleException("Uploaded certificate file is empty.")
        if len(content) > 10 * 1024 * 1024:
            raise BusinessRuleException("Certificate file size must be 10 MB or less.")

        raw_text = await asyncio.to_thread(extract_text_from_certificate, filename, content)
        parsed = parse_puc_certificate_text(raw_text)
        return PucOcrExtractResponse(**parsed)

    def _map_enquiry(
        self,
        enq: InsuranceEnquiry,
        centre_name: str | None = None,
        *,
        linked_phones: set[str] | None = None,
        linked_rcs: set[str] | None = None,
    ) -> InsuranceEnquiryResponse:
        ref_now = utc_now()
        closed_statuses = {"Converted", "Closed", "Lost"}
        is_overdue = bool(
            enq.status not in closed_statuses
            and enq.followup_at is not None
            and enq.followup_at < ref_now
        )
        raw_activities = enq.activities if isinstance(enq.activities, list) else []
        raw_quotations = enq.quotations if isinstance(enq.quotations, list) else []
        return InsuranceEnquiryResponse(
            id=enq.id,
            code=enq.code,
            centre_id=enq.centre_id,
            centre_name=centre_name or (enq.centre.name if enq.centre else ""),
            customer_name=enq.customer_name,
            customer_phone=enq.customer_phone,
            rc_number=enq.rc_number,
            enquiry_type=enq.enquiry_type,
            source=enq.source,
            vehicle_type=enq.vehicle_type,
            fuel_type=enq.fuel_type,
            assigned_to=enq.assigned_to,
            followup_at=enq.followup_at,
            status=enq.status,
            lost_reason=enq.lost_reason,
            is_overdue=is_overdue,
            notes=enq.notes,
            has_linked_customer=bool(linked_phones and enq.customer_phone in linked_phones),
            has_linked_vehicle=bool(linked_rcs and enq.rc_number.upper() in linked_rcs),
            activities=[InsuranceActivityItem.model_validate(a) for a in raw_activities],
            quotations=[InsuranceQuotationItem.model_validate(q) for q in raw_quotations],
            created_at=enq.created_at,
        )

    def _compute_policy_status(self, pol: InsurancePolicy) -> str:
        if pol.status == "Cancelled":
            return "Cancelled"
        today = utc_now().date()
        in_30 = today + timedelta(days=30)
        od_exp = pol.od_expiry_date
        tp_exp = pol.tp_expiry_date or pol.expiry_date

        if tp_exp < today and (od_exp is None or od_exp < today):
            return "Expired"
        if od_exp is not None and od_exp < today:
            return "OD Expired"
        if (od_exp is not None and today <= od_exp <= in_30) or (today <= tp_exp <= in_30):
            return "Expiring Soon"
        return "Active"

    def _map_policy(
        self,
        pol: InsurancePolicy,
        centre_name: str | None = None,
        *,
        hide_commission: bool = False,
    ) -> InsurancePolicyResponse:
        return InsurancePolicyResponse(
            id=pol.id,
            centre_id=pol.centre_id,
            centre_name=centre_name or (pol.centre.name if pol.centre else ""),
            customer_name=pol.customer_name,
            customer_phone=pol.customer_phone,
            rc_number=pol.rc_number,
            insurer=pol.insurer,
            policy_number=pol.policy_number,
            policy_type=pol.policy_type,
            premium_amount=float(pol.premium_amount),
            commission_pct=0.0 if hide_commission else float(pol.commission_pct),
            commission_amount=0.0 if hide_commission else float(pol.commission_amount),
            expiry_date=pol.expiry_date,
            od_expiry_date=pol.od_expiry_date,
            tp_expiry_date=pol.tp_expiry_date,
            document_url=pol.document_url,
            document_name=pol.document_name,
            status=self._compute_policy_status(pol),
            notes=pol.notes,
        )

    async def get_insurance_overview(
        self,
        current_user: User,
        *,
        centre_id: uuid.UUID | None = None,
    ) -> InsuranceOverviewResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org

        if centre_id is not None:
            owned_centre = await self.repo.get_owned_centre(org.id, centre_id)
            if owned_centre is None:
                raise NotFoundException("Centre not found in your organisation.")
            self._ensure_centre_allowed(ctx, centre_id)
        enabled_insurance_ids = self._ensure_insurance_enabled(ctx, centre_id)

        effective_centre_id = centre_id
        if effective_centre_id is None and len(enabled_insurance_ids) == 1:
            effective_centre_id = next(iter(enabled_insurance_ids))

        enquiries = await self.repo.list_insurance_enquiries(org.id, centre_id=effective_centre_id)
        policies = await self.repo.list_insurance_policies(org.id, centre_id=effective_centre_id)
        if centre_id is None:
            enquiries = [e for e in enquiries if e.centre_id in enabled_insurance_ids]
            policies = [p for p in policies if p.centre_id in enabled_insurance_ids]

        if ctx.role == "Operator":
            target_name = current_user.name.strip().lower()

            def _is_operator_enquiry(enq: InsuranceEnquiry) -> bool:
                if enq.assigned_to and enq.assigned_to.strip().lower() == target_name:
                    return True
                raw_acts = enq.activities if isinstance(enq.activities, list) else []
                return any(
                    isinstance(act, dict)
                    and str(act.get("message", "")).startswith("Enquiry created")
                    and str(act.get("actor", "")).strip().lower() == target_name
                    for act in raw_acts
                )

            enquiries = [e for e in enquiries if _is_operator_enquiry(e)]
            if not ctx.can_renew_insurance:
                assigned_rcs = {
                    e.rc_number.upper()
                    for e in enquiries
                    if e.assigned_to and e.assigned_to.strip().lower() == target_name
                }
                policies = [p for p in policies if p.rc_number.upper() in assigned_rcs]
            staff_names = [current_user.name]
        else:
            assignments = await self.repo.get_org_staff_assignments(org.id)
            staff_names = sorted(
                {current_user.name, *(a.user.name for a in assignments if a.user is not None)}
            )

        cust_bundle = await self.repo.list_customers(org.id, page=1, page_size=500)
        linked_phones = {c.phone for c in cust_bundle["rows"]}
        linked_rcs = {
            pr.rc_number.upper() for prs in cust_bundle["puc_by_phone"].values() for pr in prs
        }

        now = utc_now()
        today_date = now.date()
        week_ago = now - timedelta(days=7)
        in_30_days = today_date + timedelta(days=30)

        is_operator = ctx.role == "Operator"
        mapped_enquiries = [
            self._map_enquiry(e, linked_phones=linked_phones, linked_rcs=linked_rcs)
            for e in enquiries
        ]
        mapped_policies = [
            self._map_policy(p, hide_commission=is_operator and not ctx.can_renew_insurance)
            for p in policies
        ]

        open_statuses = {"New", "Contacted", "Quote Shared", "Follow-up", "Open"}
        open_enquiries = [e for e in mapped_enquiries if e.status in open_statuses]
        new_this_week = sum(1 for e in enquiries if e.created_at >= week_ago)
        followups_today = [
            e
            for e in open_enquiries
            if e.followup_at is not None and e.followup_at.date() <= today_date
        ]
        overdue_count = sum(1 for e in open_enquiries if e.is_overdue)

        active_policies = [
            p for p in mapped_policies if p.status in {"Active", "Expiring Soon", "OD Expired"}
        ]
        upcoming_renewals = [
            p for p in active_policies if today_date <= p.expiry_date <= in_30_days
        ]

        # Monthly conversion series
        buckets: dict[str, dict[str, int]] = {}
        for e in sorted(enquiries, key=lambda x: x.created_at):
            m_lbl = e.created_at.strftime("%b")
            b = buckets.setdefault(m_lbl, {"enquiries": 0, "converted": 0})
            b["enquiries"] += 1
            if e.status == "Converted":
                b["converted"] += 1

        conversion_series = [
            InsuranceConversionPoint(
                month=m,
                enquiries=vals["enquiries"],
                converted=vals["converted"],
            )
            for m, vals in buckets.items()
        ]

        centres = [
            OwnerCentreOption(
                id=c.id,
                code=c.code,
                name=c.name,
                district=c.district,
                status=c.status,
                insurance_enabled=c.insurance_enabled,
            )
            for c in self._visible_centres(ctx)
            if c.insurance_enabled
        ]

        total_commission_earned = 0.0
        alerts: list[InsuranceAlertItem] = []
        daily_summary: InsuranceDailySummary | None = None
        lost_reason_breakdown: list[InsuranceLostReasonPoint] = []

        if not is_operator:
            total_commission_earned = round(sum(p.commission_amount for p in mapped_policies), 2)

            # Overdue alerts per staff
            overdue_by_staff: dict[str, int] = {}
            for e in open_enquiries:
                if e.is_overdue:
                    key = e.assigned_to or "Unassigned"
                    overdue_by_staff[key] = overdue_by_staff.get(key, 0) + 1
            for sname, cnt in sorted(overdue_by_staff.items(), key=lambda x: -x[1])[:3]:
                alerts.append(
                    InsuranceAlertItem(
                        id=f"overdue-{sname}",
                        severity="critical",
                        title=f"{cnt} overdue follow-up{'s' if cnt != 1 else ''} ({sname})",
                        detail="Follow-up deadline passed without closure. Review or reassign.",
                        target_tab="Enquiries",
                        staff_name=None if sname == "Unassigned" else sname,
                    )
                )

            # Unassigned policies expiring within 3 days
            assigned_rcs = {
                e.rc_number.upper()
                for e in open_enquiries
                if e.assigned_to and e.assigned_to.strip()
            }
            in_3_days = today_date + timedelta(days=3)
            urgent_unassigned = sum(
                1
                for p in mapped_policies
                if p.status in {"Active", "Expiring Soon", "OD Expired"}
                and today_date <= p.expiry_date <= in_3_days
                and p.rc_number.upper() not in assigned_rcs
            )
            if urgent_unassigned > 0:
                alerts.append(
                    InsuranceAlertItem(
                        id="urgent-unassigned",
                        severity="warning",
                        title=f"{urgent_unassigned} policies expiring in 3 days unassigned",
                        detail="Assign urgent renewals to staff so customers are called on time.",
                        target_tab="Renewals",
                    )
                )

            # Daily summary
            today_str = today_date.isoformat()
            calls_today = 0
            whatsapp_today = 0
            quotes_today = 0
            for e in mapped_enquiries:
                for act in e.activities:
                    if str(act.created_at).startswith(today_str):
                        if act.kind == "call":
                            calls_today += 1
                        elif act.kind == "whatsapp":
                            whatsapp_today += 1
                        elif act.kind == "quote":
                            quotes_today += 1
            converted_today = sum(
                1
                for e in enquiries
                if e.status == "Converted" and e.updated_at.date() == today_date
            )
            new_today = sum(1 for e in enquiries if e.created_at.date() == today_date)
            daily_summary = InsuranceDailySummary(
                calls_today=calls_today,
                whatsapp_today=whatsapp_today,
                quotes_today=quotes_today,
                converted_today=converted_today,
                new_enquiries_today=new_today,
                overdue_now=overdue_count,
            )

            # Lost reason breakdown
            prem_by_rc = {p.rc_number.upper(): p.premium_amount for p in mapped_policies}
            lost_map: dict[str, dict[str, float]] = {}
            for e in mapped_enquiries:
                if e.status == "Lost":
                    reason = e.lost_reason or "Unspecified"
                    bucket = lost_map.setdefault(reason, {"count": 0.0, "premium": 0.0})
                    bucket["count"] += 1.0
                    bucket["premium"] += prem_by_rc.get(e.rc_number.upper(), 0.0)
            lost_reason_breakdown = [
                InsuranceLostReasonPoint(
                    reason=r,
                    count=int(v["count"]),
                    premium_lost=round(v["premium"], 2),
                )
                for r, v in sorted(lost_map.items(), key=lambda x: -x[1]["count"])
            ]

        return InsuranceOverviewResponse(
            centres=centres,
            staff_names=staff_names,
            open_enquiries_count=len(open_enquiries),
            new_enquiries_this_week=new_this_week,
            followups_today_count=len(followups_today),
            overdue_followups_count=overdue_count,
            active_policies_count=len(active_policies),
            upcoming_renewals_count=len(upcoming_renewals),
            total_commission_earned=total_commission_earned,
            alerts=alerts,
            daily_summary=daily_summary,
            lost_reason_breakdown=lost_reason_breakdown,
            conversion_series=conversion_series,
            pending_followups=followups_today[:6] if followups_today else open_enquiries[:6],
            upcoming_renewals=upcoming_renewals[:8],
            enquiries=mapped_enquiries,
            policies=mapped_policies,
        )

    async def create_insurance_enquiry(
        self,
        current_user: User,
        payload: InsuranceEnquiryCreateRequest,
    ) -> InsuranceEnquiryResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org

        centre = await self.repo.get_owned_centre(org.id, payload.centre_id)
        if centre is None:
            raise NotFoundException("Centre not found in your organisation.")
        self._ensure_centre_allowed(ctx, centre.id)
        self._ensure_insurance_enabled(ctx, centre.id)

        existing = await self.repo.list_insurance_enquiries(org.id)
        next_code = f"ENQ-{len(existing) + 1:04d}"
        now = utc_now()
        initial_activity = {
            "id": uuid.uuid4().hex[:12],
            "kind": "note",
            "actor": current_user.name,
            "message": f"Enquiry created ({payload.source}).",
            "created_at": now.isoformat(),
        }

        enquiry = InsuranceEnquiry(
            organisation_id=org.id,
            centre_id=centre.id,
            code=next_code,
            customer_name=payload.customer_name.strip(),
            customer_phone=payload.customer_phone.strip(),
            rc_number=payload.rc_number.strip().upper(),
            enquiry_type=payload.enquiry_type,
            source=payload.source,
            vehicle_type=payload.vehicle_type,
            fuel_type=payload.fuel_type,
            assigned_to=(
                payload.assigned_to.strip()
                if payload.assigned_to
                else (current_user.name if ctx.role == "Operator" else None)
            ),
            followup_at=payload.followup_at or now,
            status="New",
            notes=payload.notes.strip() if payload.notes else None,
            activities=[initial_activity],
            quotations=[],
        )
        self.session.add(enquiry)
        await self.session.commit()
        await self.session.refresh(enquiry)
        return self._map_enquiry(enquiry, centre_name=centre.name)

    async def update_insurance_enquiry_status(
        self,
        current_user: User,
        enquiry_id: uuid.UUID,
        payload: InsuranceEnquiryStatusRequest,
    ) -> InsuranceEnquiryResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org

        enquiry = await self.repo.get_owned_enquiry(org.id, enquiry_id)
        if enquiry is None:
            raise NotFoundException("Insurance enquiry not found.")
        self._ensure_insurance_enabled(ctx, enquiry.centre_id)

        changes: list[str] = []
        if payload.status is not None:
            if payload.status == "Lost":
                clean_reason = (payload.lost_reason or "").strip()
                if not clean_reason:
                    raise BusinessRuleException(
                        message="Please select a reason when marking an enquiry as Lost.",
                        error_code="LOST_REASON_REQUIRED",
                    )
                enquiry.lost_reason = clean_reason
            elif payload.status != enquiry.status:
                enquiry.lost_reason = None

            if payload.status != enquiry.status:
                enquiry.status = payload.status
                reason_suffix = (
                    f" ({enquiry.lost_reason})"
                    if payload.status == "Lost" and enquiry.lost_reason
                    else ""
                )
                changes.append(f"Status changed to {payload.status}{reason_suffix}")
        if payload.assigned_to is not None:
            clean_staff = payload.assigned_to.strip() or None
            if clean_staff != enquiry.assigned_to:
                enquiry.assigned_to = clean_staff
                changes.append(f"Assigned to {clean_staff or 'Unassigned'}")
        if payload.followup_at is not None:
            enquiry.followup_at = payload.followup_at
            changes.append(
                f"Follow-up rescheduled to {payload.followup_at.strftime('%d %b %Y, %I:%M %p')}"
            )

        msg = payload.remark.strip() if payload.remark else "; ".join(changes)
        if msg:
            existing_acts = list(enquiry.activities) if isinstance(enquiry.activities, list) else []
            existing_acts.insert(
                0,
                {
                    "id": uuid.uuid4().hex[:12],
                    "kind": "note",
                    "actor": current_user.name,
                    "message": msg,
                    "created_at": utc_now().isoformat(),
                },
            )
            enquiry.activities = existing_acts

        await self.session.commit()
        await self.session.refresh(enquiry)
        return self._map_enquiry(enquiry)

    async def add_enquiry_activity(
        self,
        current_user: User,
        enquiry_id: uuid.UUID,
        payload: InsuranceActivityCreateRequest,
    ) -> InsuranceEnquiryResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org
        enquiry = await self.repo.get_owned_enquiry(org.id, enquiry_id)
        if enquiry is None:
            raise NotFoundException("Insurance enquiry not found.")
        self._ensure_insurance_enabled(ctx, enquiry.centre_id)

        existing_acts = list(enquiry.activities) if isinstance(enquiry.activities, list) else []
        existing_acts.insert(
            0,
            {
                "id": uuid.uuid4().hex[:12],
                "kind": payload.kind,
                "actor": payload.actor.strip() if payload.actor else current_user.name,
                "message": payload.message.strip(),
                "created_at": utc_now().isoformat(),
            },
        )
        enquiry.activities = existing_acts
        if enquiry.status == "New" and payload.kind in {"call", "whatsapp"}:
            enquiry.status = "Contacted"

        await self.session.commit()
        await self.session.refresh(enquiry)
        return self._map_enquiry(enquiry)

    async def upload_enquiry_quotation(
        self,
        current_user: User,
        enquiry_id: uuid.UUID,
        file: UploadFile,
    ) -> InsuranceEnquiryResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org
        enquiry = await self.repo.get_owned_enquiry(org.id, enquiry_id)
        if enquiry is None:
            raise NotFoundException("Insurance enquiry not found.")
        self._ensure_insurance_enabled(ctx, enquiry.centre_id)

        allowed = {
            "application/pdf": ".pdf",
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/webp": ".webp",
        }
        ext = allowed.get((file.content_type or "").lower())
        if ext is None:
            raise BusinessRuleException(
                message="Only PDF, PNG, JPG, or WEBP quotation files are supported.",
                error_code="INVALID_QUOTATION_TYPE",
            )

        raw = await file.read()
        if not raw or len(raw) > 5 * 1024 * 1024:
            raise BusinessRuleException(
                message="Quotation file must be between 1 byte and 5 MB.",
                error_code="INVALID_QUOTATION_SIZE",
            )

        quotes_dir = Path(__file__).resolve().parents[3] / "uploads" / "quotations"
        quotes_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"{enquiry.id}_{uuid.uuid4().hex[:10]}{ext}"
        (quotes_dir / stored_name).write_bytes(raw)
        file_url = f"/api/v1/owner/uploads/quotations/{stored_name}"

        now_iso = utc_now().isoformat()
        display_name = Path(file.filename or f"Quotation{ext}").name
        existing_quotes = list(enquiry.quotations) if isinstance(enquiry.quotations, list) else []
        existing_quotes.insert(
            0,
            {
                "id": uuid.uuid4().hex[:12],
                "filename": display_name,
                "file_url": file_url,
                "uploaded_at": now_iso,
            },
        )
        enquiry.quotations = existing_quotes

        existing_acts = list(enquiry.activities) if isinstance(enquiry.activities, list) else []
        existing_acts.insert(
            0,
            {
                "id": uuid.uuid4().hex[:12],
                "kind": "quote",
                "actor": current_user.name,
                "message": f"Quotation attached: {display_name}",
                "created_at": now_iso,
            },
        )
        enquiry.activities = existing_acts
        if enquiry.status in {"New", "Contacted", "Open"}:
            enquiry.status = "Quote Shared"

        await self.session.commit()
        await self.session.refresh(enquiry)
        return self._map_enquiry(enquiry)

    async def create_insurance_policy(
        self,
        current_user: User,
        payload: InsurancePolicyCreateRequest,
    ) -> InsurancePolicyResponse:
        ctx = await self._get_org_context(current_user)
        if ctx.role == "Operator" and not ctx.can_renew_insurance:
            raise ForbiddenException(
                message="You do not have permission to issue or renew insurance policies.",
                error_code="INSUFFICIENT_ROLE_PERMISSION",
            )
        org = ctx.org

        centre = await self.repo.get_owned_centre(org.id, payload.centre_id)
        if centre is None:
            raise NotFoundException("Centre not found in your organisation.")
        self._ensure_centre_allowed(ctx, centre.id)
        self._ensure_insurance_enabled(ctx, centre.id)

        comm_pct = payload.commission_pct
        comm_amt = (
            payload.commission_amount
            if payload.commission_amount is not None
            else (payload.premium_amount * comm_pct / Decimal("100")).quantize(Decimal("0.01"))
        )

        policy = InsurancePolicy(
            organisation_id=org.id,
            centre_id=centre.id,
            customer_name=payload.customer_name.strip(),
            customer_phone=payload.customer_phone.strip(),
            rc_number=payload.rc_number.strip().upper(),
            insurer=payload.insurer.strip(),
            policy_number=payload.policy_number.strip() if payload.policy_number else None,
            policy_type=payload.policy_type.strip(),
            premium_amount=payload.premium_amount,
            commission_pct=comm_pct,
            commission_amount=comm_amt,
            expiry_date=payload.tp_expiry_date or payload.expiry_date,
            od_expiry_date=payload.od_expiry_date,
            tp_expiry_date=payload.tp_expiry_date or payload.expiry_date,
            status="Active" if payload.expiry_date >= utc_now().date() else "Expired",
            notes=payload.notes.strip() if payload.notes else None,
        )
        self.session.add(policy)
        await self.session.commit()
        await self.session.refresh(policy)
        return self._map_policy(policy, centre_name=centre.name)

    async def update_insurance_policy(
        self,
        current_user: User,
        policy_id: uuid.UUID,
        payload: InsurancePolicyUpdateRequest,
    ) -> InsurancePolicyResponse:
        ctx = await self._get_org_context(current_user)
        if ctx.role == "Operator" and not ctx.can_renew_insurance:
            raise ForbiddenException(
                message="You do not have permission to update insurance policies.",
                error_code="INSUFFICIENT_ROLE_PERMISSION",
            )
        org = ctx.org
        policy = await self.repo.get_owned_policy(org.id, policy_id)
        if policy is None:
            raise NotFoundException("Insurance policy not found.")
        self._ensure_insurance_enabled(ctx, policy.centre_id)

        if payload.insurer is not None:
            policy.insurer = payload.insurer.strip()
        if payload.policy_number is not None:
            policy.policy_number = payload.policy_number.strip() or None
        if payload.policy_type is not None:
            policy.policy_type = payload.policy_type.strip()
        if payload.premium_amount is not None:
            policy.premium_amount = payload.premium_amount
        if payload.commission_pct is not None:
            policy.commission_pct = payload.commission_pct
        if payload.commission_amount is not None:
            policy.commission_amount = payload.commission_amount
        elif payload.commission_pct is not None or payload.premium_amount is not None:
            policy.commission_amount = (
                policy.premium_amount * policy.commission_pct / Decimal("100")
            ).quantize(Decimal("0.01"))
        if payload.expiry_date is not None:
            policy.expiry_date = payload.expiry_date
        if payload.od_expiry_date is not None:
            policy.od_expiry_date = payload.od_expiry_date
        if payload.tp_expiry_date is not None:
            policy.tp_expiry_date = payload.tp_expiry_date
            policy.expiry_date = payload.tp_expiry_date
        if payload.status is not None:
            policy.status = payload.status
        if payload.notes is not None:
            policy.notes = payload.notes.strip() or None

        await self.session.commit()
        await self.session.refresh(policy)
        return self._map_policy(policy)

    async def upload_policy_document(
        self,
        current_user: User,
        policy_id: uuid.UUID,
        file: UploadFile,
    ) -> InsurancePolicyResponse:
        ctx = await self._get_org_context(current_user)
        org = ctx.org
        policy = await self.repo.get_owned_policy(org.id, policy_id)
        if policy is None:
            raise NotFoundException("Insurance policy not found.")
        self._ensure_insurance_enabled(ctx, policy.centre_id)

        allowed = {
            "application/pdf": ".pdf",
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/webp": ".webp",
        }
        ext = allowed.get((file.content_type or "").lower())
        if ext is None:
            raise BusinessRuleException(
                message="Only PDF, PNG, JPG, or WEBP policy documents are supported.",
                error_code="INVALID_POLICY_DOC_TYPE",
            )

        raw = await file.read()
        if not raw or len(raw) > 5 * 1024 * 1024:
            raise BusinessRuleException(
                message="Policy document must be between 1 byte and 5 MB.",
                error_code="INVALID_POLICY_DOC_SIZE",
            )

        policies_dir = Path(__file__).resolve().parents[3] / "uploads" / "policies"
        policies_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"{policy.id}_{uuid.uuid4().hex[:10]}{ext}"
        (policies_dir / stored_name).write_bytes(raw)

        policy.document_url = f"/api/v1/owner/uploads/policies/{stored_name}"
        policy.document_name = Path(file.filename or f"Policy{ext}").name

        await self.session.commit()
        await self.session.refresh(policy)
        return self._map_policy(policy)

    async def bulk_assign_renewals(
        self,
        current_user: User,
        payload: BulkAssignRenewalsRequest,
    ) -> BulkAssignRenewalsResponse:
        """Assign or round-robin distribute expiring policies to staff members."""
        ctx = await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        org = ctx.org
        targets = [s.strip() for s in payload.staff_names if s and s.strip()]
        if not targets and payload.assigned_to and payload.assigned_to.strip():
            targets = [payload.assigned_to.strip()]
        if not targets:
            raise BusinessRuleException(
                message="Select at least one staff member to assign renewals.",
                error_code="STAFF_REQUIRED",
            )

        existing_enquiries = await self.repo.list_insurance_enquiries(org.id)
        open_by_rc: dict[str, InsuranceEnquiry] = {}
        for enq in existing_enquiries:
            if enq.status not in {"Converted", "Closed", "Lost"}:
                open_by_rc[enq.rc_number.upper()] = enq

        now = utc_now()
        assigned_count = 0
        for idx, policy_id in enumerate(payload.policy_ids):
            policy = await self.repo.get_owned_policy(org.id, policy_id)
            if policy is None:
                continue
            self._ensure_centre_allowed(ctx, policy.centre_id)
            self._ensure_insurance_enabled(ctx, policy.centre_id)

            staff_name = targets[idx % len(targets)]
            rc_key = policy.rc_number.upper()
            enq = open_by_rc.get(rc_key)
            activity = {
                "id": uuid.uuid4().hex[:12],
                "kind": "note",
                "actor": current_user.name,
                "message": f"Assigned renewal to {staff_name}",
                "created_at": now.isoformat(),
            }
            if enq is not None:
                enq.assigned_to = staff_name
                acts = list(enq.activities) if isinstance(enq.activities, list) else []
                acts.insert(0, activity)
                enq.activities = acts
            else:
                new_enq = InsuranceEnquiry(
                    organisation_id=org.id,
                    centre_id=policy.centre_id,
                    code=f"ENQ-{len(existing_enquiries) + assigned_count + 1001}",
                    customer_name=policy.customer_name,
                    customer_phone=policy.customer_phone,
                    rc_number=rc_key,
                    enquiry_type="Renewal",
                    source="Policy Renewal",
                    assigned_to=staff_name,
                    followup_at=datetime.combine(
                        policy.expiry_date, datetime.min.time(), tzinfo=now.tzinfo
                    )
                    if policy.expiry_date
                    else now + timedelta(days=1),
                    status="New",
                    notes=f"Renewal for {policy.insurer} ({policy.policy_number or 'Policy'})",
                    activities=[activity],
                )
                self.session.add(new_enq)
                open_by_rc[rc_key] = new_enq
            assigned_count += 1

        await self.session.commit()
        return BulkAssignRenewalsResponse(assigned_count=assigned_count)

    async def ask_insurance_ai(
        self,
        current_user: User,
        payload: InsuranceAiQueryRequest,
    ) -> InsuranceAiQueryResponse:
        """Answer an owner/manager natural-language question about insurance operations."""
        await self._get_org_context(current_user, allowed_roles=("Owner", "Manager"))
        overview = await self.get_insurance_overview(current_user, centre_id=payload.centre_id)

        today = utc_now().date()
        in_3d = today + timedelta(days=3)
        today_str = today.isoformat()

        open_statuses = {"New", "Contacted", "Quote Shared", "Follow-up", "Open"}
        assigned_rcs = {
            e.rc_number.upper()
            for e in overview.enquiries
            if e.status in open_statuses and e.assigned_to and e.assigned_to.strip()
        }
        expiring_30d = [
            p
            for p in overview.policies
            if p.status in {"Active", "Expiring Soon", "OD Expired"}
            and today <= p.expiry_date <= today + timedelta(days=30)
        ]
        expired = [p for p in overview.policies if p.status == "Expired"]
        unassigned_expiring = [
            p for p in [*expiring_30d, *expired] if p.rc_number.upper() not in assigned_rcs
        ]
        expiring_3d_unassigned = [
            p
            for p in expiring_30d
            if p.expiry_date <= in_3d and p.rc_number.upper() not in assigned_rcs
        ]

        overdue_by_staff: dict[str, int] = {}
        staff_map: dict[str, dict[str, int | str]] = {}
        for sname in overview.staff_names:
            staff_map[sname] = {
                "staff": sname,
                "assigned": 0,
                "calls_today": 0,
                "whatsapp_today": 0,
                "total_calls_wa": 0,
                "overdue": 0,
                "converted": 0,
            }

        for e in overview.enquiries:
            if e.is_overdue and e.status in open_statuses:
                k = e.assigned_to or "Unassigned"
                overdue_by_staff[k] = overdue_by_staff.get(k, 0) + 1
            if e.assigned_to:
                row = staff_map.setdefault(
                    e.assigned_to,
                    {
                        "staff": e.assigned_to,
                        "assigned": 0,
                        "calls_today": 0,
                        "whatsapp_today": 0,
                        "total_calls_wa": 0,
                        "overdue": 0,
                        "converted": 0,
                    },
                )
                row["assigned"] = int(row["assigned"]) + 1
                if e.is_overdue and e.status in open_statuses:
                    row["overdue"] = int(row["overdue"]) + 1
                if e.status == "Converted":
                    row["converted"] = int(row["converted"]) + 1
                for act in e.activities:
                    if act.kind in {"call", "whatsapp"}:
                        row["total_calls_wa"] = int(row["total_calls_wa"]) + 1
                        if str(act.created_at).startswith(today_str):
                            if act.kind == "call":
                                row["calls_today"] = int(row["calls_today"]) + 1
                            else:
                                row["whatsapp_today"] = int(row["whatsapp_today"]) + 1

        snapshot = {
            "total_policies": len(overview.policies),
            "active_policies": overview.active_policies_count,
            "expiring_soon_30d": len(expiring_30d),
            "expired_policies": len(expired),
            "unassigned_expiring_count": len(unassigned_expiring),
            "expiring_3d_unassigned": len(expiring_3d_unassigned),
            "total_premium_at_risk": round(sum(p.premium_amount for p in expiring_30d), 2),
            "total_commission_earned": overview.total_commission_earned,
            "open_enquiries": overview.open_enquiries_count,
            "overdue_followups": overview.overdue_followups_count,
            "overdue_by_staff": overdue_by_staff,
            "daily_summary": overview.daily_summary.model_dump() if overview.daily_summary else {},
            "staff_scorecard": list(staff_map.values()),
            "lost_reasons": {
                lp.reason: {"count": lp.count, "premium": lp.premium_lost}
                for lp in overview.lost_reason_breakdown
            },
        }
        answer, engine, highlights = await answer_insurance_query(payload.question, snapshot)
        return InsuranceAiQueryResponse(answer=answer, engine=engine, highlights=highlights)

    async def extract_policy_ocr(self, file: UploadFile) -> PolicyOcrExtractResponse:
        """Extract motor insurance policy fields from an uploaded PDF or image."""
        import re

        raw = await file.read()
        if not raw:
            raise BusinessRuleException(
                message="Uploaded policy file is empty.",
                error_code="EMPTY_POLICY_FILE",
            )
        text = await asyncio.to_thread(
            extract_text_from_certificate,
            raw,
            file.content_type or "",
            file.filename or "policy.pdf",
        )
        upper = text.upper()

        rc_match = re.search(r"\b([A-Z]{2}[\s-]?\d{1,2}[\s-]?[A-Z]{1,3}[\s-]?\d{3,4})\b", upper)
        rc_num = re.sub(r"[\s-]+", " ", rc_match.group(1)).strip() if rc_match else None

        pol_match = re.search(r"(?:POLICY\s*(?:NO|NUMBER|#)[:\s-]*)([A-Z0-9/-]{6,30})", upper)
        policy_no = pol_match.group(1).strip() if pol_match else None

        prem_match = re.search(
            r"(?:TOTAL\s*PREMIUM|PREMIUM|NET\s*PREMIUM)[^0-9]{0,20}(?:RS\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)",
            upper,
        )
        premium = float(prem_match.group(1).replace(",", "")) if prem_match else None

        insurer = None
        for brand in (
            "Bajaj Allianz",
            "ICICI Lombard",
            "New India Assurance",
            "HDFC ERGO",
            "Tata AIG",
            "Reliance General",
            "Oriental Insurance",
            "United India",
            "SBI General",
            "Go Digit",
            "Acko",
            "Cholamandalam",
        ):
            if brand.upper() in upper:
                insurer = brand
                break

        policy_type = "Comprehensive"
        if "THIRD PARTY" in upper or "THIRD-PARTY" in upper or "TP ONLY" in upper:
            policy_type = "Third-party"
        elif "OWN DAMAGE" in upper or "OD ONLY" in upper:
            policy_type = "Own damage"

        return PolicyOcrExtractResponse(
            rc_number=rc_num,
            insurer=insurer,
            policy_number=policy_no,
            policy_type=policy_type,
            premium_amount=premium,
            raw_text=text[:1500],
        )
