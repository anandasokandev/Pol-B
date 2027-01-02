"""SQLAlchemy models for Super Admin platform entities."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.users.models import User


class Plan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Subscription plan configuration."""

    __tablename__ = "plans"

    slug: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    pricing_model: Mapped[str] = mapped_column(String(20), default="Flat", nullable=False)
    monthly_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    yearly_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    is_custom: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    trial_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    trial_days: Mapped[int] = mapped_column(Integer, default=14, nullable=False)
    max_centres: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    max_staff: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    ocr_scans_per_month: Mapped[int] = mapped_column(Integer, default=250, nullable=False)
    document_storage_gb: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    modules: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    whatsapp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    included_messages: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    extra_message_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.80"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), default="Active", index=True, nullable=False)


class Organisation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registered testing-centre organisation."""

    __tablename__ = "organisations"

    code: Mapped[str] = mapped_column(String(30), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    owner_name: Mapped[str] = mapped_column(String(150), nullable=False)
    owner_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Active", index=True, nullable=False)
    centre_invite_token: Mapped[str | None] = mapped_column(
        String(64), unique=True, index=True, nullable=True
    )
    centre_invite_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )

    owner_user: Mapped["User | None"] = relationship(foreign_keys=[owner_user_id])
    centres: Mapped[list["Centre"]] = relationship(
        back_populates="organisation",
        cascade="all, delete-orphan",
    )
    subscriptions: Mapped[list["Subscription"]] = relationship(
        back_populates="organisation",
        cascade="all, delete-orphan",
    )
    owners: Mapped[list["OrganisationOwner"]] = relationship(
        back_populates="organisation",
        cascade="all, delete-orphan",
    )


class OrganisationOwner(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Owner / partner login mapping for an organisation (supports multiple co-owners)."""

    __tablename__ = "organisation_owners"
    __table_args__ = (
        UniqueConstraint("organisation_id", "user_id", name="uq_organisation_owners_org_user"),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )

    organisation: Mapped[Organisation] = relationship(back_populates="owners")
    user: Mapped["User"] = relationship()


class Centre(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Pollution testing centre belonging to an organisation."""

    __tablename__ = "centres"

    code: Mapped[str] = mapped_column(String(30), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    district: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Active", index=True, nullable=False)
    insurance_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    puc_records_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    organisation: Mapped[Organisation] = relationship(back_populates="centres")
    staff_assignments: Mapped[list["CentreStaff"]] = relationship(
        back_populates="centre",
        cascade="all, delete-orphan",
    )


class CentreStaff(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User-to-centre assignment with centre-specific role."""

    __tablename__ = "centre_staff"

    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("centres.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(50), default="Operator", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    can_renew_insurance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    centre: Mapped[Centre] = relationship(back_populates="staff_assignments")
    user: Mapped["User"] = relationship()


class Subscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Organisation subscription record."""

    __tablename__ = "subscriptions"

    code: Mapped[str] = mapped_column(String(30), unique=True, index=True, nullable=False)
    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("plans.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    billing_cycle: Mapped[str] = mapped_column(String(20), default="Monthly", nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    grace_period_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    access_after_expiry: Mapped[str] = mapped_column(
        String(50), default="Read-only", nullable=False
    )
    payment_status: Mapped[str] = mapped_column(String(20), default="Verified", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Active", index=True, nullable=False)
    purchased_centres: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ocr_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    storage_used_mb: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    organisation: Mapped[Organisation] = relationship(back_populates="subscriptions")
    plan: Mapped[Plan] = relationship()
    events: Mapped[list["SubscriptionEvent"]] = relationship(
        back_populates="subscription",
        cascade="all, delete-orphan",
        order_by="desc(SubscriptionEvent.created_at)",
    )


class SubscriptionEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Payment and lifecycle event history for a subscription."""

    __tablename__ = "subscription_events"

    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subscriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event: Mapped[str] = mapped_column(String(150), nullable=False)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    reference: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Completed", nullable=False)

    subscription: Mapped[Subscription] = relationship(back_populates="events")


class PlatformSetting(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Key-value JSONB store for platform configuration sections."""

    __tablename__ = "platform_settings"

    section_key: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
