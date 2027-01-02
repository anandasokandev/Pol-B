"""Database repository for Super Admin platform queries and aggregations."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.utils import utc_now
from app.modules.superadmin.models import (
    Centre,
    CentreStaff,
    Organisation,
    OrganisationOwner,
    Plan,
    PlatformSetting,
    Subscription,
    SubscriptionEvent,
)


class SuperAdminRepository:
    """Encapsulates SQLAlchemy async queries for Super Admin entities."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # --- Plans ---
    async def list_plans(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        billing_cycle: str | None = None,
    ) -> tuple[list[tuple[Plan, int]], dict[str, int]]:
        """List plans with subscriber counts and status summary counts."""
        all_counts_rows = (
            await self.session.execute(
                select(Plan.status, func.count(Plan.id)).group_by(Plan.status)
            )
        ).all()
        counts = {"All": 0, "Active": 0, "Archived": 0}
        for st, cnt in all_counts_rows:
            counts[st] = cnt
            counts["All"] += cnt

        sub_counts_rows = (
            await self.session.execute(
                select(Subscription.plan_id, func.count(Subscription.id))
                .where(Subscription.status.in_(["Active", "Trial", "Expiring Soon"]))
                .group_by(Subscription.plan_id)
            )
        ).all()
        sub_count_map = dict(sub_counts_rows)

        stmt = select(Plan).order_by(Plan.created_at.asc())
        if status and status != "All":
            stmt = stmt.where(Plan.status == status)
        if billing_cycle == "Custom":
            stmt = stmt.where(Plan.is_custom.is_(True))
        elif billing_cycle == "Monthly":
            stmt = stmt.where(Plan.monthly_price.is_not(None), Plan.is_custom.is_(False))
        elif billing_cycle == "Yearly":
            stmt = stmt.where(Plan.yearly_price.is_not(None), Plan.is_custom.is_(False))
        if search:
            stmt = stmt.where(Plan.name.ilike(f"%{search.strip()}%"))

        plans = list((await self.session.execute(stmt)).scalars().all())
        return [(p, sub_count_map.get(p.id, 0)) for p in plans], counts

    async def get_plan(self, identifier: str) -> Plan | None:
        """Fetch a plan by UUID or slug."""
        try:
            plan_uuid = uuid.UUID(identifier)
            stmt = select(Plan).where(Plan.id == plan_uuid)
        except ValueError:
            stmt = select(Plan).where(func.lower(Plan.slug) == identifier.lower())
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_plan_subscriber_count(self, plan_id: uuid.UUID) -> int:
        stmt = select(func.count(Subscription.id)).where(
            Subscription.plan_id == plan_id,
            Subscription.status.in_(["Active", "Trial", "Expiring Soon"]),
        )
        return (await self.session.execute(stmt)).scalar_one()

    # --- Organisations ---
    async def list_organisations(
        self,
        *,
        offset: int,
        limit: int,
        search: str | None = None,
        status: str | None = None,
        plan_name: str | None = None,
    ) -> tuple[list[Organisation], int, dict[str, int]]:
        """List organisations with pagination and status summary counts."""
        count_rows = (
            await self.session.execute(
                select(Organisation.status, func.count(Organisation.id)).group_by(
                    Organisation.status
                )
            )
        ).all()
        counts = {"All": 0, "Active": 0, "Trial": 0, "Expired": 0, "Suspended": 0}
        for st, cnt in count_rows:
            counts[st] = cnt
            counts["All"] += cnt

        filters = []
        if status and status != "All":
            filters.append(Organisation.status == status)
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    Organisation.name.ilike(pattern),
                    Organisation.owner_name.ilike(pattern),
                    Organisation.owner_phone.ilike(pattern),
                    Organisation.code.ilike(pattern),
                )
            )
        if plan_name and plan_name != "All Plans":
            filters.append(
                Organisation.subscriptions.any(Subscription.plan.has(Plan.name == plan_name))
            )

        total_records = (
            await self.session.execute(select(func.count(Organisation.id)).where(*filters))
        ).scalar_one()

        stmt = (
            select(Organisation)
            .where(*filters)
            .options(
                selectinload(Organisation.owner_user),
                selectinload(Organisation.centres),
                selectinload(Organisation.subscriptions).selectinload(Subscription.plan),
                selectinload(Organisation.owners).selectinload(OrganisationOwner.user),
            )
            .order_by(Organisation.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        orgs = list((await self.session.execute(stmt)).scalars().all())
        return orgs, total_records, counts

    async def get_organisation(self, identifier: str) -> Organisation | None:
        """Fetch an organisation by UUID or code."""
        try:
            org_uuid = uuid.UUID(identifier)
            stmt = select(Organisation).where(Organisation.id == org_uuid)
        except ValueError:
            stmt = select(Organisation).where(func.upper(Organisation.code) == identifier.upper())
        stmt = stmt.options(
            selectinload(Organisation.owner_user),
            selectinload(Organisation.centres),
            selectinload(Organisation.subscriptions).selectinload(Subscription.plan),
            selectinload(Organisation.owners).selectinload(OrganisationOwner.user),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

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

    async def get_organisation_by_invite_token(
        self, token: str, *, for_update: bool = False
    ) -> Organisation | None:
        """Fetch an organisation by its shareable centre onboarding token."""
        stmt = select(Organisation).where(Organisation.centre_invite_token == token)
        if for_update:
            stmt = stmt.with_for_update()
        stmt = stmt.options(
            selectinload(Organisation.centres),
            selectinload(Organisation.subscriptions).selectinload(Subscription.plan),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_centre_by_code(self, code: str) -> Centre | None:
        """Fetch a centre by its unique code."""
        stmt = select(Centre).where(func.upper(Centre.code) == code.strip().upper())
        return (await self.session.execute(stmt)).scalar_one_or_none()

    # --- Centres ---
    async def list_centres(
        self,
        *,
        offset: int,
        limit: int,
        search: str | None = None,
        status: str | None = None,
        organisation_name: str | None = None,
        district: str | None = None,
    ) -> tuple[list[Centre], int, dict[str, int]]:
        """List centres with pagination and status summary counts."""
        count_rows = (
            await self.session.execute(
                select(Centre.status, func.count(Centre.id)).group_by(Centre.status)
            )
        ).all()
        counts = {"All": 0, "Active": 0, "Inactive": 0, "Restricted": 0}
        for st, cnt in count_rows:
            counts[st] = cnt
            counts["All"] += cnt

        filters = []
        if status and status != "All":
            filters.append(Centre.status == status)
        if district and district != "All Districts":
            filters.append(Centre.district == district)
        if organisation_name and organisation_name != "All Organisations":
            filters.append(Centre.organisation.has(Organisation.name == organisation_name))
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    Centre.name.ilike(pattern),
                    Centre.code.ilike(pattern),
                    Centre.district.ilike(pattern),
                    Centre.address.ilike(pattern),
                )
            )

        total_records = (
            await self.session.execute(select(func.count(Centre.id)).where(*filters))
        ).scalar_one()

        stmt = (
            select(Centre)
            .where(*filters)
            .options(
                selectinload(Centre.organisation),
                selectinload(Centre.staff_assignments).selectinload(CentreStaff.user),
            )
            .order_by(Centre.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        centres = list((await self.session.execute(stmt)).scalars().all())
        return centres, total_records, counts

    async def get_centre(self, identifier: str) -> Centre | None:
        """Fetch a centre by UUID or code."""
        try:
            centre_uuid = uuid.UUID(identifier)
            stmt = select(Centre).where(Centre.id == centre_uuid)
        except ValueError:
            stmt = select(Centre).where(func.upper(Centre.code) == identifier.upper())
        stmt = stmt.options(
            selectinload(Centre.organisation),
            selectinload(Centre.staff_assignments).selectinload(CentreStaff.user),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    # --- Subscriptions ---
    async def list_subscriptions(
        self,
        *,
        offset: int,
        limit: int,
        search: str | None = None,
        status: str | None = None,
        plan_name: str | None = None,
        billing_cycle: str | None = None,
    ) -> tuple[list[Subscription], int, dict[str, int]]:
        """List subscriptions with pagination and status summary counts."""
        count_rows = (
            await self.session.execute(
                select(Subscription.status, func.count(Subscription.id)).group_by(
                    Subscription.status
                )
            )
        ).all()
        counts = {
            "All": 0,
            "Active": 0,
            "Trial": 0,
            "Expiring Soon": 0,
            "Expired": 0,
            "Cancelled": 0,
        }
        for st, cnt in count_rows:
            counts[st] = cnt
            counts["All"] += cnt

        filters = []
        if status and status != "All":
            filters.append(Subscription.status == status)
        if billing_cycle and billing_cycle != "Billing cycle":
            filters.append(Subscription.billing_cycle == billing_cycle)
        if plan_name and plan_name != "All Plans":
            filters.append(Subscription.plan.has(Plan.name == plan_name))
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    Subscription.code.ilike(pattern),
                    Subscription.organisation.has(Organisation.name.ilike(pattern)),
                )
            )

        total_records = (
            await self.session.execute(select(func.count(Subscription.id)).where(*filters))
        ).scalar_one()

        stmt = (
            select(Subscription)
            .where(*filters)
            .options(
                selectinload(Subscription.organisation),
                selectinload(Subscription.plan),
            )
            .order_by(Subscription.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        subs = list((await self.session.execute(stmt)).scalars().all())
        return subs, total_records, counts

    async def get_subscription(self, identifier: str) -> Subscription | None:
        """Fetch a subscription by UUID or code."""
        try:
            sub_uuid = uuid.UUID(identifier)
            stmt = select(Subscription).where(Subscription.id == sub_uuid)
        except ValueError:
            stmt = select(Subscription).where(func.upper(Subscription.code) == identifier.upper())
        stmt = stmt.options(
            selectinload(Subscription.organisation).selectinload(Organisation.centres),
            selectinload(Subscription.plan),
            selectinload(Subscription.events),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_org_staff_count(self, organisation_id: uuid.UUID) -> int:
        stmt = (
            select(func.count(CentreStaff.id))
            .join(Centre, Centre.id == CentreStaff.centre_id)
            .where(Centre.organisation_id == organisation_id)
        )
        return (await self.session.execute(stmt)).scalar_one()

    # --- Overview & Reports Aggregations ---
    async def get_overview_metrics(self) -> dict[str, Any]:
        """Compute live platform overview KPIs and breakdowns from PostgreSQL."""
        total_orgs = (await self.session.execute(select(func.count(Organisation.id)))).scalar_one()
        active_centres = (
            await self.session.execute(
                select(func.count(Centre.id)).where(Centre.status == "Active")
            )
        ).scalar_one()

        now = utc_now()
        in_30_days = now + timedelta(days=30)
        expiring_subs = (
            await self.session.execute(
                select(func.count(Subscription.id)).where(
                    Subscription.status.in_(["Active", "Expiring Soon"]),
                    Subscription.expires_at <= in_30_days,
                    Subscription.expires_at >= now,
                )
            )
        ).scalar_one()

        active_subs = list(
            (
                await self.session.execute(
                    select(Subscription)
                    .where(Subscription.status.in_(["Active", "Expiring Soon"]))
                    .options(selectinload(Subscription.plan))
                )
            )
            .scalars()
            .all()
        )
        mrr = 0.0
        for sub in active_subs:
            if sub.plan and sub.plan.monthly_price is not None:
                mrr += float(sub.plan.monthly_price)

        breakdown_rows = (
            await self.session.execute(
                select(Subscription.status, func.count(Subscription.id)).group_by(
                    Subscription.status
                )
            )
        ).all()
        breakdown_map = dict(breakdown_rows)

        recent_orgs = list(
            (
                await self.session.execute(
                    select(Organisation)
                    .options(
                        selectinload(Organisation.owner_user),
                        selectinload(Organisation.centres),
                        selectinload(Organisation.subscriptions).selectinload(Subscription.plan),
                    )
                    .order_by(Organisation.created_at.desc())
                    .limit(5)
                )
            )
            .scalars()
            .all()
        )

        return {
            "total_organisations": total_orgs,
            "active_centres": active_centres,
            "mrr": round(mrr, 2),
            "expiring_subscriptions": expiring_subs,
            "breakdown_map": breakdown_map,
            "recent_orgs": recent_orgs,
        }

    async def get_reports_metrics(self, plan_filter: str | None = None) -> dict[str, Any]:
        """Compute live collections, MRR, ARR, refunds, and plan-wise performance."""
        plans = list((await self.session.execute(select(Plan))).scalars().all())
        subs = list(
            (
                await self.session.execute(
                    select(Subscription).options(
                        selectinload(Subscription.plan),
                        selectinload(Subscription.events),
                    )
                )
            )
            .scalars()
            .all()
        )
        events = list((await self.session.execute(select(SubscriptionEvent))).scalars().all())

        total_collections = sum(
            float(ev.amount)
            for ev in events
            if ev.amount is not None
            and ev.status == "Verified"
            and "refund" not in ev.event.lower()
        )
        total_refunds = sum(
            float(ev.amount)
            for ev in events
            if ev.amount is not None and "refund" in ev.event.lower()
        )

        mrr = sum(
            float(s.plan.monthly_price)
            for s in subs
            if s.status in ("Active", "Expiring Soon")
            and s.plan is not None
            and s.plan.monthly_price is not None
            and (not plan_filter or plan_filter == "All Plans" or s.plan.name == plan_filter)
        )

        return {
            "plans": plans,
            "subs": subs,
            "actual_collections": round(total_collections, 2),
            "mrr": round(mrr, 2),
            "arr": round(mrr * 12, 2),
            "refunds": round(total_refunds, 2),
        }

    # --- Settings ---
    async def list_settings(self) -> list[PlatformSetting]:
        return list((await self.session.execute(select(PlatformSetting))).scalars().all())

    async def get_setting(self, section_key: str) -> PlatformSetting | None:
        stmt = select(PlatformSetting).where(PlatformSetting.section_key == section_key)
        return (await self.session.execute(stmt)).scalar_one_or_none()
