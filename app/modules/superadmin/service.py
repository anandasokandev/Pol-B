"""Business logic and transaction management for Super Admin platform APIs."""

import re
import secrets
import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.pagination import PaginationParams
from app.common.utils import calculate_total_pages, utc_now
from app.core.exceptions import BusinessRuleException, DuplicateRecordException, NotFoundException
from app.core.security import hash_password
from app.modules.superadmin.models import (
    Centre,
    Organisation,
    OrganisationOwner,
    Plan,
    PlatformSetting,
    Subscription,
    SubscriptionEvent,
)
from app.modules.superadmin.repository import SuperAdminRepository
from app.modules.superadmin.schemas import (
    CentreCreateRequest,
    CentreDetailResponse,
    CentreListResponse,
    CentreOnboardingLinkRequest,
    CentreOnboardingLinkResponse,
    CentreStaffResponse,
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
    PlanModuleSchema,
    PlanPerformanceRow,
    PlanResponse,
    PlanUpdateRequest,
    PlatformSettingSectionResponse,
    PlatformSettingUpdateRequest,
    PublicCentreOnboardingCentreItem,
    PublicCentreOnboardingCreateRequest,
    PublicCentreOnboardingCreateResponse,
    PublicCentreOnboardingInfoResponse,
    RecordPaymentRequest,
    ReportsResponse,
    SetOrganisationPasswordRequest,
    SubscriptionBreakdownItem,
    SubscriptionCreateRequest,
    SubscriptionDetailResponse,
    SubscriptionEventResponse,
    SubscriptionListResponse,
    SubscriptionSummaryResponse,
)
from app.modules.users.models import User
from app.modules.users.repository import UserRepository


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")


def _short_code(prefix: str) -> str:
    return f"{prefix}-{str(uuid.uuid4())[:6].upper()}"


class SuperAdminService:
    """Service layer for Super Admin platform operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = SuperAdminRepository(session)
        self.user_repo = UserRepository(session)

    # --- Plans ---
    async def list_plans(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        billing_cycle: str | None = None,
    ) -> PlanListResponse:
        rows, counts = await self.repo.list_plans(
            search=search,
            status=status,
            billing_cycle=billing_cycle,
        )
        items = []
        for plan, sub_count in rows:
            resp = PlanResponse.model_validate(plan)
            resp.subscribers_count = sub_count
            items.append(resp)
        return PlanListResponse(data=items, counts=counts)

    async def get_plan(self, identifier: str) -> PlanResponse:
        plan = await self.repo.get_plan(identifier)
        if plan is None:
            raise NotFoundException("Plan not found.")
        resp = PlanResponse.model_validate(plan)
        resp.subscribers_count = await self.repo.get_plan_subscriber_count(plan.id)
        return resp

    async def create_plan(self, payload: PlanCreateRequest) -> PlanResponse:
        slug = _slugify(payload.slug or payload.name)
        if await self.repo.get_plan(slug) is not None:
            raise DuplicateRecordException("A plan with this slug or name already exists.")

        plan = Plan(
            slug=slug,
            name=payload.name.strip(),
            pricing_model=payload.pricing_model,
            monthly_price=payload.monthly_price,
            yearly_price=payload.yearly_price,
            is_custom=payload.is_custom,
            trial_enabled=payload.trial_enabled,
            trial_days=payload.trial_days,
            max_centres=payload.max_centres,
            max_staff=payload.max_staff,
            ocr_scans_per_month=payload.ocr_scans_per_month,
            document_storage_gb=payload.document_storage_gb,
            modules=[m.model_dump() for m in payload.modules],
            whatsapp_enabled=payload.whatsapp_enabled,
            included_messages=payload.included_messages,
            extra_message_price=payload.extra_message_price,
            status="Active",
        )
        self.session.add(plan)
        await self.session.commit()
        await self.session.refresh(plan)
        return PlanResponse.model_validate(plan)

    async def update_plan(self, identifier: str, payload: PlanUpdateRequest) -> PlanResponse:
        plan = await self.repo.get_plan(identifier)
        if plan is None:
            raise NotFoundException("Plan not found.")

        for field in (
            "name",
            "pricing_model",
            "monthly_price",
            "yearly_price",
            "is_custom",
            "trial_enabled",
            "trial_days",
            "max_centres",
            "max_staff",
            "ocr_scans_per_month",
            "document_storage_gb",
            "whatsapp_enabled",
            "included_messages",
            "extra_message_price",
        ):
            val = getattr(payload, field)
            if val is not None:
                setattr(plan, field, val)

        if payload.modules is not None:
            plan.modules = [
                m.model_dump() if isinstance(m, PlanModuleSchema) else m for m in payload.modules
            ]

        await self.session.commit()
        await self.session.refresh(plan)
        resp = PlanResponse.model_validate(plan)
        resp.subscribers_count = await self.repo.get_plan_subscriber_count(plan.id)
        return resp

    async def archive_plan(self, identifier: str) -> PlanResponse:
        plan = await self.repo.get_plan(identifier)
        if plan is None:
            raise NotFoundException("Plan not found.")
        plan.status = "Archived"
        await self.session.commit()
        await self.session.refresh(plan)
        return PlanResponse.model_validate(plan)

    async def restore_plan(self, identifier: str) -> PlanResponse:
        plan = await self.repo.get_plan(identifier)
        if plan is None:
            raise NotFoundException("Plan not found.")
        plan.status = "Active"
        await self.session.commit()
        await self.session.refresh(plan)
        return PlanResponse.model_validate(plan)

    # --- Organisations ---
    @staticmethod
    def _effective_centres_limit(sub: Subscription | None) -> int:
        if sub is None or sub.plan is None:
            return 0
        if sub.plan.pricing_model == "Per-Centre" and sub.purchased_centres is not None:
            return sub.purchased_centres
        return sub.plan.max_centres

    def _map_org_summary(self, org: Organisation) -> OrganisationSummaryResponse:
        sorted_subs = sorted(org.subscriptions, key=lambda s: s.created_at, reverse=True)
        latest_sub = sorted_subs[0] if sorted_subs else None
        now = utc_now()
        has_active = bool(
            latest_sub is not None
            and latest_sub.status in ("Active", "Trial", "Expiring Soon")
            and latest_sub.expires_at >= now
        )
        return OrganisationSummaryResponse(
            id=org.id,
            code=org.code,
            name=org.name,
            owner_name=org.owner_name,
            owner_phone=org.owner_phone,
            owner_email=org.owner_user.email if org.owner_user else None,
            owner_user_id=org.owner_user_id,
            has_login_account=org.owner_user_id is not None,
            plan_name=latest_sub.plan.name if latest_sub and latest_sub.plan else None,
            subscription_id=latest_sub.id if latest_sub else None,
            subscription_code=latest_sub.code if latest_sub else None,
            subscription_status=(
                "Expired"
                if latest_sub is not None and latest_sub.expires_at < now
                else (latest_sub.status if latest_sub else None)
            ),
            has_active_subscription=has_active,
            billing_cycle=latest_sub.billing_cycle if latest_sub else None,
            expires_at=latest_sub.expires_at if latest_sub else None,
            pricing_model=(
                latest_sub.plan.pricing_model if latest_sub and latest_sub.plan else "Flat"
            ),
            monthly_price=(
                latest_sub.plan.monthly_price if latest_sub and latest_sub.plan else None
            ),
            yearly_price=(latest_sub.plan.yearly_price if latest_sub and latest_sub.plan else None),
            centres_used=len(org.centres),
            centres_limit=self._effective_centres_limit(latest_sub),
            purchased_centres=latest_sub.purchased_centres if latest_sub else None,
            owners_count=max(
                1 if org.owner_user_id else 0,
                sum(1 for ow in getattr(org, "owners", []) if ow.is_active),
            ),
            centre_invite_token=getattr(org, "centre_invite_token", None),
            centre_invite_enabled=getattr(org, "centre_invite_enabled", True),
            status=org.status,
            created_at=org.created_at,
        )

    async def list_organisations(
        self,
        pagination: PaginationParams,
        *,
        search: str | None = None,
        status: str | None = None,
        plan_name: str | None = None,
    ) -> OrganisationListResponse:
        orgs, total_records, counts = await self.repo.list_organisations(
            offset=pagination.offset,
            limit=pagination.page_size,
            search=search,
            status=status,
            plan_name=plan_name,
        )
        return OrganisationListResponse(
            data=[self._map_org_summary(o) for o in orgs],
            current_page=pagination.page,
            page_size=pagination.page_size,
            total_records=total_records,
            total_pages=calculate_total_pages(total_records, pagination.page_size),
            counts=counts,
        )

    async def create_organisation(
        self, payload: OrganisationCreateRequest
    ) -> OrganisationSummaryResponse:
        clean_phone = payload.owner_phone.strip()
        if await self.user_repo.get_by_phone(clean_phone) is not None:
            raise DuplicateRecordException("A user with this phone number already exists.")

        normalized_email = payload.owner_email.lower() if payload.owner_email else None
        if normalized_email and await self.user_repo.get_by_email(normalized_email) is not None:
            raise DuplicateRecordException("A user with this email already exists.")

        owner_user = User(
            name=payload.owner_name.strip(),
            phone=clean_phone,
            email=normalized_email,
            password_hash=hash_password(payload.owner_password),
            is_superadmin=False,
            is_active=True,
        )
        self.session.add(owner_user)
        await self.session.flush()

        org = Organisation(
            code=_short_code("ORG"),
            name=payload.name.strip(),
            owner_user_id=owner_user.id,
            owner_name=payload.owner_name.strip(),
            owner_phone=clean_phone,
            status="Trial"
            if (payload.plan_id is not None and payload.is_trial)
            else payload.status,
        )
        self.session.add(org)
        await self.session.flush()

        self.session.add(
            OrganisationOwner(
                organisation_id=org.id,
                user_id=owner_user.id,
                is_primary=True,
                is_active=True,
            )
        )

        if payload.plan_id is not None:
            plan = await self.repo.get_plan(str(payload.plan_id))
            if plan is None:
                raise NotFoundException("Selected subscription plan not found.")
            now = utc_now()
            duration_days = (
                max(1, plan.trial_days)
                if payload.is_trial
                else (365 if payload.billing_cycle == "Yearly" else 30)
            )
            has_paid = (
                not payload.is_trial
                and payload.payment_amount is not None
                and payload.payment_amount > 0
            )
            sub = Subscription(
                code=_short_code("SUB"),
                organisation_id=org.id,
                plan_id=plan.id,
                billing_cycle=payload.billing_cycle,
                started_at=now,
                expires_at=now + timedelta(days=duration_days),
                grace_period_days=7,
                payment_status="Verified"
                if has_paid
                else ("Not due" if payload.is_trial else "Pending"),
                status="Trial" if payload.is_trial else "Active",
                purchased_centres=(
                    payload.purchased_centres if plan.pricing_model == "Per-Centre" else None
                ),
            )
            self.session.add(sub)
            await self.session.flush()
            self.session.add(
                SubscriptionEvent(
                    subscription_id=sub.id,
                    event=(
                        "Payment verified"
                        if has_paid
                        else ("Trial started" if payload.is_trial else "Subscription assigned")
                    ),
                    amount=Decimal(payload.payment_amount) if has_paid else None,
                    reference=(
                        payload.payment_reference.strip()
                        if payload.payment_reference and payload.payment_reference.strip()
                        else sub.code
                    ),
                    status="Verified" if has_paid else "Completed",
                )
            )

        await self.session.commit()
        loaded = await self.repo.get_organisation(str(org.id))
        assert loaded is not None
        return self._map_org_summary(loaded)

    async def set_organisation_password(
        self, identifier: str, payload: SetOrganisationPasswordRequest
    ) -> OrganisationSummaryResponse:
        org = await self.repo.get_organisation(identifier)
        if org is None:
            raise NotFoundException("Organisation not found.")

        normalized_email = payload.email.lower() if payload.email else None

        if org.owner_user_id is not None:
            user = await self.user_repo.get_by_id(org.owner_user_id)
            if user is None:
                raise NotFoundException("Linked owner user account not found.")
            if user.is_superadmin:
                raise BusinessRuleException(
                    "Cannot reset a Super Admin password from this endpoint."
                )
            if normalized_email and normalized_email != (user.email or "").lower():
                if await self.user_repo.get_by_email(normalized_email) is not None:
                    raise DuplicateRecordException("A user with this email already exists.")
                user.email = normalized_email
            user.password_hash = hash_password(payload.password)
        else:
            existing = await self.user_repo.get_by_phone(org.owner_phone)
            if existing is not None:
                if existing.is_superadmin:
                    raise BusinessRuleException("Phone number belongs to a Super Admin account.")
                if normalized_email and normalized_email != (existing.email or "").lower():
                    if await self.user_repo.get_by_email(normalized_email) is not None:
                        raise DuplicateRecordException("A user with this email already exists.")
                    existing.email = normalized_email
                existing.password_hash = hash_password(payload.password)
                org.owner_user_id = existing.id
                if await self.repo.get_org_owner(org.id, existing.id) is None:
                    self.session.add(
                        OrganisationOwner(
                            organisation_id=org.id,
                            user_id=existing.id,
                            is_primary=True,
                            is_active=True,
                        )
                    )
            else:
                if normalized_email and await self.user_repo.get_by_email(normalized_email):
                    raise DuplicateRecordException("A user with this email already exists.")
                new_user = User(
                    name=org.owner_name,
                    phone=org.owner_phone,
                    email=normalized_email,
                    password_hash=hash_password(payload.password),
                    is_superadmin=False,
                    is_active=True,
                )
                self.session.add(new_user)
                await self.session.flush()
                org.owner_user_id = new_user.id
                self.session.add(
                    OrganisationOwner(
                        organisation_id=org.id,
                        user_id=new_user.id,
                        is_primary=True,
                        is_active=True,
                    )
                )

        await self.session.commit()
        loaded = await self.repo.get_organisation(str(org.id))
        assert loaded is not None
        return self._map_org_summary(loaded)

    async def update_organisation(
        self, identifier: str, payload: OrganisationUpdateRequest
    ) -> OrganisationSummaryResponse:
        org = await self.repo.get_organisation(identifier)
        if org is None:
            raise NotFoundException("Organisation not found.")

        owner_user = (
            await self.user_repo.get_by_id(org.owner_user_id)
            if org.owner_user_id is not None
            else None
        )

        if payload.name is not None:
            org.name = payload.name.strip()
        if payload.owner_name is not None:
            clean_owner_name = payload.owner_name.strip()
            org.owner_name = clean_owner_name
            if owner_user is not None:
                owner_user.name = clean_owner_name
        if payload.owner_phone is not None:
            clean_phone = payload.owner_phone.strip()
            if clean_phone != org.owner_phone:
                existing = await self.user_repo.get_by_phone(clean_phone)
                if existing is not None and (owner_user is None or existing.id != owner_user.id):
                    raise DuplicateRecordException("A user with this phone number already exists.")
                org.owner_phone = clean_phone
                if owner_user is not None:
                    owner_user.phone = clean_phone
        if payload.owner_email is not None:
            normalized_email = payload.owner_email.strip().lower()
            if owner_user is not None and normalized_email != (owner_user.email or "").lower():
                existing_email = await self.user_repo.get_by_email(normalized_email)
                if existing_email is not None and existing_email.id != owner_user.id:
                    raise DuplicateRecordException("A user with this email already exists.")
                owner_user.email = normalized_email

        await self.session.commit()
        loaded = await self.repo.get_organisation(str(org.id))
        assert loaded is not None
        return self._map_org_summary(loaded)

    async def set_organisation_status(
        self, identifier: str, status: str
    ) -> OrganisationSummaryResponse:
        org = await self.repo.get_organisation(identifier)
        if org is None:
            raise NotFoundException("Organisation not found.")
        org.status = status
        if org.owner_user_id is not None:
            owner_user = await self.user_repo.get_by_id(org.owner_user_id)
            if owner_user is not None and not owner_user.is_superadmin:
                owner_user.is_active = status != "Suspended"
        for ow in await self.repo.list_org_owners(org.id):
            if ow.user is not None and not ow.user.is_superadmin and ow.is_active:
                ow.user.is_active = status != "Suspended"
        await self.session.commit()
        loaded = await self.repo.get_organisation(str(org.id))
        assert loaded is not None
        return self._map_org_summary(loaded)

    # --- Centres ---
    def _map_centre_summary(self, centre: Centre) -> CentreSummaryResponse:
        return CentreSummaryResponse(
            id=centre.id,
            code=centre.code,
            name=centre.name,
            organisation_id=centre.organisation_id,
            organisation_name=centre.organisation.name if centre.organisation else "",
            district=centre.district,
            address=centre.address,
            phone=centre.phone,
            staff_count=len(centre.staff_assignments),
            puc_records_count=centre.puc_records_count,
            last_active_at=centre.last_active_at,
            status=centre.status,
            insurance_enabled=centre.insurance_enabled,
            created_at=centre.created_at,
        )

    async def list_centres(
        self,
        pagination: PaginationParams,
        *,
        search: str | None = None,
        status: str | None = None,
        organisation_name: str | None = None,
        district: str | None = None,
    ) -> CentreListResponse:
        centres, total_records, counts = await self.repo.list_centres(
            offset=pagination.offset,
            limit=pagination.page_size,
            search=search,
            status=status,
            organisation_name=organisation_name,
            district=district,
        )
        return CentreListResponse(
            data=[self._map_centre_summary(c) for c in centres],
            current_page=pagination.page,
            page_size=pagination.page_size,
            total_records=total_records,
            total_pages=calculate_total_pages(total_records, pagination.page_size),
            counts=counts,
        )

    async def get_centre(self, identifier: str) -> CentreDetailResponse:
        centre = await self.repo.get_centre(identifier)
        if centre is None:
            raise NotFoundException("Centre not found.")
        staff = [
            CentreStaffResponse(
                id=s.user.id,
                name=s.user.name,
                phone=s.user.phone,
                role=s.role,
                last_active_at=s.user.last_login_at,
                is_active=s.is_active,
            )
            for s in centre.staff_assignments
            if s.user is not None
        ]
        summary = self._map_centre_summary(centre)
        return CentreDetailResponse(
            **summary.model_dump(),
            weekly_records=[],
            assigned_staff=staff,
        )

    async def create_centre(self, payload: CentreCreateRequest) -> CentreSummaryResponse:
        org = await self.repo.get_organisation(str(payload.organisation_id))
        if org is None:
            raise NotFoundException("Organisation not found.")

        sorted_subs = sorted(org.subscriptions, key=lambda s: s.created_at, reverse=True)
        latest_sub = sorted_subs[0] if sorted_subs else None
        now = utc_now()
        if (
            latest_sub is None
            or latest_sub.status not in ("Active", "Trial", "Expiring Soon")
            or latest_sub.expires_at < now
        ):
            raise BusinessRuleException(
                "Cannot create a centre without an active subscription for this organisation. "
                "Assign or renew a subscription first.",
                error_code="NO_ACTIVE_SUBSCRIPTION",
            )
        if latest_sub.plan and len(org.centres) >= latest_sub.plan.max_centres:
            raise BusinessRuleException(
                f"Centre limit ({latest_sub.plan.max_centres}) reached for plan "
                f"'{latest_sub.plan.name}'. Upgrade the plan to add more centres.",
                error_code="CENTRE_LIMIT_REACHED",
            )

        centre = Centre(
            code=_short_code("KL-PUC"),
            name=payload.name.strip(),
            organisation_id=org.id,
            district=payload.district.strip(),
            address=payload.address.strip(),
            phone=payload.phone.strip(),
            status="Active",
            insurance_enabled=payload.insurance_enabled,
        )
        self.session.add(centre)
        await self.session.commit()
        loaded = await self.repo.get_centre(str(centre.id))
        assert loaded is not None
        return self._map_centre_summary(loaded)

    async def update_centre(
        self, identifier: str, payload: CentreUpdateRequest
    ) -> CentreSummaryResponse:
        centre = await self.repo.get_centre(identifier)
        if centre is None:
            raise NotFoundException("Centre not found.")
        if payload.name is not None:
            centre.name = payload.name.strip()
        if payload.district is not None:
            centre.district = payload.district.strip()
        if payload.address is not None:
            centre.address = payload.address.strip()
        if payload.phone is not None:
            centre.phone = payload.phone.strip()
        if payload.insurance_enabled is not None:
            centre.insurance_enabled = payload.insurance_enabled
        await self.session.commit()
        loaded = await self.repo.get_centre(str(centre.id))
        assert loaded is not None
        return self._map_centre_summary(loaded)

    async def set_centre_status(self, identifier: str, status: str) -> CentreSummaryResponse:
        centre = await self.repo.get_centre(identifier)
        if centre is None:
            raise NotFoundException("Centre not found.")
        centre.status = status
        await self.session.commit()
        loaded = await self.repo.get_centre(str(centre.id))
        assert loaded is not None
        return self._map_centre_summary(loaded)

    # --- Subscriptions ---
    def _map_subscription_summary(self, sub: Subscription) -> SubscriptionSummaryResponse:
        return SubscriptionSummaryResponse(
            id=sub.id,
            code=sub.code,
            organisation_id=sub.organisation_id,
            organisation_name=sub.organisation.name if sub.organisation else "",
            plan_id=sub.plan_id,
            plan_name=sub.plan.name if sub.plan else "",
            billing_cycle=sub.billing_cycle,
            started_at=sub.started_at,
            expires_at=sub.expires_at,
            grace_period_days=sub.grace_period_days,
            access_after_expiry=sub.access_after_expiry,
            payment_status=sub.payment_status,
            status=sub.status,
            purchased_centres=sub.purchased_centres,
        )

    async def list_subscriptions(
        self,
        pagination: PaginationParams,
        *,
        search: str | None = None,
        status: str | None = None,
        plan_name: str | None = None,
        billing_cycle: str | None = None,
    ) -> SubscriptionListResponse:
        subs, total_records, counts = await self.repo.list_subscriptions(
            offset=pagination.offset,
            limit=pagination.page_size,
            search=search,
            status=status,
            plan_name=plan_name,
            billing_cycle=billing_cycle,
        )
        return SubscriptionListResponse(
            data=[self._map_subscription_summary(s) for s in subs],
            current_page=pagination.page,
            page_size=pagination.page_size,
            total_records=total_records,
            total_pages=calculate_total_pages(total_records, pagination.page_size),
            counts=counts,
        )

    async def get_subscription(self, identifier: str) -> SubscriptionDetailResponse:
        sub = await self.repo.get_subscription(identifier)
        if sub is None:
            raise NotFoundException("Subscription not found.")
        staff_used = await self.repo.get_org_staff_count(sub.organisation_id)
        summary = self._map_subscription_summary(sub)
        centres_used = len(sub.organisation.centres) if sub.organisation else 0
        staff_multiplier = (
            max(1, sub.purchased_centres or centres_used)
            if sub.plan and sub.plan.pricing_model == "Per-Centre"
            else 1
        )
        return SubscriptionDetailResponse(
            **summary.model_dump(),
            centres_used=centres_used,
            centres_limit=self._effective_centres_limit(sub),
            staff_used=staff_used,
            staff_limit=(sub.plan.max_staff * staff_multiplier) if sub.plan else 0,
            ocr_used=sub.ocr_used,
            ocr_limit=sub.plan.ocr_scans_per_month if sub.plan else 0,
            storage_used_gb=round(sub.storage_used_mb / 1024, 2),
            storage_limit_gb=sub.plan.document_storage_gb if sub.plan else 0,
            history=[SubscriptionEventResponse.model_validate(e) for e in sub.events],
        )

    async def create_subscription(
        self, payload: SubscriptionCreateRequest
    ) -> SubscriptionDetailResponse:
        org = await self.repo.get_organisation(str(payload.organisation_id))
        if org is None:
            raise NotFoundException("Organisation not found.")
        plan = await self.repo.get_plan(str(payload.plan_id))
        if plan is None:
            raise NotFoundException("Plan not found.")

        now = utc_now()
        active_existing = next(
            (
                s
                for s in getattr(org, "subscriptions", [])
                if s.status in ("Active", "Trial", "Expiring Soon") and s.expires_at >= now
            ),
            None,
        )
        if active_existing is not None:
            raise BusinessRuleException(
                f"Organisation already has an active {active_existing.status.lower()} "
                f"subscription ({active_existing.code}) until "
                f"{active_existing.expires_at.strftime('%d %b %Y')}. "
                "Use Renew or Change Plan instead.",
                error_code="ACTIVE_SUBSCRIPTION_EXISTS",
            )

        sub = Subscription(
            code=_short_code("SUB"),
            organisation_id=org.id,
            plan_id=plan.id,
            billing_cycle=payload.billing_cycle,
            started_at=now,
            expires_at=now + timedelta(days=payload.duration_days),
            grace_period_days=payload.grace_period_days,
            payment_status="Not due" if payload.is_trial else "Pending",
            status="Trial" if payload.is_trial else "Active",
            purchased_centres=(
                payload.purchased_centres if plan.pricing_model == "Per-Centre" else None
            ),
        )
        if org.status != "Suspended":
            org.status = "Trial" if payload.is_trial else "Active"
        self.session.add(sub)
        await self.session.flush()
        self.session.add(
            SubscriptionEvent(
                subscription_id=sub.id,
                event="Trial started" if payload.is_trial else "Subscription assigned",
                amount=None,
                reference=sub.code,
                status="Completed",
            )
        )
        await self.session.commit()
        return await self.get_subscription(str(sub.id))

    async def renew_subscription(self, identifier: str) -> SubscriptionDetailResponse:
        sub = await self.repo.get_subscription(identifier)
        if sub is None:
            raise NotFoundException("Subscription not found.")
        days = 365 if sub.billing_cycle == "Yearly" else 30
        base = max(sub.expires_at, utc_now())
        sub.expires_at = base + timedelta(days=days)
        sub.status = "Active"
        if sub.organisation is not None and sub.organisation.status != "Suspended":
            sub.organisation.status = "Active"
        self.session.add(
            SubscriptionEvent(
                subscription_id=sub.id,
                event="Subscription renewed",
                amount=None,
                reference=sub.code,
                status="Completed",
            )
        )
        await self.session.commit()
        return await self.get_subscription(str(sub.id))

    async def cancel_subscription(self, identifier: str) -> SubscriptionDetailResponse:
        sub = await self.repo.get_subscription(identifier)
        if sub is None:
            raise NotFoundException("Subscription not found.")
        sub.status = "Cancelled"
        self.session.add(
            SubscriptionEvent(
                subscription_id=sub.id,
                event="Subscription cancelled",
                amount=None,
                reference=sub.code,
                status="Completed",
            )
        )
        await self.session.commit()
        return await self.get_subscription(str(sub.id))

    async def extend_subscription(
        self, identifier: str, payload: ExtendSubscriptionRequest
    ) -> SubscriptionDetailResponse:
        sub = await self.repo.get_subscription(identifier)
        if sub is None:
            raise NotFoundException("Subscription not found.")
        base = max(sub.expires_at, utc_now())
        sub.expires_at = base + timedelta(days=payload.days)
        if sub.status == "Expired":
            sub.status = "Active"
            if sub.organisation is not None and sub.organisation.status == "Expired":
                sub.organisation.status = "Active"
        self.session.add(
            SubscriptionEvent(
                subscription_id=sub.id,
                event=f"Validity extended by {payload.days} days",
                amount=None,
                reference=sub.code,
                status="Completed",
            )
        )
        await self.session.commit()
        return await self.get_subscription(str(sub.id))

    async def change_subscription_plan(
        self, identifier: str, payload: ChangePlanRequest
    ) -> SubscriptionDetailResponse:
        sub = await self.repo.get_subscription(identifier)
        if sub is None:
            raise NotFoundException("Subscription not found.")
        plan = await self.repo.get_plan(str(payload.plan_id))
        if plan is None:
            raise NotFoundException("Plan not found.")

        centres_used = len(sub.organisation.centres) if sub.organisation else 0
        new_centres_limit = (
            (payload.purchased_centres or sub.purchased_centres or max(1, centres_used))
            if plan.pricing_model == "Per-Centre"
            else plan.max_centres
        )
        if centres_used > new_centres_limit:
            raise BusinessRuleException(
                f"Cannot switch to '{plan.name}': organisation currently has {centres_used} "
                f"centres, which exceeds the plan limit of {new_centres_limit}.",
                error_code="CENTRE_LIMIT_EXCEEDED",
            )

        now = utc_now()
        old_plan = sub.plan
        old_plan_name = old_plan.name if old_plan else "Previous Plan"
        old_cycle = sub.billing_cycle
        new_cycle = payload.billing_cycle or old_cycle

        old_rate = (
            float((old_plan.yearly_price if old_cycle == "Yearly" else old_plan.monthly_price) or 0)
            if old_plan
            else 0.0
        )
        old_mult = (
            max(1, sub.purchased_centres or centres_used)
            if old_plan and old_plan.pricing_model == "Per-Centre"
            else 1
        )
        old_total = old_rate * old_mult

        new_rate = float((plan.yearly_price if new_cycle == "Yearly" else plan.monthly_price) or 0)
        new_mult = (
            max(1, payload.purchased_centres or sub.purchased_centres or centres_used)
            if plan.pricing_model == "Per-Centre"
            else 1
        )
        new_total = new_rate * new_mult

        sub.plan_id = plan.id
        if payload.billing_cycle is not None:
            sub.billing_cycle = payload.billing_cycle
        if plan.pricing_model == "Per-Centre":
            if payload.purchased_centres is not None:
                sub.purchased_centres = payload.purchased_centres
        else:
            sub.purchased_centres = None

        old_days = 365 if old_cycle == "Yearly" else 30
        new_days = 365 if new_cycle == "Yearly" else 30
        old_daily_rate = old_total / old_days if old_days > 0 else 0.0
        new_daily_rate = new_total / new_days if new_days > 0 else 0.0

        event_note = f"Plan changed from {old_plan_name} to {plan.name}"
        refund_amount: int | None = None
        remaining_days = (
            max(0, (sub.expires_at.date() - now.date()).days) if sub.expires_at > now else 0
        )
        remaining_credit = old_total * (remaining_days / old_days) if old_days > 0 else 0.0

        if (
            old_cycle == "Yearly"
            and new_cycle == "Monthly"
            and new_total > 0
            and sub.expires_at > now
        ):
            if payload.refund_difference:
                sub.expires_at = now + timedelta(days=30)
                refund_amount = max(0, round(remaining_credit - new_total))
                event_note = (
                    f"Switched from {old_plan_name} (Yearly) to {plan.name} (Monthly, 30 days; "
                    f"refund ₹{refund_amount})"
                )
            else:
                converted_days = max(30, round(remaining_credit / new_daily_rate))
                sub.expires_at = now + timedelta(days=converted_days)
                event_note = (
                    f"Switched from {old_plan_name} (Yearly) to {plan.name} (Monthly; "
                    f"validity set to {converted_days} days from remaining credit)"
                )
        elif old_cycle == "Monthly" and new_cycle == "Yearly" and sub.expires_at > now:
            sub.expires_at = now + timedelta(days=365)
            event_note = (
                f"Switched from {old_plan_name} (Monthly) to {plan.name} (Yearly, 365 days)"
            )
        elif new_daily_rate < old_daily_rate and new_total > 0 and sub.expires_at > now:
            if payload.refund_difference:
                new_remaining_cost = new_total * (remaining_days / new_days)
                refund_amount = max(0, round(remaining_credit - new_remaining_cost))
                event_note = (
                    f"Plan downgraded from {old_plan_name} to {plan.name} (refund ₹{refund_amount})"
                )
            else:
                converted_days = max(remaining_days, round(remaining_credit / new_daily_rate))
                sub.expires_at = now + timedelta(days=converted_days)
                event_note = (
                    f"Plan downgraded from {old_plan_name} to {plan.name} "
                    f"(validity adjusted to {converted_days} days from remaining credit)"
                )

        self.session.add(
            SubscriptionEvent(
                subscription_id=sub.id,
                event=event_note,
                amount=None,
                reference=sub.code,
                status="Completed",
            )
        )
        if refund_amount is not None and refund_amount > 0:
            self.session.add(
                SubscriptionEvent(
                    subscription_id=sub.id,
                    event="Refund issued (plan downgrade)",
                    amount=Decimal(refund_amount),
                    reference=f"REF-{sub.code}",
                    status="Refunded",
                )
            )
        if payload.payment_amount is not None and payload.payment_amount > 0:
            sub.payment_status = "Verified"
            ref = (
                payload.payment_reference.strip()
                if payload.payment_reference and payload.payment_reference.strip()
                else sub.code
            )
            self.session.add(
                SubscriptionEvent(
                    subscription_id=sub.id,
                    event="Payment verified (plan upgrade)",
                    amount=Decimal(payload.payment_amount),
                    reference=ref,
                    status="Verified",
                )
            )
        await self.session.commit()
        return await self.get_subscription(str(sub.id))

    async def record_payment(
        self, identifier: str, payload: RecordPaymentRequest
    ) -> SubscriptionDetailResponse:
        sub = await self.repo.get_subscription(identifier)
        if sub is None:
            raise NotFoundException("Subscription not found.")
        sub.payment_status = "Verified"
        self.session.add(
            SubscriptionEvent(
                subscription_id=sub.id,
                event="Payment verified",
                amount=Decimal(payload.amount),
                reference=payload.reference.strip(),
                status="Verified",
            )
        )
        await self.session.commit()
        return await self.get_subscription(str(sub.id))

    # --- Overview & Reports ---
    async def get_overview(self) -> OverviewResponse:
        metrics = await self.repo.get_overview_metrics()
        breakdown_map = metrics["breakdown_map"]
        breakdown = [
            SubscriptionBreakdownItem(label="Active", count=breakdown_map.get("Active", 0)),
            SubscriptionBreakdownItem(label="Trial", count=breakdown_map.get("Trial", 0)),
            SubscriptionBreakdownItem(label="Expired", count=breakdown_map.get("Expired", 0)),
            SubscriptionBreakdownItem(label="Suspended", count=breakdown_map.get("Cancelled", 0)),
        ]
        return OverviewResponse(
            total_organisations=metrics["total_organisations"],
            active_centres=metrics["active_centres"],
            mrr=metrics["mrr"],
            expiring_subscriptions=metrics["expiring_subscriptions"],
            growth_series=[],
            subscription_breakdown=breakdown,
            recent_organisations=[self._map_org_summary(o) for o in metrics["recent_orgs"]],
        )

    async def get_reports(self, plan_filter: str | None = None) -> ReportsResponse:
        metrics = await self.repo.get_reports_metrics(plan_filter=plan_filter)
        plans: list[Plan] = metrics["plans"]
        subs: list[Subscription] = metrics["subs"]

        perf_rows: list[PlanPerformanceRow] = []
        total_subs = 0
        total_collections = 0.0
        total_mrr = 0.0

        for plan in plans:
            if plan.status == "Archived":
                continue
            if plan_filter and plan_filter != "All Plans" and plan.name != plan_filter:
                continue

            plan_subs = [s for s in subs if s.plan_id == plan.id]
            active_count = sum(1 for s in plan_subs if s.status in ("Active", "Expiring Soon"))
            plan_mrr = active_count * float(plan.monthly_price or 0)
            plan_collections = sum(
                float(ev.amount)
                for s in plan_subs
                for ev in s.events
                if ev.amount is not None
                and ev.status == "Verified"
                and "refund" not in ev.event.lower()
            )
            total_subs += active_count
            total_collections += plan_collections
            total_mrr += plan_mrr

            perf_rows.append(
                PlanPerformanceRow(
                    plan=plan.name,
                    active_subscribers=active_count,
                    actual_collections=round(plan_collections, 2),
                    mrr=round(plan_mrr, 2),
                    trial_conversion_pct=0,
                    renewal_rate_pct=0,
                )
            )

        if perf_rows:
            perf_rows.append(
                PlanPerformanceRow(
                    plan="Total",
                    active_subscribers=total_subs,
                    actual_collections=round(total_collections, 2),
                    mrr=round(total_mrr, 2),
                    trial_conversion_pct=0,
                    renewal_rate_pct=0,
                    is_total=True,
                )
            )

        return ReportsResponse(
            actual_collections=metrics["actual_collections"],
            mrr=metrics["mrr"],
            arr=metrics["arr"],
            refunds=metrics["refunds"],
            trend_series=[],
            plan_performance=perf_rows,
        )

    # --- Settings ---
    async def list_settings(self) -> list[PlatformSettingSectionResponse]:
        rows = await self.repo.list_settings()
        return [
            PlatformSettingSectionResponse(
                section_key=r.section_key,
                data=r.data,
                updated_at=r.updated_at,
            )
            for r in rows
        ]

    async def upsert_setting(
        self, section_key: str, payload: PlatformSettingUpdateRequest
    ) -> PlatformSettingSectionResponse:
        existing = await self.repo.get_setting(section_key)
        if existing is None:
            existing = PlatformSetting(section_key=section_key, data=payload.data)
            self.session.add(existing)
        else:
            existing.data = payload.data
        await self.session.commit()
        await self.session.refresh(existing)
        return PlatformSettingSectionResponse(
            section_key=existing.section_key,
            data=existing.data,
            updated_at=existing.updated_at,
        )

    # --- Multi-Owner Management ---
    @staticmethod
    def _map_owner_row(row: OrganisationOwner) -> OrganisationOwnerResponse:
        assert row.user is not None
        return OrganisationOwnerResponse(
            user_id=row.user_id,
            name=row.user.name,
            phone=row.user.phone,
            email=row.user.email,
            is_primary=row.is_primary,
            is_active=row.is_active,
            created_at=row.created_at,
        )

    async def list_organisation_owners(self, identifier: str) -> list[OrganisationOwnerResponse]:
        org = await self.repo.get_organisation(identifier)
        if org is None:
            raise NotFoundException("Organisation not found.")
        rows = await self.repo.list_org_owners(org.id)
        return [self._map_owner_row(r) for r in rows if r.user is not None]

    async def add_organisation_owner(
        self,
        identifier: str,
        payload: OrganisationOwnerCreateRequest,
    ) -> OrganisationOwnerResponse:
        org = await self.repo.get_organisation(identifier)
        if org is None:
            raise NotFoundException("Organisation not found.")

        clean_phone = payload.phone.strip()
        if await self.user_repo.get_by_phone(clean_phone) is not None:
            raise DuplicateRecordException("A user with this phone number already exists.")

        normalized_email = payload.email.strip().lower() if payload.email else None
        if normalized_email and await self.user_repo.get_by_email(normalized_email) is not None:
            raise DuplicateRecordException("A user with this email already exists.")

        existing_rows = await self.repo.list_org_owners(org.id)
        make_primary = payload.is_primary or len(existing_rows) == 0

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

        if make_primary:
            for r in existing_rows:
                r.is_primary = False
            org.owner_user_id = new_user.id
            org.owner_name = new_user.name
            org.owner_phone = new_user.phone

        mapping = OrganisationOwner(
            organisation_id=org.id,
            user_id=new_user.id,
            is_primary=make_primary,
            is_active=True,
        )
        self.session.add(mapping)
        await self.session.commit()
        refreshed = await self.repo.get_org_owner(org.id, new_user.id)
        assert refreshed is not None
        return self._map_owner_row(refreshed)

    async def update_organisation_owner(
        self,
        identifier: str,
        user_id: uuid.UUID,
        payload: OrganisationOwnerUpdateRequest,
    ) -> OrganisationOwnerResponse:
        org = await self.repo.get_organisation(identifier)
        if org is None:
            raise NotFoundException("Organisation not found.")

        rows = await self.repo.list_org_owners(org.id)
        target = next((r for r in rows if r.user_id == user_id), None)
        if target is None or target.user is None:
            raise NotFoundException("Owner not found for this organisation.")

        if payload.is_primary is True:
            for r in rows:
                r.is_primary = r.user_id == user_id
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
                active_others = sum(1 for r in rows if r.user_id != user_id and r.is_active)
                if active_others == 0:
                    raise BusinessRuleException(
                        "An organisation must have at least one active owner."
                    )
            target.is_active = payload.is_active
            if not target.user.is_superadmin:
                target.user.is_active = payload.is_active and org.status != "Suspended"

        await self.session.commit()
        refreshed = await self.repo.get_org_owner(org.id, user_id)
        assert refreshed is not None
        return self._map_owner_row(refreshed)

    # --- Shareable Centre Onboarding Link ---
    async def manage_centre_onboarding_link(
        self,
        identifier: str,
        payload: CentreOnboardingLinkRequest,
    ) -> CentreOnboardingLinkResponse:
        org = await self.repo.get_organisation(identifier)
        if org is None:
            raise NotFoundException("Organisation not found.")

        if payload.regenerate or not org.centre_invite_token:
            token = secrets.token_urlsafe(24)
            while await self.repo.get_organisation_by_invite_token(token) is not None:
                token = secrets.token_urlsafe(24)
            org.centre_invite_token = token

        if payload.enabled is not None:
            org.centre_invite_enabled = payload.enabled

        await self.session.commit()
        await self.session.refresh(org)

        sorted_subs = sorted(org.subscriptions, key=lambda s: s.created_at, reverse=True)
        latest_sub = sorted_subs[0] if sorted_subs else None
        centres_limit = self._effective_centres_limit(latest_sub)

        return CentreOnboardingLinkResponse(
            organisation_id=org.id,
            organisation_name=org.name,
            token=org.centre_invite_token or "",
            enabled=org.centre_invite_enabled,
            centres_used=len(org.centres),
            centres_limit=centres_limit,
        )

    def _evaluate_onboarding_access(
        self, org: Organisation
    ) -> tuple[bool, str | None, str | None, int, int]:
        sorted_subs = sorted(org.subscriptions, key=lambda s: s.created_at, reverse=True)
        latest_sub = sorted_subs[0] if sorted_subs else None
        plan_name = latest_sub.plan.name if latest_sub and latest_sub.plan else None
        centres_used = len(org.centres)
        centres_limit = self._effective_centres_limit(latest_sub)
        now = utc_now()

        if not org.centre_invite_enabled:
            return (
                False,
                "This centre onboarding link has been disabled by the administrator.",
                plan_name,
                centres_used,
                centres_limit,
            )
        if org.status not in ("Active", "Trial"):
            return (
                False,
                f"Organisation '{org.name}' is currently {org.status}.",
                plan_name,
                centres_used,
                centres_limit,
            )
        if (
            latest_sub is None
            or latest_sub.status not in ("Active", "Trial", "Expiring Soon")
            or latest_sub.expires_at < now
        ):
            return (
                False,
                "No active subscription found for this organisation. "
                "Please contact your administrator.",
                plan_name,
                centres_used,
                centres_limit,
            )
        if centres_limit <= 0 or centres_used >= centres_limit:
            return (
                False,
                f"Centre limit reached ({centres_used}/{centres_limit} centres used). "
                "Upgrade your plan or contact SuperAdmin to add more centres.",
                plan_name,
                centres_used,
                centres_limit,
            )
        return True, None, plan_name, centres_used, centres_limit

    async def get_public_onboarding_info(self, token: str) -> PublicCentreOnboardingInfoResponse:
        org = await self.repo.get_organisation_by_invite_token(token.strip())
        if org is None:
            raise NotFoundException("Invalid or expired centre onboarding link.")

        can_create, blocked_reason, plan_name, centres_used, centres_limit = (
            self._evaluate_onboarding_access(org)
        )
        return PublicCentreOnboardingInfoResponse(
            organisation_name=org.name,
            organisation_code=org.code,
            owner_name=org.owner_name,
            plan_name=plan_name,
            centres_used=centres_used,
            centres_limit=centres_limit,
            remaining_slots=max(0, centres_limit - centres_used),
            can_create=can_create,
            blocked_reason=blocked_reason,
            existing_centres=[
                PublicCentreOnboardingCentreItem(
                    id=c.id,
                    code=c.code,
                    name=c.name,
                    district=c.district,
                )
                for c in sorted(org.centres, key=lambda item: item.created_at)
            ],
        )

    async def ensure_public_onboarding_token_valid(self, token: str) -> Organisation:
        org = await self.repo.get_organisation_by_invite_token(token.strip())
        if org is None:
            raise NotFoundException("Invalid or expired centre onboarding link.")
        if not org.centre_invite_enabled or org.status not in ("Active", "Trial"):
            raise BusinessRuleException(
                "This centre onboarding link is currently unavailable.",
                error_code="ONBOARDING_LINK_DISABLED",
            )
        return org

    async def create_public_onboarding_centre(
        self,
        token: str,
        payload: PublicCentreOnboardingCreateRequest,
    ) -> PublicCentreOnboardingCreateResponse:
        org = await self.repo.get_organisation_by_invite_token(token.strip(), for_update=True)
        if org is None:
            raise NotFoundException("Invalid or expired centre onboarding link.")

        can_create, blocked_reason, _, centres_used, centres_limit = (
            self._evaluate_onboarding_access(org)
        )
        if not can_create:
            raise BusinessRuleException(
                blocked_reason or "Cannot create centre with this link.",
                error_code="CENTRE_LIMIT_REACHED",
            )

        if payload.code and payload.code.strip():
            code = payload.code.strip().upper()
            if await self.repo.get_centre_by_code(code) is not None:
                raise DuplicateRecordException(f"Centre code '{code}' is already in use.")
        else:
            seq = centres_used + 1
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

        new_used = centres_used + 1
        return PublicCentreOnboardingCreateResponse(
            centre=PublicCentreOnboardingCentreItem(
                id=centre.id,
                code=centre.code,
                name=centre.name,
                district=centre.district,
            ),
            centres_used=new_used,
            centres_limit=centres_limit,
            remaining_slots=max(0, centres_limit - new_used),
        )
