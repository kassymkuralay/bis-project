"""SQLAlchemy mappings for the team's existing PostgreSQL table names.

The legacy models in :mod:`app.models` remain in place for the local SQLite
database. These mappings are selected only when DATABASE_URL uses PostgreSQL.
They intentionally do not create or alter tables at application startup.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB


class PostgresBase(DeclarativeBase):
    """Metadata for the existing PostgreSQL schema and approved app additions."""


class PgUser(PostgresBase):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("username", name="users_username_key"),
        UniqueConstraint("trainer_id", name="users_trainer_id_key"),
        CheckConstraint("role IN ('member', 'trainer', 'staff', 'admin')", name="users_role_check"),
        CheckConstraint(
            "(role = 'trainer' AND trainer_id IS NOT NULL) OR (role <> 'trainer' AND trainer_id IS NULL)",
            name="users_trainer_role_link_check",
        ),
    )

    id: Mapped[int] = mapped_column("user_id", Integer, Identity(always=True), primary_key=True)
    username: Mapped[str] = mapped_column(String(50))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20))
    trainer_id: Mapped[int | None] = mapped_column(
        ForeignKey("trainers.trainer_id", ondelete="RESTRICT"), nullable=True
    )
    member_profiles: Mapped[list[PgMember]] = relationship(back_populates="user")
    trainer_record: Mapped[PgTrainer | None] = relationship(back_populates="user_account", uselist=False)
    notifications: Mapped[list[PgNotification]] = relationship(back_populates="user")
    security: Mapped[PgUserSecurity | None] = relationship(back_populates="user", uselist=False)


class PgMember(PostgresBase):
    __tablename__ = "members"
    __table_args__ = (
        UniqueConstraint("user_id", name="members_user_id_key"),
        UniqueConstraint("email", name="members_email_key"),
    )

    id: Mapped[int] = mapped_column("member_id", Integer, Identity(always=True), primary_key=True)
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
    user_account: Mapped[PgUser | None] = relationship(back_populates="trainer_record", uselist=False)

    @property
    def description(self) -> None:
        # The supplied PostgreSQL trainers schema has no description column.
        return None


class PgClass(PostgresBase):
    __tablename__ = "classes"
    __table_args__ = (
        CheckConstraint("capacity >= 1 AND capacity <= 30", name="classes_capacity_check"),
        Index("idx_classes_start_time", "start_time"),
        Index("idx_classes_trainer", "trainer_id"),
    )

    id: Mapped[int] = mapped_column("class_id", Integer, Identity(always=True), primary_key=True)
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
        Index("idx_bookings_member", "member_id"),
    )

    id: Mapped[int] = mapped_column("booking_id", Integer, Identity(always=True), primary_key=True)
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


class PgClassCheckinCode(PostgresBase):
    __tablename__ = "class_checkin_codes"
    __table_args__ = (
        CheckConstraint(
            "code ~ '^[0-9]{6}$'",
            name="class_checkin_codes_code_length_check",
        ).ddl_if(dialect="postgresql"),
    )

    class_id: Mapped[int] = mapped_column(
        ForeignKey("classes.class_id", ondelete="CASCADE"), primary_key=True
    )
    code: Mapped[str] = mapped_column(String(6))
    generated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    class_session: Mapped[PgClass] = relationship()
    generated_by: Mapped[PgUser] = relationship()


class PgClassAttendance(PostgresBase):
    __tablename__ = "class_attendance"
    __table_args__ = (
        CheckConstraint(
            "status IN ('not_checked_in', 'attended')",
            name="class_attendance_status_check",
        ),
        CheckConstraint("failed_attempts BETWEEN 0 AND 5", name="class_attendance_attempts_check"),
        CheckConstraint(
            "(status = 'attended' AND checked_in_at IS NOT NULL) OR "
            "(status = 'not_checked_in' AND checked_in_at IS NULL)",
            name="class_attendance_checkin_time_check",
        ),
        Index("class_attendance_locked_until_idx", "locked_until"),
    )

    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.booking_id", ondelete="CASCADE"), primary_key=True
    )
    # Nullable class-trainer snapshot captured when attendance is recorded.
    # Legacy attendance remains NULL because current class assignments cannot
    # prove which trainer led a past session.
    trainer_id: Mapped[int | None] = mapped_column(
        ForeignKey("trainers.trainer_id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), server_default=text("'not_checked_in'"))
    failed_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    booking: Mapped[PgBooking] = relationship()


class PgPayment(PostgresBase):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="payments_amount_check"),
        UniqueConstraint("transaction_reference", name="payments_transaction_reference_key"),
        Index("idx_payments_booking", "booking_id"),
        Index("idx_payments_member", "member_id"),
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
        String(100), nullable=True
    )
    paid_at: Mapped[datetime | None] = mapped_column(
        "payment_date", DateTime(timezone=False), nullable=True,
        server_default=func.current_timestamp(),
    )
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True, server_default=func.current_timestamp()
    )
    booking: Mapped[PgBooking | None] = relationship(back_populates="payments")
    member: Mapped[PgMember] = relationship(back_populates="payments")


class PgClassBookingHold(PostgresBase):
    """Temporary capacity reservation while a hosted class checkout is open."""

    __tablename__ = "class_booking_holds"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'cancelled', 'failed', 'expired')",
            name="class_booking_holds_status_check",
        ),
        UniqueConstraint("payment_id", name="class_booking_holds_payment_id_key"),
        Index(
            "class_booking_holds_capacity_idx",
            "class_id", "expires_at",
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index(
            "class_booking_holds_member_class_pending_idx",
            "member_id", "class_id", unique=True,
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[int] = mapped_column("hold_id", Integer, Identity(), primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id", ondelete="RESTRICT"))
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.class_id", ondelete="RESTRICT"))
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.payment_id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PgNotification(PostgresBase):
    __tablename__ = "notifications"
    __table_args__ = (Index("idx_notifications_user", "user_id"),)

    id: Mapped[int] = mapped_column("notification_id", Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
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
    user: Mapped[PgUser] = relationship(back_populates="security")


class PgFeedback(PostgresBase):
    """Feedback submissions linked to the authenticated user who created them."""

    __tablename__ = "feedback"
    __table_args__ = (
        Index("feedback_user_created_idx", "user_id", text("created_at DESC")),
        CheckConstraint(
            "category IN ('class', 'payment', 'account', 'technical', 'other')",
            name="feedback_category_check",
        ),
        CheckConstraint("status IN ('new', 'reviewed', 'resolved')", name="feedback_status_check"),
    )

    id: Mapped[int] = mapped_column("feedback_id", Integer, Identity(always=False), primary_key=True)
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


class PgGuestPass(PostgresBase):
    """One-time guest access code; only a hash of the code is stored."""

    __tablename__ = "guest_passes"
    __table_args__ = (
        UniqueConstraint("code_hash", name="guest_passes_code_hash_key"),
        CheckConstraint(
            "(redeemed_by_member_id IS NULL) = (booking_id IS NULL)",
            name="guest_passes_redemption_link_pair_check",
        ),
        CheckConstraint(
            "redeemed_by_member_id IS NULL OR redeemed_by_member_id <> member_id",
            name="guest_passes_not_self_redeemed_check",
        ),
        CheckConstraint(
            "booking_id IS NULL OR redeemed_at IS NOT NULL",
            name="guest_passes_booking_redeemed_check",
        ),
        Index("guest_passes_member_created_idx", "member_id", text("created_at DESC")),
        Index("guest_passes_expiry_idx", "expires_at"),
        Index(
            "guest_passes_recipient_redeemed_idx",
            "redeemed_by_member_id", text("redeemed_at DESC"),
            postgresql_where=text("redeemed_by_member_id IS NOT NULL"),
            sqlite_where=text("redeemed_by_member_id IS NOT NULL"),
        ),
        Index(
            "guest_passes_booking_id_key", "booking_id", unique=True,
            postgresql_where=text("booking_id IS NOT NULL"),
            sqlite_where=text("booking_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column("pass_id", Integer, Identity(), primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id", ondelete="RESTRICT"))
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    redeemed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    # Nullable for legacy redemptions whose recipient and booking were never recorded.
    redeemed_by_member_id: Mapped[int | None] = mapped_column(
        ForeignKey("members.member_id", ondelete="RESTRICT"), nullable=True
    )
    booking_id: Mapped[int | None] = mapped_column(
        ForeignKey("bookings.booking_id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PgClassReview(PostgresBase):
    """One review per confirmed, completed class booking."""

    __tablename__ = "class_reviews"
    __table_args__ = (
        UniqueConstraint("booking_id", name="class_reviews_booking_id_key"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="class_reviews_rating_check"),
        Index("class_reviews_class_created_idx", "class_id", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column("review_id", Integer, Identity(), primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.booking_id", ondelete="RESTRICT"))
    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id", ondelete="RESTRICT"))
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.class_id", ondelete="RESTRICT"))
    # Nullable snapshot added by week17_trainer_review_ratings.sql. Historical
    # reviews remain NULL because the original schema cannot prove which
    # trainer was assigned when they were written.
    trainer_id: Mapped[int | None] = mapped_column(
        ForeignKey("trainers.trainer_id", ondelete="SET NULL"), nullable=True
    )
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(Text, server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PgBookingEvent(PostgresBase):
    """Append-only member-visible booking state changes."""

    __tablename__ = "booking_events"
    __table_args__ = (
        UniqueConstraint("event_key", name="booking_events_event_key_key"),
        CheckConstraint("status IN ('confirmed', 'cancelled')", name="booking_events_status_check"),
        Index("booking_events_member_time_idx", "member_id", text("occurred_at DESC")),
        Index("booking_events_booking_time_idx", "booking_id", text("occurred_at DESC")),
    )

    id: Mapped[int] = mapped_column("event_id", Integer, Identity(), primary_key=True)
    event_key: Mapped[str] = mapped_column(String(120))
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.booking_id", ondelete="RESTRICT"))
    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id", ondelete="RESTRICT"))
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.class_id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(20))
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    gym_class: Mapped[PgClass] = relationship()


class PgBranch(PostgresBase):
    __tablename__ = "branches"

    id: Mapped[int] = mapped_column("branch_id", Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column("branch_name", String(120), unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    address: Mapped[str | None] = mapped_column(String(250), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    opening_hours: Mapped[str | None] = mapped_column(Text, nullable=True)
    facilities: Mapped[list[str]] = mapped_column(JSON().with_variant(JSONB(), "postgresql"), server_default=text("'[]'"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)"))


class PgClassDetails(PostgresBase):
    """Additive per-class details, kept separate so old class rows remain readable."""

    __tablename__ = "class_details"
    __table_args__ = (
        Index("class_details_branch_idx", "branch_id"),
        Index("class_details_type_idx", "class_type"),
    )

    class_id: Mapped[int] = mapped_column(ForeignKey("classes.class_id", ondelete="CASCADE"), primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.branch_id", ondelete="RESTRICT"))
    class_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    difficulty_level: Mapped[str | None] = mapped_column(String(40), nullable=True)
    exact_location: Mapped[str | None] = mapped_column(String(150), nullable=True)
    what_to_bring: Mapped[str | None] = mapped_column(Text, nullable=True)
    class_rules: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancellation_policy: Mapped[str | None] = mapped_column(Text, nullable=True)


class PgTrainerBranch(PostgresBase):
    __tablename__ = "trainer_branches"
    __table_args__ = (Index("trainer_branches_branch_idx", "branch_id"),)

    trainer_id: Mapped[int] = mapped_column(ForeignKey("trainers.trainer_id", ondelete="CASCADE"), primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.branch_id", ondelete="CASCADE"), primary_key=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)"))


class PgMemberProfileDetails(PostgresBase):
    __tablename__ = "member_profile_details"

    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id", ondelete="CASCADE"), primary_key=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    phone_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(40), nullable=True)


class PgMemberConsent(PostgresBase):
    __tablename__ = "member_consents"
    __table_args__ = (
        CheckConstraint(
            "(marketing_opt_in AND marketing_consented_at IS NOT NULL) OR "
            "(NOT marketing_opt_in AND marketing_consented_at IS NULL)",
            name="member_consents_marketing_timestamp_check",
        ),
    )

    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id", ondelete="CASCADE"), primary_key=True)
    terms_accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    terms_policy_version: Mapped[str] = mapped_column(String(40))
    privacy_accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    privacy_policy_version: Mapped[str] = mapped_column(String(40))
    marketing_opt_in: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    marketing_consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)


class PgMembershipPlan(PostgresBase):
    __tablename__ = "membership_plans"
    __table_args__ = (
        CheckConstraint("price >= 0", name="membership_plans_price_check"),
        CheckConstraint("duration_months BETWEEN 1 AND 36", name="membership_plans_duration_check"),
        CheckConstraint("access_scope IN ('single_branch', 'all_branches')", name="membership_plans_scope_check"),
    )

    id: Mapped[int] = mapped_column("plan_id", Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column("plan_name", String(120), unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    duration_months: Mapped[int] = mapped_column(Integer)
    access_scope: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)"))


class PgMembership(PostgresBase):
    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'active', 'expired', 'cancelled')", name="memberships_status_check"),
        CheckConstraint("end_date IS NULL OR start_date IS NULL OR end_date >= start_date", name="memberships_period_check"),
        CheckConstraint("access_scope IN ('single_branch', 'all_branches')", name="memberships_access_scope_check"),
        CheckConstraint("(access_scope = 'all_branches' AND branch_id IS NULL) OR (access_scope = 'single_branch' AND branch_id IS NOT NULL)", name="memberships_scope_branch_check"),
        Index("memberships_member_dates_idx", "member_id", text("end_date DESC")),
        Index(
            "memberships_one_pending_or_active_access_idx",
            "member_id", text("COALESCE(branch_id, 0)"), unique=True,
            postgresql_where=text("status IN ('pending', 'active')"),
            sqlite_where=text("status IN ('pending', 'active')"),
        ),
        Index(
            "memberships_one_pending_or_active_member_idx",
            "member_id", unique=True,
            postgresql_where=text("status IN ('pending', 'active')"),
            sqlite_where=text("status IN ('pending', 'active')"),
        ),
    )

    id: Mapped[int] = mapped_column("membership_id", Integer, Identity(), primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id", ondelete="RESTRICT"))
    plan_id: Mapped[int] = mapped_column(ForeignKey("membership_plans.plan_id", ondelete="RESTRICT"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.branch_id", ondelete="RESTRICT"), nullable=True)
    access_scope: Mapped[str] = mapped_column(String(20))
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.payment_id", ondelete="SET NULL"), nullable=True, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)"))


class PgMembershipBookingUsage(PostgresBase):
    __tablename__ = "membership_booking_usage"
    __table_args__ = (Index("membership_booking_usage_membership_idx", "membership_id"),)

    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.booking_id", ondelete="CASCADE"), primary_key=True)
    membership_id: Mapped[int] = mapped_column(ForeignKey("memberships.membership_id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)"))


class PgMembershipBookingEvent(PostgresBase):
    """Immutable link preserving which membership covered each booking event."""

    __tablename__ = "membership_booking_event_links"
    __table_args__ = (Index("membership_booking_event_membership_idx", "membership_id"),)

    event_id: Mapped[int] = mapped_column(
        ForeignKey("booking_events.event_id", ondelete="CASCADE"), primary_key=True
    )
    membership_id: Mapped[int] = mapped_column(
        ForeignKey("memberships.membership_id", ondelete="RESTRICT")
    )
    plan_name: Mapped[str | None] = mapped_column(String(120), nullable=True)


class PgMembershipCancellationState(PostgresBase):
    """Current end-of-period cancellation preference; event history stays append-only."""

    __tablename__ = "membership_cancellation_state"

    membership_id: Mapped[int] = mapped_column(
        ForeignKey("memberships.membership_id", ondelete="RESTRICT"), primary_key=True
    )
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)")
    )


class PgMembershipPlanChange(PostgresBase):
    """A future plan change; paid when its target plan has a price."""

    __tablename__ = "membership_plan_changes"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'cancelled', 'applied')",
            name="membership_plan_changes_status_check",
        ),
        CheckConstraint(
            "(target_access_scope = 'all_branches' AND target_branch_id IS NULL) OR "
            "(target_access_scope = 'single_branch' AND target_branch_id IS NOT NULL)",
            name="membership_plan_changes_scope_branch_check",
        ),
        Index(
            "membership_plan_changes_one_scheduled_idx", "membership_id", unique=True,
            postgresql_where=text("status = 'scheduled'"),
            sqlite_where=text("status = 'scheduled'"),
        ),
        Index("membership_plan_changes_effective_idx", "status", "effective_on"),
    )

    id: Mapped[int] = mapped_column("plan_change_id", Integer, Identity(), primary_key=True)
    membership_id: Mapped[int] = mapped_column(
        ForeignKey("memberships.membership_id", ondelete="RESTRICT")
    )
    target_plan_id: Mapped[int] = mapped_column(
        ForeignKey("membership_plans.plan_id", ondelete="RESTRICT")
    )
    target_access_scope: Mapped[str] = mapped_column(String(20))
    target_branch_id: Mapped[int | None] = mapped_column(
        ForeignKey("branches.branch_id", ondelete="RESTRICT"), nullable=True
    )
    payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.payment_id", ondelete="RESTRICT"), nullable=True, unique=True
    )
    effective_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'scheduled'"))
    operation_key: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)")
    )


class PgMembershipEvent(PostgresBase):
    """Immutable, member-scoped history of membership lifecycle transitions."""

    __tablename__ = "membership_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('purchased', 'upgraded', 'downgrade_scheduled', "
            "'plan_change_cancelled', 'renewed', 'cancelled', 'reactivated', "
            "'expiration_reminder', 'expired', 'plan_change_applied')",
            name="membership_events_type_check",
        ),
        CheckConstraint("amount >= 0", name="membership_events_amount_check"),
        CheckConstraint("access_scope IN ('single_branch', 'all_branches')", name="membership_events_scope_check"),
        Index("membership_events_membership_created_idx", "membership_id", text("created_at DESC")),
        Index("membership_events_payment_idx", "payment_id"),
        Index(
            "membership_events_expiration_notice_idx", "membership_id", "event_type", "effective_on",
            unique=True,
            postgresql_where=text("event_type IN ('expiration_reminder', 'expired')"),
            sqlite_where=text("event_type IN ('expiration_reminder', 'expired')"),
        ),
    )

    id: Mapped[int] = mapped_column("event_id", Integer, Identity(), primary_key=True)
    membership_id: Mapped[int] = mapped_column(
        ForeignKey("memberships.membership_id", ondelete="RESTRICT")
    )
    event_type: Mapped[str] = mapped_column(String(40))
    plan_id: Mapped[int | None] = mapped_column(
        ForeignKey("membership_plans.plan_id", ondelete="RESTRICT"), nullable=True
    )
    plan_name: Mapped[str] = mapped_column(String(120))
    access_scope: Mapped[str] = mapped_column(String(20))
    branch_id: Mapped[int | None] = mapped_column(
        ForeignKey("branches.branch_id", ondelete="RESTRICT"), nullable=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default=text("0"))
    payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.payment_id", ondelete="RESTRICT"), nullable=True
    )
    effective_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    event_key: Mapped[str] = mapped_column(String(120), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)")
    )


class PgPaymentMethod(PostgresBase):
    __tablename__ = "payment_methods"
    __table_args__ = (Index("payment_methods_member_idx", "member_id", "is_active"),)

    id: Mapped[int] = mapped_column("payment_method_id", Integer, Identity(), primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.member_id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(30))
    provider_customer_reference: Mapped[str | None] = mapped_column(String(150), nullable=True)
    provider_method_reference: Mapped[str] = mapped_column(String(150), unique=True)
    brand: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), server_default=text("timezone('UTC', CURRENT_TIMESTAMP)"))


class PgPasswordResetToken(PostgresBase):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (Index("password_reset_tokens_user_idx", "user_id", text("expires_at DESC")),)

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PgUserRecovery(PostgresBase):
    __tablename__ = "user_recovery"
    __table_args__ = (CheckConstraint("failed_attempts >= 0", name="user_recovery_failed_attempts_check"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    question_key: Mapped[str] = mapped_column(String(40))
    answer_hash: Mapped[str] = mapped_column(Text)
    failed_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PgRecoveryRateLimit(PostgresBase):
    __tablename__ = "recovery_request_limits"
    __table_args__ = (CheckConstraint("request_count >= 0", name="recovery_request_limits_count_check"),)

    remote_key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    request_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
