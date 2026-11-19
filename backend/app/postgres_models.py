"""SQLAlchemy mappings for the team's existing PostgreSQL table names.

The legacy models in :mod:`app.models` remain in place for the local SQLite
database. These mappings are selected only when DATABASE_URL uses PostgreSQL.
They intentionally do not create or alter tables at application startup.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class PostgresBase(DeclarativeBase):
    """Metadata for the existing PostgreSQL schema and approved app additions."""


class PgUser(PostgresBase):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("username", name="users_username_key"),
        CheckConstraint("role IN ('member', 'staff', 'admin')", name="users_role_check"),
    )

    id: Mapped[int] = mapped_column("user_id", Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20))
    member_profiles: Mapped[list[PgMember]] = relationship(back_populates="user")
    notifications: Mapped[list[PgNotification]] = relationship(back_populates="user")


class PgMember(PostgresBase):
    __tablename__ = "members"
    __table_args__ = (
        UniqueConstraint("user_id", name="members_user_id_key"),
        UniqueConstraint("email", name="members_email_key"),
    )

    id: Mapped[int] = mapped_column("member_id", Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"))
    full_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.current_timestamp()
    )
    user: Mapped[PgUser] = relationship(back_populates="member_profiles")
    bookings: Mapped[list[PgBooking]] = relationship(back_populates="member")
    payments: Mapped[list[PgPayment]] = relationship(back_populates="member")


class PgTrainer(PostgresBase):
    __tablename__ = "trainers"
    __table_args__ = (
        UniqueConstraint("email", name="trainers_email_key"),
        CheckConstraint("experience_years >= 0", name="trainers_experience_years_check"),
    )

    id: Mapped[int] = mapped_column("trainer_id", Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(100))
    specialization: Mapped[str] = mapped_column(String(100))
    experience: Mapped[int | None] = mapped_column(
        "experience_years", Integer, nullable=True, server_default=text("0")
    )
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True, server_default=func.current_timestamp()
    )
    classes: Mapped[list[PgClass]] = relationship(back_populates="trainer_record")

    @property
    def description(self) -> None:
        # The supplied PostgreSQL trainers schema has no description column.
        return None


class PgClass(PostgresBase):
    __tablename__ = "classes"
    __table_args__ = (
        CheckConstraint("capacity >= 1 AND capacity <= 30", name="classes_capacity_check"),
    )

    id: Mapped[int] = mapped_column("class_id", Integer, primary_key=True)
    title: Mapped[str] = mapped_column("class_name", String(100))
    starts_at: Mapped[datetime] = mapped_column("start_time", DateTime(timezone=False))
    ends_at: Mapped[datetime | None] = mapped_column(
        "end_time", DateTime(timezone=False), nullable=True
    )
    capacity: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), server_default=text("3000")
    )
    trainer_id: Mapped[int | None] = mapped_column(
        ForeignKey("trainers.trainer_id", ondelete="SET NULL"), nullable=True
    )
    trainer_record: Mapped[PgTrainer | None] = relationship(back_populates="classes")
    bookings: Mapped[list[PgBooking]] = relationship(back_populates="gym_class")

    @property
    def duration_minutes(self) -> int:
        if self.ends_at is None:
            return 0
        return max(0, int((self.ends_at - self.starts_at).total_seconds() // 60))

    @property
    def trainer(self) -> str:
        return self.trainer_record.full_name if self.trainer_record else ""

    @property
    def description(self) -> str:
        # The supplied PostgreSQL classes schema has no description column.
        return ""

    @property
    def location(self) -> str:
        # The supplied PostgreSQL classes schema has no location column.
        return ""

    @property
    def booked_count(self) -> int:
        return sum(1 for item in self.bookings if item.is_active)

    @property
    def remaining_capacity(self) -> int:
        return max(0, self.capacity - self.booked_count)


class PgBooking(PostgresBase):
    __tablename__ = "bookings"
    __table_args__ = (
        UniqueConstraint("member_id", "class_id", name="bookings_member_id_class_id_key"),
        CheckConstraint(
            "booking_status IN ('confirmed', 'cancelled')",
            name="bookings_booking_status_check",
        ),
    )

    id: Mapped[int] = mapped_column("booking_id", Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id"))
    gym_class_id: Mapped[int] = mapped_column("class_id", ForeignKey("classes.class_id"))
    status: Mapped[str] = mapped_column("booking_status", String(20))
    member: Mapped[PgMember] = relationship(back_populates="bookings")
    gym_class: Mapped[PgClass] = relationship(back_populates="bookings")
    payments: Mapped[list[PgPayment]] = relationship(back_populates="booking")

    @property
    def user_id(self) -> int:
        return self.member.user_id

    @property
    def created_at(self) -> None:
        # No booking timestamp was listed in the target schema.
        return None

    @property
    def is_active(self) -> bool:
        return self.status.strip().casefold() == "confirmed"


class PgPayment(PostgresBase):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="payments_amount_check"),
        UniqueConstraint("transaction_reference", name="payments_transaction_reference_key"),
    )

    id: Mapped[int] = mapped_column("payment_id", Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id"))
    booking_id: Mapped[int | None] = mapped_column(
        ForeignKey("bookings.booking_id", ondelete="SET NULL"), nullable=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(10), server_default=text("'KZT'"))
    method: Mapped[str | None] = mapped_column("payment_method", String(30), nullable=True)
    status: Mapped[str] = mapped_column(
        "payment_status", String(30), server_default=text("'Pending'")
    )
    transaction_reference: Mapped[str | None] = mapped_column(
        String, nullable=True
    )
    paid_at: Mapped[datetime | None] = mapped_column(
        "payment_date", DateTime(timezone=False), nullable=True
    )
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True, server_default=func.current_timestamp()
    )
    booking: Mapped[PgBooking | None] = relationship(back_populates="payments")
    member: Mapped[PgMember] = relationship(back_populates="payments")


class PgNotification(PostgresBase):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column("notification_id", Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"))
    title: Mapped[str] = mapped_column(String(150))
    message: Mapped[str] = mapped_column(Text)
    kind: Mapped[str | None] = mapped_column(
        "notification_type", String(50), nullable=True, server_default=text("'General'")
    )
    is_read: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True, server_default=func.current_timestamp()
    )
    user: Mapped[PgUser] = relationship(back_populates="notifications")

    @property
    def app_payload(self) -> dict[str, Any]:
        """Read the structured event payload written by this API, if present."""
        try:
            value = json.loads(self.message)
        except (TypeError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) and value.get("_gym_event") else {}

    @property
    def class_title(self) -> str:
        return str(self.app_payload.get("class_title", ""))

    @property
    def class_starts_at(self) -> datetime | None:
        value = self.app_payload.get("class_starts_at")
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None

    @property
    def amount(self) -> Decimal | None:
        value = self.app_payload.get("amount")
        return Decimal(str(value)) if value is not None else None


class PgRevokedToken(PostgresBase):
    """Additive application table required for JWT logout/revocation."""

    __tablename__ = "revoked_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PgUserSecurity(PostgresBase):
    """Per-user session version and soft-deactivation state."""

    __tablename__ = "user_security"
    __table_args__ = (
        CheckConstraint("session_version >= 0", name="user_security_session_version_check"),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    session_version: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PgFeedback(PostgresBase):
    """Feedback submissions linked to the authenticated user who created them."""

    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint(
            "category IN ('class', 'payment', 'account', 'technical', 'other')",
            name="feedback_category_check",
        ),
        CheckConstraint("status IN ('new', 'reviewed', 'resolved')", name="feedback_status_check"),
    )

    id: Mapped[int] = mapped_column("feedback_id", Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT")
    )
    category: Mapped[str] = mapped_column(String(30))
    subject: Mapped[str] = mapped_column(String(120))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'new'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
