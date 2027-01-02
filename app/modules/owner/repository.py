"""Database repository for Organisation Owner queries."""

import re
import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.utils import utc_now
from app.modules.owner.models import (
    BillRecord,
    CustomerProfile,
    DailyClosing,
    FinanceTransaction,
    InsuranceEnquiry,
    InsurancePolicy,
    OwnerSetting,
    PucRecord,
)
from app.modules.superadmin.models import (
    Centre,
    CentreStaff,
    Organisation,
    OrganisationOwner,
    Subscription,
)
from app.modules.users.models import User


class OwnerRepository:
    """Encapsulates PostgreSQL queries scoped to an organisation owner."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned_organisation(self, user_id: uuid.UUID) -> Organisation | None:
        """Fetch the organisation owned by or assigned via active CentreStaff to the user."""
        stmt = (
            select(Organisation)
            .where(Organisation.owner_user_id == user_id)
            .options(selectinload(Organisation.centres))
        )
        org = (await self.session.execute(stmt)).scalar_one_or_none()
        if org is not None:
            return org

        co_owner_stmt = (
            select(Organisation)
            .join(OrganisationOwner, OrganisationOwner.organisation_id == Organisation.id)
            .where(
                OrganisationOwner.user_id == user_id,
                OrganisationOwner.is_active.is_(True),
            )
            .options(selectinload(Organisation.centres))
            .limit(1)
        )
        org = (await self.session.execute(co_owner_stmt)).scalar_one_or_none()
        if org is not None:
            return org

        staff_stmt = (
            select(Organisation)
            .join(Centre, Centre.organisation_id == Organisation.id)
            .join(CentreStaff, CentreStaff.centre_id == Centre.id)
            .where(
                CentreStaff.user_id == user_id,
                CentreStaff.is_active.is_(True),
            )
            .options(selectinload(Organisation.centres))
            .limit(1)
        )
        return (await self.session.execute(staff_stmt)).scalar_one_or_none()

    async def get_desk_access_for_user(self, user: User) -> tuple[str | None, list[uuid.UUID]]:
        """Resolve (desk_role, assigned_centre_ids) for a non-superadmin user."""
        if user.is_superadmin:
            return None, []

        owner_stmt = (
            select(Organisation)
            .where(Organisation.owner_user_id == user.id)
            .options(selectinload(Organisation.centres))
        )
        org = (await self.session.execute(owner_stmt)).scalar_one_or_none()
        if org is None:
            co_owner_stmt = (
                select(Organisation)
                .join(OrganisationOwner, OrganisationOwner.organisation_id == Organisation.id)
                .where(
                    OrganisationOwner.user_id == user.id,
                    OrganisationOwner.is_active.is_(True),
                )
                .options(selectinload(Organisation.centres))
                .limit(1)
            )
            org = (await self.session.execute(co_owner_stmt)).scalar_one_or_none()
        if org is not None:
            return "Owner", [c.id for c in org.centres]

        staff_rows = (
            (
                await self.session.execute(
                    select(CentreStaff).where(
                        CentreStaff.user_id == user.id,
                        CentreStaff.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        if not staff_rows:
            return None, []

        roles = {row.role for row in staff_rows}
        desk_role = "Manager" if "Manager" in roles else "Operator"
        return desk_role, [row.centre_id for row in staff_rows]

    async def get_staff_can_renew_insurance(self, user: User) -> bool:
        """Return whether a staff user is permitted to renew/issue insurance policies."""
        if user.is_superadmin:
            return False
        org_stmt = select(Organisation.id).where(Organisation.owner_user_id == user.id)
        if (await self.session.execute(org_stmt)).scalar_one_or_none() is not None:
            return True
        co_owner_stmt = select(OrganisationOwner.id).where(
            OrganisationOwner.user_id == user.id,
            OrganisationOwner.is_active.is_(True),
        )
        if (await self.session.execute(co_owner_stmt)).scalar_one_or_none() is not None:
            return True
        staff_rows = (
            (
                await self.session.execute(
                    select(CentreStaff).where(
                        CentreStaff.user_id == user.id,
                        CentreStaff.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        if not staff_rows:
            return False
        if any(row.role == "Manager" for row in staff_rows):
            return True
        return any(bool(row.can_renew_insurance) for row in staff_rows)

    async def list_org_owners(self, organisation_id: uuid.UUID) -> list[OrganisationOwner]:
        """List all owner records for an organisation."""
        stmt = (
            select(OrganisationOwner)
            .where(OrganisationOwner.organisation_id == organisation_id)
            .options(selectinload(OrganisationOwner.user))
            .order_by(OrganisationOwner.is_primary.desc(), OrganisationOwner.created_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_org_owner(
        self, organisation_id: uuid.UUID, user_id: uuid.UUID
    ) -> OrganisationOwner | None:
        """Fetch a specific owner mapping for an organisation."""
        stmt = (
            select(OrganisationOwner)
            .where(
                OrganisationOwner.organisation_id == organisation_id,
                OrganisationOwner.user_id == user_id,
            )
            .options(selectinload(OrganisationOwner.user))
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_owned_centre(
        self, organisation_id: uuid.UUID, centre_id: uuid.UUID
    ) -> Centre | None:
        """Fetch a centre only if it belongs to the specified organisation."""
        stmt = select(Centre).where(
            Centre.id == centre_id,
            Centre.organisation_id == organisation_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_overview_stats(
        self,
        organisation_id: uuid.UUID,
        *,
        centre_id: uuid.UUID | None = None,
        start_dt: datetime | None = None,
        end_dt: datetime | None = None,
    ) -> dict:
        """Compute live PUC test KPIs and recent records for the owner's organisation."""
        base_filters = [PucRecord.organisation_id == organisation_id]
        if centre_id is not None:
            base_filters.append(PucRecord.centre_id == centre_id)

        filters = list(base_filters)
        if start_dt is not None:
            filters.append(PucRecord.tested_at >= start_dt)
        if end_dt is not None:
            filters.append(PucRecord.tested_at <= end_dt)

        tests_count = (
            await self.session.execute(select(func.count(PucRecord.id)).where(*filters))
        ).scalar_one()

        passed_count = (
            await self.session.execute(
                select(func.count(PucRecord.id)).where(*filters, PucRecord.status == "Passed")
            )
        ).scalar_one()

        collections_raw = (
            await self.session.execute(
                select(func.coalesce(func.sum(PucRecord.test_fee), 0)).where(*filters)
            )
        ).scalar_one()

        now = utc_now()
        in_30_days = now + timedelta(days=30)
        renewals_due = (
            await self.session.execute(
                select(func.count(PucRecord.id)).where(
                    *filters,
                    PucRecord.valid_until.is_not(None),
                    PucRecord.valid_until >= now,
                    PucRecord.valid_until <= in_30_days,
                )
            )
        ).scalar_one()

        recent = list(
            (
                await self.session.execute(
                    select(PucRecord)
                    .where(*filters)
                    .options(selectinload(PucRecord.centre))
                    .order_by(PucRecord.tested_at.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )

        pass_rate = round((passed_count / tests_count) * 100, 1) if tests_count > 0 else 0.0
        collections_total = float(collections_raw or 0)

        return {
            "tests_count": tests_count,
            "pass_rate_pct": pass_rate,
            "collections_total": round(collections_total, 2),
            "renewals_due_count": renewals_due,
            "surplus_total": round(collections_total, 2),
            "recent": recent,
        }

    async def list_puc_records(
        self,
        organisation_id: uuid.UUID,
        *,
        search: str | None = None,
        centre_id: uuid.UUID | None = None,
        status: str | None = None,
        date_range: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> tuple[list[PucRecord], int]:
        """List paginated and filtered PUC test records for the organisation."""
        filters = [PucRecord.organisation_id == organisation_id]
        if centre_id is not None:
            filters.append(PucRecord.centre_id == centre_id)
        if status and status != "ALL":
            filters.append(PucRecord.status == status)
        if search and search.strip():
            raw = search.strip()
            term = f"%{raw}%"
            compact = re.sub(r"[^A-Z0-9]", "", raw.upper())
            compact_term = f"%{compact}%" if compact else term
            filters.append(
                or_(
                    PucRecord.rc_number.ilike(term),
                    PucRecord.rc_number.ilike(compact_term),
                    PucRecord.customer_name.ilike(term),
                    PucRecord.customer_phone.ilike(term),
                    PucRecord.certificate_number.ilike(term),
                )
            )
        if date_range:
            now = utc_now()
            if date_range == "today":
                start = now.replace(hour=0, minute=0, second=0, microsecond=0)
                filters.append(PucRecord.tested_at >= start)
            elif date_range == "last_7_days":
                filters.append(PucRecord.tested_at >= now - timedelta(days=7))
            elif date_range == "last_30_days":
                filters.append(PucRecord.tested_at >= now - timedelta(days=30))
            elif date_range == "this_month":
                start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                filters.append(PucRecord.tested_at >= start)

        total = (
            await self.session.execute(select(func.count(PucRecord.id)).where(*filters))
        ).scalar_one()

        offset = (page - 1) * page_size
        rows = list(
            (
                await self.session.execute(
                    select(PucRecord)
                    .where(*filters)
                    .options(selectinload(PucRecord.centre))
                    .order_by(PucRecord.tested_at.desc())
                    .offset(offset)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_owned_record(
        self, organisation_id: uuid.UUID, record_id: uuid.UUID
    ) -> PucRecord | None:
        """Fetch a single PUC record if it belongs to the owner's organisation."""
        stmt = (
            select(PucRecord)
            .where(PucRecord.id == record_id, PucRecord.organisation_id == organisation_id)
            .options(selectinload(PucRecord.centre))
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_owned_centres(
        self,
        organisation_id: uuid.UUID,
        *,
        search: str | None = None,
        status: str | None = None,
    ) -> tuple[list[Centre], int, int, int]:
        """List centres for an organisation with tab counts and filters."""
        base_filter = [Centre.organisation_id == organisation_id]

        total_count = (
            await self.session.execute(select(func.count(Centre.id)).where(*base_filter))
        ).scalar_one()
        active_count = (
            await self.session.execute(
                select(func.count(Centre.id)).where(*base_filter, Centre.status == "Active")
            )
        ).scalar_one()
        inactive_count = (
            await self.session.execute(
                select(func.count(Centre.id)).where(*base_filter, Centre.status == "Inactive")
            )
        ).scalar_one()

        filters = list(base_filter)
        if status and status != "ALL":
            filters.append(Centre.status == status)
        if search and search.strip():
            term = f"%{search.strip()}%"
            filters.append(
                or_(
                    Centre.name.ilike(term),
                    Centre.code.ilike(term),
                    Centre.district.ilike(term),
                    Centre.address.ilike(term),
                )
            )

        rows = list(
            (
                await self.session.execute(
                    select(Centre)
                    .where(*filters)
                    .options(selectinload(Centre.staff_assignments))
                    .order_by(Centre.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return rows, total_count, active_count, inactive_count

    async def get_centre_by_code(self, code: str) -> Centre | None:
        """Check if a centre code already exists globally."""
        stmt = select(Centre).where(Centre.code == code)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_org_staff_assignments(self, organisation_id: uuid.UUID) -> list[CentreStaff]:
        """Fetch all centre staff assignments belonging to an organisation."""
        stmt = (
            select(CentreStaff)
            .join(Centre, CentreStaff.centre_id == Centre.id)
            .where(Centre.organisation_id == organisation_id)
            .options(
                selectinload(CentreStaff.user),
                selectinload(CentreStaff.centre),
            )
            .order_by(CentreStaff.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_user_by_phone(self, phone: str) -> User | None:
        """Look up a user by phone number."""
        stmt = select(User).where(User.phone == phone)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        """Look up a user by ID."""
        stmt = select(User).where(User.id == user_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_records_for_reports(
        self,
        organisation_id: uuid.UUID,
        *,
        centre_id: uuid.UUID | None = None,
        date_range: str | None = None,
    ) -> list[PucRecord]:
        """Fetch PUC records for reports aggregation."""
        filters = [PucRecord.organisation_id == organisation_id]
        if centre_id is not None:
            filters.append(PucRecord.centre_id == centre_id)
        if date_range:
            now = utc_now()
            if date_range == "this_month":
                filters.append(
                    PucRecord.tested_at
                    >= now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                )
            elif date_range == "last_30_days":
                filters.append(PucRecord.tested_at >= now - timedelta(days=30))
            elif date_range == "last_6_months":
                filters.append(PucRecord.tested_at >= now - timedelta(days=180))

        stmt = (
            select(PucRecord)
            .where(*filters)
            .options(selectinload(PucRecord.centre))
            .order_by(PucRecord.tested_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_finance_transactions(
        self,
        organisation_id: uuid.UUID,
        *,
        centre_id: uuid.UUID | None = None,
    ) -> list[FinanceTransaction]:
        """List manual income/expense transactions for an organisation."""
        filters = [FinanceTransaction.organisation_id == organisation_id]
        if centre_id is not None:
            filters.append(FinanceTransaction.centre_id == centre_id)

        stmt = (
            select(FinanceTransaction)
            .where(*filters)
            .options(selectinload(FinanceTransaction.centre))
            .order_by(FinanceTransaction.occurred_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_owned_finance_transaction(
        self, organisation_id: uuid.UUID, tx_id: uuid.UUID
    ) -> FinanceTransaction | None:
        """Fetch a manual finance transaction if it belongs to the organisation."""
        stmt = select(FinanceTransaction).where(
            FinanceTransaction.id == tx_id,
            FinanceTransaction.organisation_id == organisation_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_daily_closing(
        self, centre_id: uuid.UUID, closing_date: date
    ) -> DailyClosing | None:
        """Fetch an existing daily closing record for a centre and date."""
        stmt = select(DailyClosing).where(
            DailyClosing.centre_id == centre_id,
            DailyClosing.closing_date == closing_date,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_previous_closing(
        self, centre_id: uuid.UUID, closing_date: date
    ) -> DailyClosing | None:
        """Fetch the most recent closing before closing_date to carry forward opening balance."""
        stmt = (
            select(DailyClosing)
            .where(
                DailyClosing.centre_id == centre_id,
                DailyClosing.closing_date < closing_date,
            )
            .order_by(DailyClosing.closing_date.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_day_cash_totals(
        self,
        organisation_id: uuid.UUID,
        centre_id: uuid.UUID,
        closing_date: date,
    ) -> dict[str, float]:
        """Compute cash/UPI/card collections and cash expenses for a single date."""
        day_start = datetime.combine(closing_date, time.min).astimezone()
        day_end = day_start + timedelta(days=1)

        puc_sum = (
            await self.session.execute(
                select(func.coalesce(func.sum(PucRecord.test_fee), 0)).where(
                    PucRecord.organisation_id == organisation_id,
                    PucRecord.centre_id == centre_id,
                    PucRecord.tested_at >= day_start,
                    PucRecord.tested_at < day_end,
                )
            )
        ).scalar_one()

        tx_rows = list(
            (
                await self.session.execute(
                    select(FinanceTransaction).where(
                        FinanceTransaction.organisation_id == organisation_id,
                        FinanceTransaction.centre_id == centre_id,
                        FinanceTransaction.occurred_at >= day_start,
                        FinanceTransaction.occurred_at < day_end,
                    )
                )
            )
            .scalars()
            .all()
        )

        cash_income = float(puc_sum or 0) + sum(
            float(t.amount) for t in tx_rows if t.tx_type == "Income" and t.payment_mode == "Cash"
        )
        upi_income = sum(
            float(t.amount) for t in tx_rows if t.tx_type == "Income" and t.payment_mode == "UPI"
        )
        card_income = sum(
            float(t.amount) for t in tx_rows if t.tx_type == "Income" and t.payment_mode == "Card"
        )
        cash_expenses = sum(
            float(t.amount) for t in tx_rows if t.tx_type == "Expense" and t.payment_mode == "Cash"
        )

        return {
            "cash_collections": round(cash_income, 2),
            "upi_collections": round(upi_income, 2),
            "card_collections": round(card_income, 2),
            "cash_expenses": round(cash_expenses, 2),
        }

    async def list_bills(
        self,
        organisation_id: uuid.UUID,
        *,
        search: str | None = None,
        centre_id: uuid.UUID | None = None,
        status: str | None = None,
        payment_mode: str | None = None,
        date_range: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """List paginated, filtered bills and compute KPIs/tab counts."""
        base_filter = [BillRecord.organisation_id == organisation_id]
        all_rows = list(
            (await self.session.execute(select(BillRecord).where(*base_filter))).scalars().all()
        )
        non_voided = [b for b in all_rows if b.status != "Voided"]
        total_billed = round(sum(float(b.billed_amount) for b in non_voided), 2)
        total_collected = round(sum(float(b.paid_amount) for b in non_voided), 2)
        total_outstanding = round(max(0.0, total_billed - total_collected), 2)

        all_count = len(all_rows)
        paid_count = sum(1 for b in all_rows if b.status == "Paid")
        partial_count = sum(1 for b in all_rows if b.status == "Partial")
        unpaid_count = sum(1 for b in all_rows if b.status == "Unpaid")
        voided_count = sum(1 for b in all_rows if b.status == "Voided")

        filters = list(base_filter)
        if centre_id is not None:
            filters.append(BillRecord.centre_id == centre_id)
        if status and status != "ALL":
            filters.append(BillRecord.status == status)
        if payment_mode and payment_mode != "ALL":
            filters.append(BillRecord.payment_mode == payment_mode)
        if search and search.strip():
            raw = search.strip()
            term = f"%{raw}%"
            compact = re.sub(r"[^A-Z0-9]", "", raw.upper())
            compact_term = f"%{compact}%" if compact else term
            filters.append(
                or_(
                    BillRecord.bill_number.ilike(term),
                    BillRecord.rc_number.ilike(term),
                    BillRecord.rc_number.ilike(compact_term),
                    BillRecord.customer_name.ilike(term),
                )
            )
        if date_range:
            now = utc_now()
            if date_range == "today":
                filters.append(
                    BillRecord.billed_at >= now.replace(hour=0, minute=0, second=0, microsecond=0)
                )
            elif date_range == "last_7_days":
                filters.append(BillRecord.billed_at >= now - timedelta(days=7))
            elif date_range == "last_30_days":
                filters.append(BillRecord.billed_at >= now - timedelta(days=30))
            elif date_range == "this_month":
                filters.append(
                    BillRecord.billed_at
                    >= now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                )

        total = (
            await self.session.execute(select(func.count(BillRecord.id)).where(*filters))
        ).scalar_one()

        offset = (page - 1) * page_size
        rows = list(
            (
                await self.session.execute(
                    select(BillRecord)
                    .where(*filters)
                    .options(selectinload(BillRecord.centre))
                    .order_by(BillRecord.billed_at.desc())
                    .offset(offset)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )

        return {
            "rows": rows,
            "total": total,
            "total_billed": total_billed,
            "total_collected": total_collected,
            "total_outstanding": total_outstanding,
            "all_count": all_count,
            "paid_count": paid_count,
            "partial_count": partial_count,
            "unpaid_count": unpaid_count,
            "voided_count": voided_count,
        }

    async def get_owned_bill(
        self, organisation_id: uuid.UUID, bill_id: uuid.UUID
    ) -> BillRecord | None:
        """Fetch a bill belonging to the owner's organisation."""
        stmt = (
            select(BillRecord)
            .where(BillRecord.id == bill_id, BillRecord.organisation_id == organisation_id)
            .options(selectinload(BillRecord.centre))
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_next_bill_number(self) -> str:
        """Generate sequential bill number like B-1001."""
        count = (await self.session.execute(select(func.count(BillRecord.id)))).scalar_one()
        seq = 1001 + count
        candidate = f"B-{seq}"
        while (
            await self.session.execute(
                select(BillRecord.id).where(BillRecord.bill_number == candidate)
            )
        ).scalar_one_or_none() is not None:
            seq += 1
            candidate = f"B-{seq}"
        return candidate

    async def list_customers(
        self,
        organisation_id: uuid.UUID,
        *,
        search: str | None = None,
        customer_type: str | None = None,
        centre_id: uuid.UUID | None = None,
        consent: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """List paginated, filtered customers with type tab counts and PUC vehicle stats."""
        base_filter = [CustomerProfile.organisation_id == organisation_id]
        all_rows = list(
            (await self.session.execute(select(CustomerProfile).where(*base_filter)))
            .scalars()
            .all()
        )
        all_count = len(all_rows)
        individual_count = sum(1 for c in all_rows if c.customer_type == "Individual")
        business_count = sum(1 for c in all_rows if c.customer_type == "Business")

        filters = list(base_filter)
        if customer_type and customer_type != "ALL":
            filters.append(CustomerProfile.customer_type == customer_type)
        if centre_id is not None:
            filters.append(CustomerProfile.centre_id == centre_id)
        if consent and consent != "ALL":
            filters.append(CustomerProfile.reminder_consent == consent)
        if search and search.strip():
            raw = search.strip()
            term = f"%{raw}%"
            compact = re.sub(r"[^A-Z0-9]", "", raw.upper())
            compact_term = f"%{compact}%" if compact else term
            filters.append(
                or_(
                    CustomerProfile.name.ilike(term),
                    CustomerProfile.phone.ilike(term),
                    CustomerProfile.linked_rc_numbers.ilike(term),
                    CustomerProfile.linked_rc_numbers.ilike(compact_term),
                )
            )

        total = (
            await self.session.execute(select(func.count(CustomerProfile.id)).where(*filters))
        ).scalar_one()

        offset = (page - 1) * page_size
        rows = list(
            (
                await self.session.execute(
                    select(CustomerProfile)
                    .where(*filters)
                    .options(selectinload(CustomerProfile.centre))
                    .order_by(CustomerProfile.created_at.desc())
                    .offset(offset)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )

        # Enrich with PUC records for linked vehicles and last test date
        puc_rows = list(
            (
                await self.session.execute(
                    select(PucRecord)
                    .where(PucRecord.organisation_id == organisation_id)
                    .order_by(PucRecord.tested_at.desc())
                )
            )
            .scalars()
            .all()
        )
        puc_by_phone: dict[str, list[PucRecord]] = {}
        for pr in puc_rows:
            puc_by_phone.setdefault(pr.customer_phone, []).append(pr)

        return {
            "rows": rows,
            "puc_by_phone": puc_by_phone,
            "all_count": all_count,
            "individual_count": individual_count,
            "business_count": business_count,
            "total": total,
        }

    async def get_owned_customer(
        self, organisation_id: uuid.UUID, customer_id: uuid.UUID
    ) -> CustomerProfile | None:
        """Fetch a customer profile belonging to the owner's organisation."""
        stmt = (
            select(CustomerProfile)
            .where(
                CustomerProfile.id == customer_id,
                CustomerProfile.organisation_id == organisation_id,
            )
            .options(selectinload(CustomerProfile.centre))
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_owned_record_by_certificate_number(
        self, organisation_id: uuid.UUID, certificate_number: str
    ) -> PucRecord | None:
        """Fetch an existing PUC record in the organisation by certificate number."""
        stmt = (
            select(PucRecord)
            .where(
                PucRecord.organisation_id == organisation_id,
                PucRecord.certificate_number.ilike(certificate_number.strip()),
            )
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_owned_customer_by_phone(
        self, organisation_id: uuid.UUID, phone: str
    ) -> CustomerProfile | None:
        """Fetch a customer profile in the organisation by normalized last-10-digit phone."""
        digits = "".join(ch for ch in phone if ch.isdigit())
        phone_filter = (
            CustomerProfile.phone.ilike(f"%{digits[-10:]}")
            if len(digits) >= 10
            else CustomerProfile.phone == phone
        )
        stmt = (
            select(CustomerProfile)
            .where(
                CustomerProfile.organisation_id == organisation_id,
                phone_filter,
            )
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def lookup_puc_history_by_phone(
        self, organisation_id: uuid.UUID, last10: str
    ) -> tuple[CustomerProfile | None, list[PucRecord]]:
        """Find customer profile and recent PUC records matching the last 10 phone digits."""
        suffix_pattern = f"%{last10}"
        customer = (
            await self.session.execute(
                select(CustomerProfile)
                .where(
                    CustomerProfile.organisation_id == organisation_id,
                    CustomerProfile.phone.ilike(suffix_pattern),
                )
                .order_by(CustomerProfile.updated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        records = list(
            (
                await self.session.execute(
                    select(PucRecord)
                    .where(
                        PucRecord.organisation_id == organisation_id,
                        PucRecord.customer_phone.ilike(suffix_pattern),
                    )
                    .order_by(PucRecord.tested_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return customer, records

    async def list_renewals(
        self,
        organisation_id: uuid.UUID,
        *,
        bucket: str = "due_today",
        search: str | None = None,
        centre_id: uuid.UUID | None = None,
        vehicle_type: str | None = None,
        followup_status: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """List PUC renewals grouped by expiry bucket with counts and filters."""
        now = utc_now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = today_start + timedelta(days=1)
        in_7_days = today_start + timedelta(days=7)
        in_30_days = today_start + timedelta(days=30)

        base_filters = [
            PucRecord.organisation_id == organisation_id,
            PucRecord.valid_until.is_not(None),
        ]
        if centre_id is not None:
            base_filters.append(PucRecord.centre_id == centre_id)

        all_rows = list(
            (
                await self.session.execute(
                    select(PucRecord)
                    .where(*base_filters)
                    .options(selectinload(PucRecord.centre))
                    .order_by(PucRecord.valid_until.asc())
                )
            )
            .scalars()
            .all()
        )

        def _in_bucket(rec: PucRecord, b: str) -> bool:
            vu = rec.valid_until
            if vu is None:
                return False
            if b == "renewed":
                return rec.followup_status == "Renewed"
            if rec.followup_status == "Renewed":
                return False
            if b == "due_today":
                return today_start <= vu < today_end
            if b == "next_7_days":
                return today_start <= vu < in_7_days
            if b == "next_30_days":
                return today_start <= vu <= in_30_days
            if b == "expired":
                return vu < today_start
            return True

        due_today_count = sum(1 for r in all_rows if _in_bucket(r, "due_today"))
        next_7_days_count = sum(1 for r in all_rows if _in_bucket(r, "next_7_days"))
        next_30_days_count = sum(1 for r in all_rows if _in_bucket(r, "next_30_days"))
        expired_count = sum(1 for r in all_rows if _in_bucket(r, "expired"))
        renewed_count = sum(1 for r in all_rows if _in_bucket(r, "renewed"))

        filtered = [r for r in all_rows if _in_bucket(r, bucket)]
        if vehicle_type and vehicle_type != "ALL":
            filtered = [r for r in filtered if r.vehicle_type == vehicle_type]
        if followup_status and followup_status != "ALL":
            filtered = [r for r in filtered if r.followup_status == followup_status]
        if search and search.strip():
            raw = search.strip()
            term = raw.lower()
            compact = re.sub(r"[^A-Z0-9]", "", raw.upper()).lower()
            filtered = [
                r
                for r in filtered
                if term in r.rc_number.lower()
                or (compact and compact in re.sub(r"[^A-Z0-9]", "", r.rc_number.upper()).lower())
                or term in r.customer_name.lower()
                or term in r.customer_phone.lower()
            ]

        total = len(filtered)
        offset = (page - 1) * page_size
        page_rows = filtered[offset : offset + page_size]

        return {
            "rows": page_rows,
            "total": total,
            "due_today_count": due_today_count,
            "next_7_days_count": next_7_days_count,
            "next_30_days_count": next_30_days_count,
            "expired_count": expired_count,
            "renewed_count": renewed_count,
        }

    async def list_owner_settings(self, organisation_id: uuid.UUID) -> list[OwnerSetting]:
        """Fetch all saved settings sections for an organisation."""
        stmt = select(OwnerSetting).where(OwnerSetting.organisation_id == organisation_id)
        return list((await self.session.execute(stmt)).scalars().all())

    async def upsert_owner_setting(
        self, organisation_id: uuid.UUID, section_key: str, data: dict
    ) -> OwnerSetting:
        """Create or update a settings section for an organisation."""
        stmt = select(OwnerSetting).where(
            OwnerSetting.organisation_id == organisation_id,
            OwnerSetting.section_key == section_key,
        )
        existing = (await self.session.execute(stmt)).scalar_one_or_none()
        if existing is not None:
            existing.data = data
            return existing
        created = OwnerSetting(
            organisation_id=organisation_id,
            section_key=section_key,
            data=data,
        )
        self.session.add(created)
        return created

    async def get_user_organisation(self, user_id: uuid.UUID) -> tuple[Organisation | None, bool]:
        """Resolve organisation for an owner or an assigned centre staff member."""
        owned = await self.get_owned_organisation(user_id)
        if owned is not None:
            return owned, True

        stmt = (
            select(Organisation)
            .join(Centre, Centre.organisation_id == Organisation.id)
            .join(CentreStaff, CentreStaff.centre_id == Centre.id)
            .where(CentreStaff.user_id == user_id, CentreStaff.is_active.is_(True))
            .options(selectinload(Organisation.centres))
            .limit(1)
        )
        staff_org = (await self.session.execute(stmt)).scalar_one_or_none()
        return staff_org, False

    async def get_superadmin_contact(self) -> User | None:
        """Fetch primary active Super Admin user for renewal support contact details."""
        stmt = (
            select(User)
            .where(User.is_superadmin.is_(True), User.is_active.is_(True))
            .order_by(User.created_at.asc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_latest_subscription(self, organisation_id: uuid.UUID) -> Subscription | None:
        """Fetch the latest subscription for an organisation."""
        stmt = (
            select(Subscription)
            .where(Subscription.organisation_id == organisation_id)
            .options(selectinload(Subscription.plan))
            .order_by(Subscription.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_insurance_enquiries(
        self,
        organisation_id: uuid.UUID,
        *,
        centre_id: uuid.UUID | None = None,
    ) -> list[InsuranceEnquiry]:
        """List insurance enquiries for an organisation."""
        filters = [InsuranceEnquiry.organisation_id == organisation_id]
        if centre_id is not None:
            filters.append(InsuranceEnquiry.centre_id == centre_id)
        stmt = (
            select(InsuranceEnquiry)
            .where(*filters)
            .options(selectinload(InsuranceEnquiry.centre))
            .order_by(InsuranceEnquiry.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_insurance_policies(
        self,
        organisation_id: uuid.UUID,
        *,
        centre_id: uuid.UUID | None = None,
    ) -> list[InsurancePolicy]:
        """List insurance policies for an organisation."""
        filters = [InsurancePolicy.organisation_id == organisation_id]
        if centre_id is not None:
            filters.append(InsurancePolicy.centre_id == centre_id)
        stmt = (
            select(InsurancePolicy)
            .where(*filters)
            .options(selectinload(InsurancePolicy.centre))
            .order_by(InsurancePolicy.expiry_date.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_owned_enquiry(
        self, organisation_id: uuid.UUID, enquiry_id: uuid.UUID
    ) -> InsuranceEnquiry | None:
        """Fetch an insurance enquiry belonging to the owner's organisation."""
        stmt = (
            select(InsuranceEnquiry)
            .where(
                InsuranceEnquiry.id == enquiry_id,
                InsuranceEnquiry.organisation_id == organisation_id,
            )
            .options(selectinload(InsuranceEnquiry.centre))
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_owned_policy(
        self, organisation_id: uuid.UUID, policy_id: uuid.UUID
    ) -> InsurancePolicy | None:
        """Fetch an insurance policy belonging to the owner's organisation."""
        stmt = (
            select(InsurancePolicy)
            .where(
                InsurancePolicy.id == policy_id,
                InsurancePolicy.organisation_id == organisation_id,
            )
            .options(selectinload(InsurancePolicy.centre))
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()
