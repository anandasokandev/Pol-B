"""SQLAlchemy model for PUC test records."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.superadmin.models import Centre, Organisation


class PucRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Pollution Under Control (PUC) test record belonging to an organisation and centre."""

    __tablename__ = "puc_records"

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("centres.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    rc_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    vehicle_type: Mapped[str] = mapped_column(String(50), nullable=False)
    bs_norm: Mapped[str] = mapped_column(String(20), nullable=False)
    fuel_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    certificate_number: Mapped[str | None] = mapped_column(String(60), nullable=True)
    test_fee: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), nullable=False
    )
    payment_mode: Mapped[str] = mapped_column(
        String(20), default="Cash", server_default="Cash", nullable=False
    )
    cash_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    online_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    payment_mode: Mapped[str] = mapped_column(
        String(20), default="Cash", server_default="Cash", nullable=False
    )
    cash_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    online_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), default="Passed", index=True, nullable=False)
    tested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    valid_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    followup_status: Mapped[str] = mapped_column(
        String(20), default="Pending", index=True, nullable=False
    )
    next_followup_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by_name: Mapped[str | None] = mapped_column(String(150), nullable=True)

    organisation: Mapped["Organisation"] = relationship()
    centre: Mapped["Centre"] = relationship()


class FinanceTransaction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Manual income or expense transaction for a testing centre."""

    __tablename__ = "finance_transactions"

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("centres.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tx_type: Mapped[str] = mapped_column(String(20), default="Expense", index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    payment_mode: Mapped[str] = mapped_column(String(20), default="Cash", nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    organisation: Mapped["Organisation"] = relationship()
    centre: Mapped["Centre"] = relationship()


class DailyClosing(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Daily cash closing reconciliation record per centre and date."""

    __tablename__ = "daily_closings"
    __table_args__ = (
        UniqueConstraint("centre_id", "closing_date", name="uq_daily_closing_centre_date"),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("centres.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    closing_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    opening_balance: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    cash_collections: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    cash_expenses: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    expected_closing: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    actual_closing: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    difference: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    upi_collections: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    card_collections: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    remarks: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    organisation: Mapped["Organisation"] = relationship()
    centre: Mapped["Centre"] = relationship()


class BillRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer billing and payment collection record."""

    __tablename__ = "bills"

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("centres.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bill_number: Mapped[str] = mapped_column(String(30), unique=True, index=True, nullable=False)
    rc_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    customer_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payment_mode: Mapped[str] = mapped_column(String(20), default="Cash", nullable=False)
    billed_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), default="Unpaid", index=True, nullable=False)
    billed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    organisation: Mapped["Organisation"] = relationship()
    centre: Mapped["Centre"] = relationship()


class CustomerProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer profile and reminder consent record."""

    __tablename__ = "customers"

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    centre_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("centres.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    location: Mapped[str | None] = mapped_column(String(150), nullable=True)
    customer_type: Mapped[str] = mapped_column(
        String(20), default="Individual", index=True, nullable=False
    )
    reminder_consent: Mapped[str] = mapped_column(
        String(20), default="Not set", index=True, nullable=False
    )
    linked_rc_numbers: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    organisation: Mapped["Organisation"] = relationship()
    centre: Mapped["Centre | None"] = relationship()


class OwnerSetting(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-organisation settings stored by section_key."""

    __tablename__ = "owner_settings"
    __table_args__ = (
        UniqueConstraint("organisation_id", "section_key", name="uq_owner_setting_org_section"),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    section_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    data: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    organisation: Mapped["Organisation"] = relationship()


class InsuranceEnquiry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Customer vehicle insurance enquiry and follow-up record."""

    __tablename__ = "insurance_enquiries"

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("centres.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    rc_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(24), default="ENQ-0001", index=True, nullable=False)
    enquiry_type: Mapped[str] = mapped_column(String(30), default="New Policy", nullable=False)
    source: Mapped[str] = mapped_column(String(50), default="Direct", nullable=False)
    vehicle_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    fuel_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    assigned_to: Mapped[str | None] = mapped_column(String(100), nullable=True)
    followup_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="New", index=True, nullable=False)
    lost_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    activities: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    quotations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)

    organisation: Mapped["Organisation"] = relationship()
    centre: Mapped["Centre"] = relationship()


class InsurancePolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Active or historical motor insurance policy."""

    __tablename__ = "insurance_policies"

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organisations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    centre_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("centres.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    rc_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    insurer: Mapped[str] = mapped_column(String(120), nullable=False)
    policy_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    policy_type: Mapped[str] = mapped_column(String(40), default="Comprehensive", nullable=False)
    premium_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    commission_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    commission_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    od_expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    tp_expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    document_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    document_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="Active", index=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    organisation: Mapped["Organisation"] = relationship()
    centre: Mapped["Centre"] = relationship()
