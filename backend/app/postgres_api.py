"""API adapter for the existing PostgreSQL schema.

This router keeps the current endpoint paths and JSON shapes while querying
the existing users/members/classes tables. It is mounted only when the
configured SQLAlchemy dialect is PostgreSQL. No schema is created here.
"""

from __future__ import annotations

import json
import hashlib
import hmac
import smtplib
import re
import secrets
import calendar
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from email.message import EmailMessage
from threading import RLock
from time import monotonic
from typing import Annotated, Any, Literal
from uuid import uuid4
from weakref import WeakKeyDictionary

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import bindparam, case, delete, func, literal, or_, select, text, union_all, update
from sqlalchemy.exc import IntegrityError, NoSuchTableError
from sqlalchemy import inspect
from sqlalchemy.orm import Session, aliased, joinedload, load_only, selectinload
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from starlette.concurrency import run_in_threadpool

from app.promotions import promo_quote, checkout_amount
from app.schemas import PromoQuoteInput, PromoClassCheckoutInput
from app.time_utils import application_date, application_day_utc_bounds, application_today
from app.auth import DbSession, read_token
from app.postgres_models import (
    PgBranch,
    PgBooking,
    PgBookingEvent,
    PgClassBookingHold,
    PgClass,
    PgClassAttendance,
    PgClassCheckinCode,
    PgClassDetails,
    PgFeedback,
    PgGuestPass,
    PgClassReview,
    PgMember,
    PgMemberConsent,
    PgMemberProfileDetails,
    PgMembership,
    PgMembershipBookingEvent,
    PgMembershipBookingUsage,
    PgMembershipCancellationState,
    PgMembershipEvent,
    PgMembershipPlanChange,
    PgMembershipPlan,
    PgNotification,
    PgPayment,
    PgPaymentMethod,
    PgPasswordResetToken,
    PgRecoveryRateLimit,
    PgRevokedToken,
    PgTrainer,
    PgTrainerBranch,
    PgUser,
    PgUserRecovery,
    PgUserSecurity,
)
from app.schemas import (
    AdminUserCreate,
    AttendanceCheckInInput,
    AttendanceCheckInOut,
    AttendanceMarkInput,
    AttendanceParticipantOut,
    BookingRequest,
    BookingOut,
    BookingHistoryEventOut,
    BranchCreate,
    BranchOut,
    BranchUpdate,
    ClassCreate,
    ClassUpdate,
    AccountDeactivateInput,
    AdminAccountStatusUpdate,
    AdminFeedbackOut,
    ClassReviewCreate,
    ClassReviewOut,
    FeedbackCreate,
    FeedbackOut,
    FeedbackStatusUpdate,
    DemoPaymentInput,
    DemoPaymentSelection,
    DemoVisaCardCreate,
    GuestPassOut,
    GuestPassValidateInput,
    GuestPassValidateOut,
    AdminGuestPassOut,
    GymClassOut,
    LoginInput,
    MembershipCheckoutInput,
    MembershipCheckoutOut,
    MembershipActionOut,
    MembershipChangePreviewOut,
    MembershipHistoryOut,
    MembershipOut,
    MembershipOperationInput,
    MembershipPlanChangeInput,
    MembershipPlanCreate,
    MembershipPlanOut,
    MembershipPlanUpdate,
    PasswordRecoveryRequest,
    PasswordRecoveryReset,
    SecurityQuestionUpdate,
    SecurityRecoveryVerify,
    PaymentMethodOut,
    ProfileUpdate,
    ReviewableClassOut,
    PasswordChangeInput,
    RoleName,
    TokenOut,
    TrainerCreate,
    TrainerOut,
    TrainerBranchUpdate,
    TrainerCheckInCodeOut,
    TrainerClassSessionOut,
    TrainerDashboardOut,
    MemberAttendanceOut,
    TrainerUpdate,
    UserCreate,
    UserOut,
    UserRoleUpdate,
)
from app.config import (
    FRONTEND_BASE_URL,
    PRIVACY_POLICY_VERSION,
    SMTP_FROM,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USE_TLS,
    SMTP_USERNAME,
    TERMS_POLICY_VERSION,
)
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(tags=["PostgreSQL compatibility"])

# Optional feature tables change only through reviewed migrations and process
# restarts. Cache their presence briefly to avoid a schema-inspection roundtrip
# on every schedule request; the short TTL still discovers manually applied
# migrations without requiring a deployment.
_TABLE_PRESENCE_TTL_SECONDS = 30.0
_TABLE_PRESENCE_LOCK = RLock()
_TABLE_PRESENCE_CACHE: WeakKeyDictionary[Any, tuple[float, dict[str, bool]]] = WeakKeyDictionary()
_COLUMN_PRESENCE_CACHE: WeakKeyDictionary[Any, tuple[float, dict[tuple[str, str], bool]]] = WeakKeyDictionary()
bearer = HTTPBearer(auto_error=False)

ACTIVE_BOOKING_VALUES = ("booked", "confirmed", "active", "reserved")
CANCELLED_BOOKING_VALUES = ("cancelled", "canceled")
PAID_VALUES = ("paid", "success", "succeeded", "completed")
DUMMY_PASSWORD_HASH = hash_password("not-a-real-account-password-0000")


class NotificationOutCompat(BaseModel):
    id: int
    kind: str
    class_title: str
    class_starts_at: datetime | None
    amount: Decimal | None
    is_read: bool
    created_at: datetime | None
    title: str = ""
    message: str = ""


class UnreadCountCompat(BaseModel):
    unread: int


class PaymentCreateCompat(DemoPaymentInput):
    booking_id: int


class PaymentOutCompat(BaseModel):
    id: int
    booking_id: int | None
    member_name: str
    member_email: str
    class_title: str | None
    amount: Decimal
    currency: str
    method: str | None
    status: str
    created_at: datetime | None
    paid_at: datetime | None = None


class PaymentHistoryCompat(BaseModel):
    id: int
    booking_id: int | None
    class_title: str | None
    payment_date: datetime | None
    amount: Decimal
    currency: str
    method: str | None
    status: str
    membership_name: str | None = None


class MyBookingPaymentCompat(BaseModel):
    booking_id: int
    payment_id: int | None = None
    gym_class_id: int
    class_title: str
    starts_at: datetime
    price: Decimal
    payment_status: str
    paid_at: datetime | None = None
    booking_type: Literal["single_session", "membership", "free", "guest_pass"] = "single_session"
    membership_name: str | None = None


class ClassOccupancyCompat(BaseModel):
    id: int
    title: str
    trainer: str
    starts_at: datetime
    capacity: int
    booked_count: int
    occupancy_percent: float


class AdminOverviewCompat(BaseModel):
    total_users: int
    users_by_role: dict[str, int]
    total_trainers: int
    total_classes: int
    active_bookings: int
    cancelled_bookings: int
    total_capacity: int
    occupancy_percent: float
    classes: list[ClassOccupancyCompat]


class AdminBookingCompat(BaseModel):
    id: int
    status: str
    created_at: datetime | None = None
    member_name: str
    member_email: str
    class_title: str
    class_starts_at: datetime
    trainer: str


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _naive_utc(value: datetime) -> datetime:
    """Store application datetimes as UTC-naive values for PostgreSQL TIMESTAMP columns."""
    normalized = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return normalized.replace(tzinfo=None)


def _normal_role(value: str) -> str:
    return value.strip().casefold()


def _table_exists(db: Session, table_name: str) -> bool:
    schema = "public" if db.get_bind().dialect.name == "postgresql" else None
    return _tables_exist(db, table_name, schema=schema)[table_name]


def _tables_exist(db: Session, *table_names: str, schema: str | None = None) -> dict[str, bool]:
    """Check several optional tables in one catalog query and briefly cache results."""
    if not table_names:
        return {}
    bind = db.get_bind()
    dialect = bind.dialect.name
    resolved_schema = schema if schema is not None else ("public" if dialect == "postgresql" else None)
    session_cache = db.info.setdefault("_table_exists_cache", {})
    keys = {name: (resolved_schema, name) for name in table_names}
    missing = [name for name, key in keys.items() if key not in session_cache]

    if missing:
        with _TABLE_PRESENCE_LOCK:
            cached_entry = _TABLE_PRESENCE_CACHE.get(bind)
            now = monotonic()
            cached = (
                cached_entry[1].copy()
                if cached_entry and cached_entry[0] > now
                else {}
            )
            unknown = [name for name in missing if name not in cached]
            if unknown:
                if dialect == "postgresql" and resolved_schema is not None:
                    catalog_query = text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = :schema AND table_name IN :names"
                    ).bindparams(bindparam("names", expanding=True))
                    found = set(db.scalars(catalog_query, {"schema": resolved_schema, "names": unknown}).all())
                elif dialect == "sqlite":
                    catalog_query = text(
                        "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN :names"
                    ).bindparams(bindparam("names", expanding=True))
                    found = set(db.scalars(catalog_query, {"names": unknown}).all())
                else:
                    found = {
                        name for name in unknown
                        if inspect(bind).has_table(name, schema=resolved_schema)
                    }
                cached.update({name: name in found for name in unknown})
                _TABLE_PRESENCE_CACHE[bind] = (now + _TABLE_PRESENCE_TTL_SECONDS, cached)
            for name in missing:
                session_cache[keys[name]] = cached[name]

    return {name: bool(session_cache[keys[name]]) for name in table_names}


def _column_exists(db: Session, table_name: str, column_name: str) -> bool:
    """Check a migration-added column without making old-schema reads fail."""
    key = (table_name, column_name)
    session_cache = db.info.setdefault("_column_exists_cache", {})
    if key in session_cache:
        return bool(session_cache[key])
    bind = db.get_bind()
    dialect = bind.dialect.name
    with _TABLE_PRESENCE_LOCK:
        cached_entry = _COLUMN_PRESENCE_CACHE.get(bind)
        now = monotonic()
        cached = (
            cached_entry[1].copy()
            if cached_entry and cached_entry[0] > now
            else {}
        )
        if key not in cached:
            if dialect == "postgresql":
                statement = text(
                    "SELECT 1 FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = :table_name "
                    "AND column_name = :column_name LIMIT 1"
                )
                present = db.scalar(statement, {"table_name": table_name, "column_name": column_name}) is not None
            elif dialect == "sqlite":
                try:
                    present = any(item["name"] == column_name for item in inspect(bind).get_columns(table_name))
                except NoSuchTableError:
                    present = False
            else:
                try:
                    present = any(
                        item["name"] == column_name
                        for item in inspect(bind).get_columns(table_name, schema="public" if dialect == "postgresql" else None)
                    )
                except NoSuchTableError:
                    present = False
            cached[key] = present
            _COLUMN_PRESENCE_CACHE[bind] = (now + _TABLE_PRESENCE_TTL_SECONDS, cached)
        session_cache[key] = cached[key]
    return bool(session_cache[key])


def _require_table(db: Session, table_name: str) -> None:
    if not _table_exists(db, table_name):
        raise HTTPException(
            status_code=503,
            detail="This feature is unavailable until its approved additive database migration is applied.",
        )


def _require_tables(db: Session, *table_names: str) -> None:
    for table_name in table_names:
        _require_table(db, table_name)


def _require_guest_pass_booking_schema(db: Session) -> None:
    _require_table(db, "guest_passes")
    if not (
        _column_exists(db, "guest_passes", "redeemed_by_member_id")
        and _column_exists(db, "guest_passes", "booking_id")
    ):
        raise HTTPException(
            status_code=503,
            detail="Guest Pass booking links are unavailable until the approved additive migration is applied.",
        )


def _bump_session_version(db: Session, user_id: int, *, deactivate: bool = False) -> None:
    now = datetime.now(timezone.utc)
    table = PgUserSecurity.__table__
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = insert(table).values(
        user_id=user_id,
        session_version=1,
        deactivated_at=now if deactivate else None,
        updated_at=now,
    ).on_conflict_do_update(
        index_elements=[table.c.user_id],
        set_={
            "session_version": PgUserSecurity.session_version + 1,
            "deactivated_at": case(
                (deactivate, now), else_=PgUserSecurity.deactivated_at
            ),
            "updated_at": now,
        },
    )
    db.execute(statement)


def _active_expression():
    return func.lower(func.trim(PgBooking.status)).in_(ACTIVE_BOOKING_VALUES)


def _booking_status(value: str) -> str:
    normalized = value.strip().casefold()
    if normalized in ACTIVE_BOOKING_VALUES:
        return "booked"
    if normalized in CANCELLED_BOOKING_VALUES:
        return "cancelled"
    return value.strip()


def _payment_status(value: str) -> str:
    normalized = value.strip().casefold()
    if normalized in PAID_VALUES:
        return "paid"
    if normalized in {"refund", "refunded", "reversed"}:
        return "refunded"
    if normalized in {"failed", "declined", "error"}:
        return "failed"
    if normalized in {"pending", "processing", "unpaid"}:
        return "pending" if normalized != "unpaid" else "unpaid"
    return normalized


def _member_for_user(db: Session, user_id: int) -> PgMember | None:
    return db.scalar(
        select(PgMember)
        .where(PgMember.user_id == user_id)
        .order_by(PgMember.id)
        .limit(1)
    )


def _member_profile_details(db: Session, member_id: int) -> PgMemberProfileDetails | None:
    if not _table_exists(db, "member_profile_details"):
        return None
    return db.get(PgMemberProfileDetails, member_id)


def _branch_out(item: PgBranch) -> BranchOut:
    return BranchOut(
        id=item.id, branch_name=item.name, description=item.description,
        address=item.address, city=item.city, phone=item.phone,
        opening_hours=item.opening_hours, facilities=item.facilities or [],
        is_active=item.is_active, created_at=_utc(item.created_at),
    )


MEMBERSHIP_LIFECYCLE_TABLES = (
    "membership_cancellation_state", "membership_plan_changes", "membership_events",
    "membership_booking_event_links",
)


def _membership_lifecycle_available(db: Session) -> bool:
    return all(_table_exists(db, name) for name in MEMBERSHIP_LIFECYCLE_TABLES)


def _membership_out(
    item: PgMembership,
    plan: PgMembershipPlan | None,
    branch: PgBranch | None,
    *,
    cancel_at_period_end: bool = False,
    scheduled: tuple[PgMembershipPlanChange, PgMembershipPlan, PgBranch | None] | None = None,
    lifecycle_available: bool = False,
    today: date | None = None,
) -> MembershipOut:
    current_day = today or application_today()
    status_value = item.status
    if status_value == "active" and item.end_date and item.end_date < current_day:
        status_value = "expired"
    if plan is None:
        raise HTTPException(status_code=409, detail="Membership plan information is unavailable.")
    remaining_days = (
        max(0, (item.end_date - current_day).days + 1)
        if status_value == "active" and item.end_date else 0
    )
    scheduled_change, scheduled_plan, scheduled_branch = scheduled or (None, None, None)
    return MembershipOut(
        id=item.id, plan_id=plan.id, plan_name=plan.name, price=plan.price,
        duration_months=plan.duration_months, access_scope=item.access_scope,
        branch_id=item.branch_id, branch_name=branch.name if branch else None,
        start_date=item.start_date, end_date=item.end_date, status=status_value,
        payment_id=item.payment_id,
        description=plan.description,
        cancel_at_period_end=cancel_at_period_end,
        days_remaining=remaining_days,
        lifecycle_available=lifecycle_available,
        scheduled_plan_id=scheduled_plan.id if scheduled_plan else None,
        scheduled_plan_name=scheduled_plan.name if scheduled_plan else None,
        scheduled_plan_description=scheduled_plan.description if scheduled_plan else None,
        scheduled_duration_months=scheduled_plan.duration_months if scheduled_plan else None,
        scheduled_access_scope=scheduled_change.target_access_scope if scheduled_change else None,
        scheduled_branch_id=scheduled_change.target_branch_id if scheduled_change else None,
        scheduled_branch_name=scheduled_branch.name if scheduled_branch else None,
        scheduled_effective_on=scheduled_change.effective_on if scheduled_change else None,
        scheduled_payment_id=scheduled_change.payment_id if scheduled_change else None,
    )


def _membership_extras(
    db: Session, memberships: list[PgMembership]
) -> tuple[set[int], dict[int, tuple[PgMembershipPlanChange, PgMembershipPlan, PgBranch | None]]]:
    ids = [item.id for item in memberships]
    if not ids or not _membership_lifecycle_available(db):
        return set(), {}
    cancelled = set(db.scalars(
        select(PgMembershipCancellationState.membership_id).where(
            PgMembershipCancellationState.membership_id.in_(ids),
            PgMembershipCancellationState.cancel_at_period_end.is_(True),
        )
    ).all())
    rows = db.execute(
        select(PgMembershipPlanChange, PgMembershipPlan, PgBranch)
        .join(PgMembershipPlan, PgMembershipPlan.id == PgMembershipPlanChange.target_plan_id)
        .outerjoin(PgBranch, PgBranch.id == PgMembershipPlanChange.target_branch_id)
        .where(
            PgMembershipPlanChange.membership_id.in_(ids),
            PgMembershipPlanChange.status == "scheduled",
        )
    ).all()
    return cancelled, {change.membership_id: (change, plan, branch) for change, plan, branch in rows}


def _add_months(value: date, months: int) -> date:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _record_membership_event(
    db: Session,
    membership: PgMembership,
    event_type: str,
    *,
    plan: PgMembershipPlan | None = None,
    amount: Decimal = Decimal("0"),
    payment: PgPayment | None = None,
    plan_change: PgMembershipPlanChange | None = None,
    effective_on: date | None = None,
    event_key: str,
) -> PgMembershipEvent:
    _require_table(db, "membership_events")
    existing = db.scalar(select(PgMembershipEvent).where(PgMembershipEvent.event_key == event_key))
    if existing is not None:
        return existing
    selected_plan = plan or db.get(
        PgMembershipPlan,
        plan_change.target_plan_id if plan_change is not None else membership.plan_id,
    )
    if selected_plan is None:
        raise HTTPException(status_code=409, detail="Membership plan information is unavailable.")
    event = PgMembershipEvent(
        membership_id=membership.id,
        event_type=event_type,
        plan_id=selected_plan.id,
        plan_name=selected_plan.name,
        access_scope=plan_change.target_access_scope if plan_change is not None else membership.access_scope,
        branch_id=plan_change.target_branch_id if plan_change is not None else membership.branch_id,
        amount=amount,
        payment_id=payment.id if payment else None,
        effective_on=effective_on,
        event_key=event_key[:120],
        created_at=_naive_utc(datetime.now(timezone.utc)),
    )
    db.add(event)
    member = db.get(PgMember, membership.member_id)
    notification_kind = {
        "purchased": "membership_purchased",
        "upgraded": "membership_upgraded",
        "downgrade_scheduled": "membership_downgrade_scheduled",
        "plan_change_cancelled": "membership_plan_change_cancelled",
        "renewed": "membership_renewed",
        "cancelled": "membership_cancelled",
        "reactivated": "membership_reactivated",
        "expiration_reminder": "membership_expiration_reminder",
        "expired": "membership_expired",
        "plan_change_applied": "membership_plan_change_applied",
    }[event_type]
    if member is not None:
        _write_notification(db, member.user_id, notification_kind, amount=amount if amount > 0 else None)
    return event


def _membership_cancelled(db: Session, membership_id: int) -> bool:
    if not _table_exists(db, "membership_cancellation_state"):
        return False
    state = db.get(PgMembershipCancellationState, membership_id)
    return bool(state and state.cancel_at_period_end)


def _has_scheduled_membership_change(db: Session, membership_id: int) -> bool:
    if not _table_exists(db, "membership_plan_changes"):
        return False
    return db.scalar(select(PgMembershipPlanChange.id).where(
        PgMembershipPlanChange.membership_id == membership_id,
        PgMembershipPlanChange.status == "scheduled",
    ).limit(1)) is not None


def _apply_due_membership_changes(db: Session, member_id: int, today: date) -> bool:
    if not _table_exists(db, "membership_plan_changes"):
        return False
    due = db.scalars(
        select(PgMembershipPlanChange)
        .join(PgMembership, PgMembership.id == PgMembershipPlanChange.membership_id)
        .where(
            PgMembership.member_id == member_id,
            PgMembershipPlanChange.status == "scheduled",
            PgMembershipPlanChange.effective_on <= today,
        )
        .order_by(PgMembershipPlanChange.id)
        .with_for_update()
    ).all()
    changed = False
    for item in due:
        membership = db.get(PgMembership, item.membership_id, with_for_update=True)
        target = db.get(PgMembershipPlan, item.target_plan_id)
        payment = db.get(PgPayment, item.payment_id)
        if membership is None or target is None:
            # Keep the scheduled record visible for support review instead of
            # applying a plan whose payment or target has become inconsistent.
            continue
        if item.payment_id is not None and (payment is None or _payment_status(payment.status) != "paid"):
            continue
        if item.payment_id is None and target.price > 0:
            continue
        membership.plan_id = target.id
        membership.access_scope = item.target_access_scope
        membership.branch_id = item.target_branch_id
        membership.start_date = item.effective_on
        membership.end_date = _add_months(item.effective_on, target.duration_months)
        membership.status = "active"
        membership.payment_id = payment.id if payment is not None else None
        item.status = "applied"
        item.updated_at = _naive_utc(datetime.now(timezone.utc))
        state = db.get(PgMembershipCancellationState, membership.id)
        if state is not None:
            state.cancel_at_period_end = False
            state.updated_at = _naive_utc(datetime.now(timezone.utc))
        _record_membership_event(
            db, membership, "plan_change_applied", plan=target, amount=Decimal("0"),
            payment=payment, effective_on=item.effective_on,
            event_key=f"plan-apply:{item.id}",
        )
        changed = True
    return changed


def _refresh_membership_lifecycle(db: Session, member_id: int, today: date | None = None) -> bool:
    """Apply due paid changes and emit one-time expiry notices without a worker service."""
    if not _membership_lifecycle_available(db):
        return False
    current_day = today or application_today()
    changed = _apply_due_membership_changes(db, member_id, current_day)
    active = db.scalars(
        select(PgMembership).where(
            PgMembership.member_id == member_id,
            PgMembership.status == "active",
        ).order_by(PgMembership.id).with_for_update()
    ).all()
    for membership in active:
        if membership.end_date is None:
            continue
        plan = db.get(PgMembershipPlan, membership.plan_id)
        if membership.end_date < current_day:
            membership.status = "expired"
            _record_membership_event(
                db, membership, "expired", plan=plan, effective_on=membership.end_date,
                event_key=f"membership-expired:{membership.id}:{membership.end_date.isoformat()}",
            )
            changed = True
        elif 0 <= (membership.end_date - current_day).days <= 7:
            reminder_key = f"membership-reminder:{membership.id}:{membership.end_date.isoformat()}"
            existing = db.scalar(select(PgMembershipEvent.id).where(PgMembershipEvent.event_key == reminder_key))
            if existing is None:
                _record_membership_event(
                    db, membership, "expiration_reminder", plan=plan,
                    effective_on=membership.end_date, event_key=reminder_key,
                )
                changed = True
    if changed:
        db.commit()
    return changed


def _membership_for_member(
    db: Session, membership_id: int, member_id: int, *, lock: bool = True
) -> PgMembership:
    statement = select(PgMembership).where(
        PgMembership.id == membership_id,
        PgMembership.member_id == member_id,
    )
    if lock:
        statement = statement.with_for_update()
    membership = db.scalar(statement)
    if membership is None:
        # Keep another member's membership indistinguishable from a missing ID.
        raise HTTPException(status_code=404, detail="This membership could not be found.")
    return membership


def _membership_view(db: Session, membership: PgMembership) -> MembershipOut:
    plan = db.get(PgMembershipPlan, membership.plan_id)
    branch = db.get(PgBranch, membership.branch_id) if membership.branch_id else None
    scheduled = None
    if _membership_lifecycle_available(db):
        row = db.execute(
            select(PgMembershipPlanChange, PgMembershipPlan, PgBranch)
            .join(PgMembershipPlan, PgMembershipPlan.id == PgMembershipPlanChange.target_plan_id)
            .outerjoin(PgBranch, PgBranch.id == PgMembershipPlanChange.target_branch_id)
            .where(
                PgMembershipPlanChange.membership_id == membership.id,
                PgMembershipPlanChange.status == "scheduled",
            )
        ).first()
        scheduled = row
    return _membership_out(
        membership, plan, branch,
        cancel_at_period_end=_membership_cancelled(db, membership.id),
        scheduled=scheduled,
        lifecycle_available=_membership_lifecycle_available(db),
    )


def _set_membership_cancellation(
    db: Session, membership_id: int, cancel_at_period_end: bool
) -> None:
    table = PgMembershipCancellationState.__table__
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    now = _naive_utc(datetime.now(timezone.utc))
    db.execute(
        insert(table)
        .values(
            membership_id=membership_id,
            cancel_at_period_end=cancel_at_period_end,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[table.c.membership_id],
            set_={"cancel_at_period_end": cancel_at_period_end, "updated_at": now},
        )
    )


def _membership_covers_class_date(
    db: Session, membership: PgMembership, class_day: date, branch_id: int | None
) -> tuple[bool, PgMembershipPlan | None]:
    """Check paid-date coverage, including a paid scheduled next-period plan."""
    access = _membership_access_for_date(db, membership, class_day)
    if access is None:
        return False, None
    plan, access_scope, access_branch_id = access
    return (
        access_scope == "all_branches" or (access_scope == "single_branch" and access_branch_id == branch_id),
        plan,
    )


def _membership_access_for_date(
    db: Session, membership: PgMembership, class_day: date
) -> tuple[PgMembershipPlan, str, int | None] | None:
    """Return the paid plan whose date range covers the class, if any."""
    if membership.status != "active":
        return None
    if membership.start_date and membership.end_date and membership.start_date <= class_day <= membership.end_date:
        plan = db.get(PgMembershipPlan, membership.plan_id)
        if plan:
            return plan, membership.access_scope, membership.branch_id
    if _table_exists(db, "membership_plan_changes"):
        scheduled = db.scalar(
            select(PgMembershipPlanChange).where(
                PgMembershipPlanChange.membership_id == membership.id,
                PgMembershipPlanChange.status == "scheduled",
                PgMembershipPlanChange.effective_on <= class_day,
            ).order_by(PgMembershipPlanChange.effective_on.desc()).limit(1)
        )
        if scheduled:
            plan = db.get(PgMembershipPlan, scheduled.target_plan_id)
            period_end = _add_months(scheduled.effective_on, plan.duration_months) if plan else None
            if plan and period_end and scheduled.effective_on <= class_day <= period_end:
                return plan, scheduled.target_access_scope, scheduled.target_branch_id
    return None


def _eligible_member_membership(
    db: Session, member_id: int, class_day: date, branch_id: int | None
) -> tuple[PgMembership, PgMembershipPlan] | None:
    items = db.scalars(
        select(PgMembership).where(
            PgMembership.member_id == member_id,
            PgMembership.status == "active",
        ).order_by(PgMembership.id.desc()).with_for_update()
    ).all()
    for item in items:
        covered, plan = _membership_covers_class_date(db, item, class_day, branch_id)
        if covered and plan is not None:
            return item, plan
    return None


def _membership_target(
    db: Session, plan_id: int, branch_id: int | None
) -> tuple[PgMembershipPlan, int | None, PgBranch | None]:
    plan = db.get(PgMembershipPlan, plan_id)
    if plan is None or not plan.is_active:
        raise HTTPException(status_code=404, detail="This membership plan is unavailable.")
    if plan.access_scope == "single_branch":
        branch = db.get(PgBranch, branch_id) if branch_id else None
        if branch is None or not branch.is_active:
            raise HTTPException(status_code=422, detail="Select an active branch for this membership.")
        return plan, branch.id, branch
    return plan, None, None


def _membership_remaining_term_months(
    db: Session, membership: PgMembership, current_plan: PgMembershipPlan, today: date
) -> Decimal:
    """Estimate the paid term remaining, including early manual renewals.

    Lifecycle events preserve each purchased period. Use them when present so
    an early renewal is not mistaken for part of the original single term.
    Older memberships without those events fall back to their stored date span.
    """
    if membership.end_date is None or membership.end_date < today:
        return Decimal("0")
    remaining_days = Decimal((membership.end_date - today).days + 1)
    if _table_exists(db, "membership_events"):
        period_query = (
            select(PgMembershipEvent.effective_on, PgMembershipPlan.duration_months)
            .join(PgMembershipPlan, PgMembershipPlan.id == PgMembershipEvent.plan_id)
            .where(
                PgMembershipEvent.membership_id == membership.id,
                PgMembershipEvent.event_type.in_(("purchased", "renewed", "plan_change_applied")),
                PgMembershipEvent.effective_on.is_not(None),
            )
            .order_by(PgMembershipEvent.effective_on, PgMembershipEvent.id)
        )
        if membership.start_date is not None:
            period_query = period_query.where(PgMembershipEvent.effective_on >= membership.start_date)
        periods = db.execute(period_query).all()
        paid_months = Decimal("0")
        covered_days = 0
        for period_start, duration_months in periods:
            if period_start is None or period_start > membership.end_date:
                continue
            period_end = min(_add_months(period_start, duration_months), membership.end_date)
            overlap_start = max(period_start, today)
            if overlap_start > period_end:
                continue
            full_period_days = max(1, (_add_months(period_start, duration_months) - period_start).days + 1)
            period_days = (period_end - overlap_start).days + 1
            paid_months += Decimal(duration_months) * Decimal(period_days) / Decimal(full_period_days)
            covered_days += period_days
        if covered_days >= int(remaining_days) and paid_months > 0:
            return paid_months

    if membership.start_date is None:
        normal_period_days = max(1, (_add_months(today, current_plan.duration_months) - today).days + 1)
        return remaining_days * Decimal(current_plan.duration_months) / Decimal(normal_period_days)

    total_days = max(1, (membership.end_date - membership.start_date).days + 1)
    normal_period_days = max(
        1,
        (_add_months(membership.start_date, current_plan.duration_months) - membership.start_date).days + 1,
    )
    estimated_periods = max(
        1,
        int((Decimal(total_days) / Decimal(normal_period_days)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
    )
    total_months = Decimal(current_plan.duration_months * estimated_periods)
    return remaining_days * total_months / Decimal(total_days)


def _membership_change_preview(
    membership: PgMembership,
    current_plan: PgMembershipPlan,
    target_plan: PgMembershipPlan,
    target_branch_id: int | None,
    target_branch: PgBranch | None,
    today: date,
    remaining_term_months: Decimal | None = None,
) -> MembershipChangePreviewOut:
    if membership.status != "active" or membership.start_date is None or membership.end_date is None or membership.end_date < today:
        raise HTTPException(status_code=409, detail="Only a current, unexpired membership can change plans.")
    remaining_days = (membership.end_date - today).days + 1
    total_days = max(1, (membership.end_date - membership.start_date).days + 1)
    current_monthly = current_plan.price / Decimal(current_plan.duration_months)
    target_monthly = target_plan.price / Decimal(target_plan.duration_months)
    expands_access = current_plan.access_scope == "single_branch" and target_plan.access_scope == "all_branches"
    change_type = "upgrade" if target_monthly > current_monthly or expands_access else "downgrade"
    effective_on = today if change_type == "upgrade" else membership.end_date + timedelta(days=1)
    if change_type == "upgrade":
        term_months = remaining_term_months if remaining_term_months is not None else (
            Decimal(remaining_days) * Decimal(current_plan.duration_months) / Decimal(total_days)
        )
        amount = max(Decimal("0"), target_monthly - current_monthly) * term_months
        amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    else:
        # The new period is charged now, then begins after the current paid term.
        amount = target_plan.price
    return MembershipChangePreviewOut(
        membership_id=membership.id,
        current_plan_name=current_plan.name,
        target_plan_id=target_plan.id,
        target_plan_name=target_plan.name,
        target_price=target_plan.price,
        target_duration_months=target_plan.duration_months,
        target_description=target_plan.description,
        target_access_scope=target_plan.access_scope,
        target_branch_id=target_branch_id,
        target_branch_name=target_branch.name if target_branch else None,
        change_type=change_type,
        amount=amount,
        effective_on=effective_on,
        remaining_days=remaining_days,
    )


def _send_password_reset_email(email: str, raw_token: str) -> None:
    if not SMTP_HOST or not SMTP_FROM:
        raise RuntimeError("Password reset email is not configured.")
    message = EmailMessage()
    message["Subject"] = "Gym Booking System password reset"
    message["From"] = SMTP_FROM
    message["To"] = email
    message.set_content(
        "Use the link below to choose a new password. It expires in 20 minutes and can be used once.\n\n"
        f"{FRONTEND_BASE_URL}/reset-password?token={raw_token}\n\n"
        "If you did not request this, ignore this email."
    )
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=12) as smtp:
        if SMTP_USE_TLS:
            smtp.starttls()
        if SMTP_USERNAME:
            smtp.login(SMTP_USERNAME, SMTP_PASSWORD)
        smtp.send_message(message)


def _allow_recovery_request(db: Session, remote_host: str) -> bool:
    _require_table(db, "recovery_request_limits")
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=15)
    table = PgRecoveryRateLimit.__table__
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    expired = table.c.window_started_at <= cutoff
    statement = insert(table).values(
        remote_key_hash=hashlib.sha256(remote_host.encode("utf-8", "ignore")).hexdigest(),
        window_started_at=now,
        request_count=1,
    ).on_conflict_do_update(
        index_elements=[table.c.remote_key_hash],
        set_={
            "window_started_at": case((expired, now), else_=table.c.window_started_at),
            "request_count": case((expired, 1), else_=table.c.request_count + 1),
        },
    ).returning(table.c.request_count)
    count = db.execute(statement).scalar_one()
    db.commit()
    return count <= 10


def _age_on(birth_date: date | None, today: date | None = None) -> int | None:
    if birth_date is None:
        return None
    today = today or application_today()
    return today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))


def _user_out(
    user: PgUser,
    member: PgMember | None = None,
    details: PgMemberProfileDetails | None = None,
) -> UserOut:
    profile = member or (user.member_profiles[0] if user.member_profiles else None)
    trainer = user.trainer_record if _normal_role(user.role) == "trainer" else None
    display_name = trainer.full_name if trainer else profile.full_name if profile else user.username
    display_email = trainer.email if trainer else profile.email if profile else ""
    return UserOut(
        id=user.id,
        username=user.username,
        name=display_name,
        email=display_email,
        role=_normal_role(user.role),
        trainer_id=user.trainer_id,
        is_active=not (user.security and user.security.deactivated_at is not None),
        created_at=_utc(trainer.created_at) if trainer else _utc(profile.created_at) if profile else None,
        date_of_birth=details.date_of_birth if details else None,
        age=_age_on(details.date_of_birth) if details else None,
        phone_number=details.phone_number if details else None,
        gender=details.gender if details else None,
    )


def _class_out(item: PgClass) -> GymClassOut:
    start = _utc(item.starts_at) or item.starts_at
    details = getattr(item, "_expansion_details", None)
    branch = getattr(item, "_expansion_branch", None)
    attached_count = getattr(item, "_active_booking_count", None)
    active_booking_count = int(item.booked_count if attached_count is None else attached_count)
    pending_hold_count = int(getattr(item, "pending_hold_count", 0))
    return GymClassOut(
        id=item.id,
        title=item.title,
        description=(details.description if details and details.description else item.description),
        trainer=item.trainer,
        trainer_id=item.trainer_id,
        starts_at=start,
        ends_at=_utc(item.ends_at),
        duration_minutes=item.duration_minutes,
        capacity=item.capacity,
        booked_count=active_booking_count + pending_hold_count,
        remaining_capacity=max(0, item.capacity - active_booking_count - pending_hold_count),
        location=(details.exact_location if details and details.exact_location else item.location),
        price=item.price,
        average_rating=getattr(item, "_average_rating", None),
        review_count=int(getattr(item, "_review_count", 0)),
        branch_id=details.branch_id if details else None,
        branch_name=branch.name if branch else None,
        branch_address=branch.address if branch else None,
        class_type=details.class_type if details else None,
        difficulty_level=details.difficulty_level if details else None,
        trainer_specialization=item.trainer_record.specialization if item.trainer_record else None,
        exact_location=details.exact_location if details else None,
        what_to_bring=details.what_to_bring if details else None,
        class_rules=details.class_rules if details else None,
        cancellation_policy=details.cancellation_policy if details else None,
    )


def _attach_class_details(db: Session, rows: list[PgClass]) -> list[PgClass]:
    if not rows:
        return rows
    class_ids = [row.id for row in rows]
    active_counts = db.execute(
        select(PgBooking.gym_class_id, func.count(PgBooking.id))
        .where(PgBooking.gym_class_id.in_(class_ids), _active_expression())
        .group_by(PgBooking.gym_class_id)
    ).all()
    active_by_class = {class_id: int(count) for class_id, count in active_counts}
    for row in rows:
        setattr(row, "_active_booking_count", active_by_class.get(row.id, 0))
    _attach_pending_hold_counts(db, rows)
    if not _table_exists(db, "class_details"):
        return rows
    details = db.scalars(
        select(PgClassDetails).where(PgClassDetails.class_id.in_(class_ids))
    ).all()
    details_by_class = {item.class_id: item for item in details}
    branch_ids = list({item.branch_id for item in details})
    branches = db.scalars(select(PgBranch).where(PgBranch.id.in_(branch_ids))).all() if branch_ids else []
    branches_by_id = {item.id: item for item in branches}
    for row in rows:
        detail = details_by_class.get(row.id)
        setattr(row, "_expansion_details", detail)
        setattr(row, "_expansion_branch", branches_by_id.get(detail.branch_id) if detail else None)
    return rows


def _attach_class_review_summaries(db: Session, rows: list[PgClass]) -> None:
    """Attach all-time review aggregates without limiting them to the preview list."""
    if not rows:
        return
    for row in rows:
        setattr(row, "_average_rating", None)
        setattr(row, "_review_count", 0)
    if not _table_exists(db, "class_reviews"):
        return
    summaries = db.execute(
        select(
            PgClassReview.class_id,
            func.avg(PgClassReview.rating),
            func.count(PgClassReview.id),
        )
        .where(PgClassReview.class_id.in_([row.id for row in rows]))
        .group_by(PgClassReview.class_id)
    ).all()
    by_class = {
        class_id: (float(average), int(count))
        for class_id, average, count in summaries
        if count
    }
    for row in rows:
        average, count = by_class.get(row.id, (None, 0))
        setattr(row, "_average_rating", average)
        setattr(row, "_review_count", count)


def _attach_pending_hold_counts(db: Session, rows: list[PgClass]) -> None:
    if not rows or not _table_exists(db, "class_booking_holds"):
        return
    now = datetime.now(timezone.utc)
    counts = db.execute(
        select(PgClassBookingHold.class_id, func.count(PgClassBookingHold.id))
        .where(
            PgClassBookingHold.class_id.in_([item.id for item in rows]),
            PgClassBookingHold.status == "pending",
            PgClassBookingHold.expires_at > now,
        )
        .group_by(PgClassBookingHold.class_id)
    ).all()
    by_class = {class_id: int(count) for class_id, count in counts}
    for item in rows:
        item.pending_hold_count = by_class.get(item.id, 0)


def _class_metadata(db: Session, class_id: int) -> PgClassDetails | None:
    if not _table_exists(db, "class_details"):
        return None
    return db.get(PgClassDetails, class_id)


def _booking_out(item: PgBooking) -> BookingOut:
    return BookingOut(
        id=item.id,
        status=_booking_status(item.status),
        created_at=None,
        gym_class=_class_out(item.gym_class),
        booking_type=getattr(
            item, "_booking_type",
            "free" if item.gym_class.price is None or item.gym_class.price <= 0 else "single_session",
        ),
        membership_name=getattr(item, "_membership_name", None),
    )


def _attach_booking_payment_context(db: Session, bookings: list[PgBooking]) -> None:
    if not bookings:
        return
    booking_ids = [item.id for item in bookings]
    guest_pass_booking_ids: set[int] = set()
    if _table_exists(db, "guest_passes") and _column_exists(db, "guest_passes", "booking_id"):
        guest_pass_booking_ids = set(db.scalars(
            select(PgGuestPass.booking_id).where(PgGuestPass.booking_id.in_(booking_ids))
        ).all())
    covered: dict[int, str] = {}
    if _table_exists(db, "membership_booking_usage"):
        rows = db.execute(
            select(PgMembershipBookingUsage.booking_id, PgMembershipPlan.name)
            .join(PgMembership, PgMembership.id == PgMembershipBookingUsage.membership_id)
            .join(PgMembershipPlan, PgMembershipPlan.id == PgMembership.plan_id)
            .where(PgMembershipBookingUsage.booking_id.in_(booking_ids))
        ).all()
        covered = {booking_id: name for booking_id, name in rows}
    snapshots: dict[int, str | None] = {}
    covered_ids = list(covered)
    if covered_ids and _table_exists(db, "membership_booking_event_links") and _table_exists(db, "booking_events"):
        snapshot_rows = db.execute(
            select(PgBookingEvent.booking_id, PgMembershipBookingEvent.plan_name)
            .join(PgMembershipBookingEvent, PgMembershipBookingEvent.event_id == PgBookingEvent.id)
            .where(
                PgBookingEvent.booking_id.in_(covered_ids),
                func.lower(func.trim(PgBookingEvent.status)).in_(ACTIVE_BOOKING_VALUES),
            )
            .order_by(
                PgBookingEvent.booking_id,
                PgBookingEvent.occurred_at.desc().nullslast(),
                PgBookingEvent.id.desc(),
            )
        ).all()
        for booking_id, plan_name in snapshot_rows:
            snapshots.setdefault(booking_id, plan_name)
    for booking in bookings:
        membership_name = snapshots.get(booking.id, covered.get(booking.id))
        is_membership_booking = booking.id in covered
        setattr(booking, "_booking_type", "guest_pass" if booking.id in guest_pass_booking_ids else (
            "membership" if is_membership_booking else (
            "free" if booking.gym_class.price is None or booking.gym_class.price <= 0 else "single_session"
        )))
        if booking.id in covered and booking.id in snapshots and snapshots[booking.id] is None:
            # The migration links older covered bookings without inventing the
            # historical plan name. Keep the booking type while leaving its
            # unprovable plan label blank.
            membership_name = None
        setattr(booking, "_membership_name", membership_name)


def _record_booking_event(db: Session, booking: PgBooking, status_value: str) -> None:
    # The append-only history table is additive and not required until its
    # reviewed migration is applied. Core booking operations remain available
    # on the existing schema in the meantime.
    if not _table_exists(db, "booking_events"):
        return
    event = PgBookingEvent(
        event_key=f"api-{uuid4().hex}",
        booking_id=booking.id,
        member_id=booking.member_id,
        class_id=booking.gym_class_id,
        status=status_value,
        occurred_at=datetime.now(timezone.utc),
    )
    db.add(event)
    if _table_exists(db, "membership_booking_event_links") and _table_exists(db, "membership_booking_usage"):
        db.flush()
        membership_id = db.scalar(
            select(PgMembershipBookingUsage.membership_id).where(
                PgMembershipBookingUsage.booking_id == booking.id
            )
        )
        if membership_id is not None:
            membership = db.get(PgMembership, membership_id)
            plan_name = None
            if status_value == "cancelled":
                previous_confirmed = db.execute(
                    select(PgMembershipBookingEvent.plan_name)
                    .join(PgBookingEvent, PgBookingEvent.id == PgMembershipBookingEvent.event_id)
                    .where(
                        PgBookingEvent.booking_id == booking.id,
                        func.lower(func.trim(PgBookingEvent.status)).in_(ACTIVE_BOOKING_VALUES),
                        PgMembershipBookingEvent.plan_name.is_not(None),
                    )
                    .order_by(PgBookingEvent.occurred_at.desc().nullslast(), PgBookingEvent.id.desc())
                    .limit(1)
                ).scalar_one_or_none()
                plan_name = previous_confirmed
            else:
                plan = db.get(PgMembershipPlan, membership.plan_id) if membership else None
                plan_name = plan.name if plan else None
            db.add(PgMembershipBookingEvent(
                event_id=event.id, membership_id=membership_id,
                plan_name=plan_name,
            ))


def _trainer_out(
    item: PgTrainer,
    *,
    average_rating: float | None = None,
    review_count: int = 0,
) -> TrainerOut:
    return TrainerOut(
        id=item.id,
        full_name=item.full_name,
        specialization=item.specialization,
        experience=item.experience or 0,
        description=None,
        email=item.email,
        phone=item.phone,
        created_at=_utc(item.created_at),
        average_rating=average_rating,
        review_count=review_count,
    )


def _payment_out(item: PgPayment, fallback_class_title: str | None = None) -> PaymentOutCompat:
    if item.booking is not None and item.booking.member_id != item.member_id:
        raise HTTPException(status_code=409, detail="The payment and booking member do not match.")
    class_title = (
        item.booking.gym_class.title if item.booking and item.booking.gym_class else fallback_class_title
    )
    return PaymentOutCompat(
        id=item.id,
        booking_id=item.booking_id,
        member_name=item.member.full_name,
        member_email=item.member.email,
        class_title=class_title,
        amount=item.amount,
        currency=item.currency,
        method=item.method,
        status=_payment_status(item.status),
        created_at=_utc(item.created_at),
        paid_at=_utc(item.paid_at),
    )


def _payment_history_out(
    item: PgPayment,
    fallback_class_title: str | None = None,
    membership_name: str | None = None,
) -> PaymentHistoryCompat:
    if item.booking is not None and item.booking.member_id != item.member_id:
        raise HTTPException(status_code=409, detail="The payment and booking member do not match.")
    class_title = (
        item.booking.gym_class.title if item.booking and item.booking.gym_class else fallback_class_title
    )
    return PaymentHistoryCompat(
        id=item.id,
        booking_id=item.booking_id,
        class_title=class_title,
        payment_date=_utc(item.paid_at or item.created_at),
        amount=item.amount,
        currency=item.currency,
        method=item.method,
        status=_payment_status(item.status),
        membership_name=membership_name,
    )


def _payment_related_titles(
    db: Session, payments: list[PgPayment]
) -> tuple[dict[int, str], dict[int, str]]:
    """Fetch legacy hold and membership display names in batches, not per payment."""
    payment_ids = [item.id for item in payments]
    if not payment_ids:
        return {}, {}

    class_titles: dict[int, str] = {}
    membership_names: dict[int, str] = {}
    if _table_exists(db, "class_booking_holds"):
        hold_rows = db.execute(
            select(PgClassBookingHold.payment_id, PgClass.title)
            .join(PgClass, PgClass.id == PgClassBookingHold.class_id)
            .where(PgClassBookingHold.payment_id.in_(payment_ids))
        ).all()
        class_titles.update({payment_id: title for payment_id, title in hold_rows})
    if _table_exists(db, "memberships"):
        membership_rows = db.execute(
            select(PgMembership.payment_id, PgMembershipPlan.name)
            .join(PgMembershipPlan, PgMembershipPlan.id == PgMembership.plan_id)
            .where(PgMembership.payment_id.in_(payment_ids))
        ).all()
        membership_names.update({payment_id: name for payment_id, name in membership_rows})
    if _table_exists(db, "membership_events"):
        event_rows = db.execute(
            select(PgMembershipEvent.payment_id, PgMembershipEvent.plan_name)
            .where(
                PgMembershipEvent.payment_id.in_(payment_ids),
                PgMembershipEvent.payment_id.is_not(None),
            )
            .order_by(PgMembershipEvent.id)
        ).all()
        for payment_id, plan_name in event_rows:
            membership_names[payment_id] = plan_name
    return class_titles, membership_names


def _canonical_notification_kind(value: str | None) -> str:
    if not value:
        return "other"
    normalized = re.sub(r"[^a-z]+", "_", value.casefold()).strip("_")
    aliases = {
        "booking": "booking_confirmed",
        "booked": "booking_confirmed",
        "booking_created": "booking_confirmed",
        "booking_confirmed": "booking_confirmed",
        "guest_pass_redeemed": "guest_pass_redeemed",
        "cancellation": "booking_cancelled",
        "cancelled": "booking_cancelled",
        "canceled": "booking_cancelled",
        "booking_cancelled": "booking_cancelled",
        "booking_canceled": "booking_cancelled",
        "payment": "payment_confirmed",
        "paid": "payment_confirmed",
        "payment_received": "payment_confirmed",
        "payment_confirmed": "payment_confirmed",
        "class_changed": "class_changed",
        "schedule_changed": "class_changed",
        "class_updated": "class_changed",
        "membership_purchased": "membership_purchased",
        "membership_upgraded": "membership_upgraded",
        "membership_downgrade_scheduled": "membership_downgrade_scheduled",
        "membership_plan_change_cancelled": "membership_plan_change_cancelled",
        "membership_renewed": "membership_renewed",
        "membership_cancelled": "membership_cancelled",
        "membership_reactivated": "membership_reactivated",
        "membership_expiration_reminder": "membership_expiration_reminder",
        "membership_expired": "membership_expired",
        "membership_plan_change_applied": "membership_plan_change_applied",
        "payment_refunded": "payment_refunded",
        "payment_failed": "payment_failed",
    }
    return aliases.get(normalized, "other")


def _notification_out(item: PgNotification) -> NotificationOutCompat:
    payload = item.app_payload
    return NotificationOutCompat(
        id=item.id,
        kind=_canonical_notification_kind(item.kind),
        class_title=item.class_title,
        class_starts_at=_utc(item.class_starts_at),
        amount=item.amount,
        is_read=item.is_read,
        created_at=_utc(item.created_at),
        title=item.title,
        message="" if payload else item.message,
    )


def _write_notification(
    db: Session,
    user_id: int,
    kind: str,
    gym_class: PgClass | None = None,
    amount: Decimal | None = None,
) -> None:
    payload: dict[str, Any] = {"_gym_event": 1}
    if gym_class is not None:
        payload["class_title"] = gym_class.title
        payload["class_starts_at"] = _utc(gym_class.starts_at).isoformat() if gym_class.starts_at else None
    if amount is not None:
        payload["amount"] = str(amount)
    db.add(
        PgNotification(
            user_id=user_id,
            title=kind,
            message=json.dumps(payload, ensure_ascii=False),
            kind=kind,
            is_read=False,
            created_at=_naive_utc(datetime.now(timezone.utc)),
        )
    )


def _require_class_extension_fields(description: str, location: str) -> None:
    if description.strip() or location.strip():
        raise HTTPException(
            status_code=422,
            detail=(
                "The current PostgreSQL classes table has no description or location columns. "
                "Those fields must remain empty until an approved additive metadata migration is applied."
            ),
        )


def get_current_pg_user(
    db: DbSession,
    payload: Annotated[dict, Depends(read_token)],
) -> PgUser:
    token_id = payload.get("jti")
    user_id = payload.get("sub")
    if not token_id or not user_id:
        raise HTTPException(status_code=401, detail="Please sign in again.")
    if db.get(PgRevokedToken, token_id):
        raise HTTPException(status_code=401, detail="Please sign in again.")
    try:
        user = db.scalar(
            select(PgUser)
            .options(selectinload(PgUser.member_profiles))
            .where(PgUser.id == int(user_id))
        )
    except (TypeError, ValueError):
        user = None
    if user is None:
        raise HTTPException(status_code=401, detail="Please sign in again.")
    security = db.get(PgUserSecurity, user.id) if _table_exists(db, "user_security") else None
    if security and security.deactivated_at is not None:
        raise HTTPException(status_code=401, detail="This account is deactivated.")
    try:
        token_version = int(payload.get("sv", 0))
    except (TypeError, ValueError):
        token_version = -1
    if token_version != (security.session_version if security else 0):
        raise HTTPException(status_code=401, detail="Your session has ended. Please sign in again.")
    return user


PgCurrentUser = Annotated[PgUser, Depends(get_current_pg_user)]


def require_pg_roles(*roles: str):
    allowed = {role.casefold() for role in roles}

    def role_check(user: PgCurrentUser) -> PgUser:
        if _normal_role(user.role) not in allowed:
            raise HTTPException(status_code=403, detail="Your account does not have permission for this action.")
        return user

    return role_check


PgManagers = Annotated[PgUser, Depends(require_pg_roles("staff", "admin"))]
PgAdmins = Annotated[PgUser, Depends(require_pg_roles("admin"))]


def _create_unique_username(db: Session, email: str) -> str:
    source = email.partition("@")[0].casefold()
    stem = re.sub(r"[^a-z0-9._-]+", "", source).strip("._-")[:32] or "member"
    for _ in range(30):
        candidate = f"{stem}-{secrets.token_hex(4)}"
        if db.scalar(select(PgUser.id).where(PgUser.username == candidate)) is None:
            return candidate
    raise HTTPException(status_code=503, detail="Could not allocate a unique account name. Please try again.")


def _member_required(db: Session, user: PgUser) -> PgMember:
    if _normal_role(user.role) != "member":
        raise HTTPException(status_code=403, detail="This action is available to Member accounts only.")
    member = _member_for_user(db, user.id)
    if member is None:
        raise HTTPException(status_code=403, detail="This action is available to member accounts with a member profile.")
    return member


@router.post("/api/auth/register", response_model=TokenOut, status_code=201)
def register(payload: UserCreate, db: DbSession) -> TokenOut:
    _require_tables(db, "member_profile_details", "member_consents")
    if db.scalar(select(PgMember.id).where(func.lower(PgMember.email) == payload.email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = PgUser(
        username=_create_unique_username(db, payload.email),
        password_hash=hash_password(payload.password),
        role="member",
    )
    member = PgMember(
        full_name=payload.name,
        email=payload.email,
        created_at=_naive_utc(datetime.now(timezone.utc)),
    )
    user.member_profiles.append(member)
    db.add(user)
    try:
        db.flush()
        now = _naive_utc(datetime.now(timezone.utc))
        db.add(PgMemberProfileDetails(
            member_id=member.id,
            date_of_birth=payload.date_of_birth,
            phone_number=payload.phone_number,
            gender=payload.gender,
        ))
        db.add(PgMemberConsent(
            member_id=member.id,
            terms_accepted_at=now,
            terms_policy_version=TERMS_POLICY_VERSION,
            privacy_accepted_at=now,
            privacy_policy_version=PRIVACY_POLICY_VERSION,
            marketing_opt_in=payload.marketing_opt_in,
            marketing_consented_at=now if payload.marketing_opt_in else None,
        ))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email or username already exists.") from exc
    db.refresh(user)
    token, _jti, _expires = create_access_token(user.id)
    return TokenOut(access_token=token, user=_user_out(user, member, _member_profile_details(db, member.id)))


@router.post("/api/auth/login", response_model=TokenOut)
def login(payload: LoginInput, db: DbSession) -> TokenOut:
    identifier = payload.email.strip()
    member = db.scalar(
        select(PgMember)
        .options(joinedload(PgMember.user).selectinload(PgUser.member_profiles))
        .where(func.lower(PgMember.email) == identifier.casefold())
        .limit(1)
    )
    user = member.user if member else None
    if user is None:
        user = db.scalar(
            select(PgUser)
            .options(
                selectinload(PgUser.member_profiles),
                selectinload(PgUser.trainer_record),
            )
            .where(func.lower(PgUser.username) == identifier.casefold())
        )
    if user is None:
        # Trainers have an explicit users.trainer_id link, not a members row.
        # Accept the trainer email shown by the UI while keeping username login
        # available and avoiding any automatic email-based account matching.
        user = db.scalar(
            select(PgUser)
            .join(PgTrainer, PgUser.trainer_id == PgTrainer.id)
            .options(
                selectinload(PgUser.member_profiles),
                selectinload(PgUser.trainer_record),
            )
            .where(
                func.lower(PgTrainer.email) == identifier.casefold(),
                func.lower(PgUser.role) == "trainer",
            )
            .limit(1)
        )
    security = (
        db.get(PgUserSecurity, user.id)
        if user and _table_exists(db, "user_security")
        else None
    )
    active = not security or security.deactivated_at is None
    password_matches = verify_password(
        payload.password,
        user.password_hash if user and active else DUMMY_PASSWORD_HASH,
    )
    if user is None or not active or not password_matches:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    token, _jti, _expires = create_access_token(
        user.id, {"sv": security.session_version if security else 0}
    )
    details = _member_profile_details(db, member.id) if member else None
    return TokenOut(access_token=token, user=_user_out(user, member, details))


@router.get("/api/auth/me", response_model=UserOut)
def get_me(db: DbSession, user: PgCurrentUser) -> UserOut:
    member = _member_for_user(db, user.id)
    return _user_out(user, member, _member_profile_details(db, member.id) if member else None)


@router.patch("/api/auth/me", response_model=UserOut)
def update_my_profile(payload: ProfileUpdate, db: DbSession, user: PgCurrentUser) -> UserOut:
    member = _member_required(db, user)
    changes = payload.model_dump(exclude_unset=True)
    if payload.email is not None:
        duplicate = db.scalar(
            select(PgMember.id).where(
                func.lower(PgMember.email) == payload.email,
                PgMember.id != member.id,
            )
        )
        if duplicate is not None:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        member.email = payload.email
    if payload.name is not None:
        member.full_name = payload.name
    profile_fields = {key: value for key, value in changes.items() if key in {"date_of_birth", "phone_number", "gender"}}
    details = None
    if profile_fields:
        _require_table(db, "member_profile_details")
        details = _member_profile_details(db, member.id)
        if details is None:
            details = PgMemberProfileDetails(member_id=member.id)
            db.add(details)
        for field, value in profile_fields.items():
            setattr(details, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    db.refresh(member)
    return _user_out(user, member, _member_profile_details(db, member.id))


@router.post("/api/auth/change-password", status_code=204)
def change_password(
    payload: PasswordChangeInput,
    db: DbSession,
    user: PgCurrentUser,
) -> None:
    # The per-user session version is required to revoke every active JWT.
    # Do not change the password if the additive security table is not ready.
    _require_table(db, "user_security")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    if verify_password(payload.new_password, user.password_hash):
        raise HTTPException(status_code=422, detail="Choose a password different from the current one.")
    user.password_hash = hash_password(payload.new_password)
    _bump_session_version(db, user.id)
    db.commit()


@router.put("/api/auth/security-question", status_code=204)
def update_security_question(
    payload: SecurityQuestionUpdate, db: DbSession, user: PgCurrentUser
) -> None:
    _require_table(db, "user_recovery")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = insert(PgUserRecovery.__table__).values(
        user_id=user.id,
        question_key=payload.question_key,
        answer_hash=hash_password(payload.answer),
        failed_attempts=0,
        locked_until=None,
        updated_at=datetime.now(timezone.utc),
    ).on_conflict_do_update(
        index_elements=[PgUserRecovery.user_id],
        set_={
            "question_key": payload.question_key,
            "answer_hash": hash_password(payload.answer),
            "failed_attempts": 0,
            "locked_until": None,
            "updated_at": datetime.now(timezone.utc),
        },
    )
    db.execute(statement)
    db.commit()


@router.post("/api/auth/password-recovery/email")
def request_email_password_reset(
    payload: PasswordRecoveryRequest, request: Request, db: DbSession
) -> dict[str, str]:
    _require_table(db, "password_reset_tokens")
    generic = {"message": "If the account can receive recovery email, instructions will be sent shortly."}
    remote_host = request.client.host if request.client else "unknown"
    if not _allow_recovery_request(db, remote_host):
        return generic
    member = db.scalar(
        select(PgMember)
        .options(joinedload(PgMember.user))
        .where(func.lower(PgMember.email) == payload.email)
        .limit(1)
    )
    if member is None:
        # Keep the public response identical for unknown emails.
        verify_password("recovery-request-padding", DUMMY_PASSWORD_HASH)
        return generic
    if _table_exists(db, "user_security"):
        security = db.get(PgUserSecurity, member.user_id)
        if security and security.deactivated_at is not None:
            return generic
    recent_count = db.scalar(
        select(func.count(PgPasswordResetToken.token_hash)).where(
            PgPasswordResetToken.user_id == member.user_id,
            PgPasswordResetToken.created_at >= datetime.now(timezone.utc) - timedelta(minutes=15),
        )
    ) or 0
    if recent_count >= 3:
        return generic
    raw_token = secrets.token_urlsafe(32)
    row = PgPasswordResetToken(
        token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        user_id=member.user_id,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=20),
    )
    db.add(row)
    try:
        _send_password_reset_email(member.email, raw_token)
        db.commit()
    except Exception:
        db.rollback()
        # Do not log the token or disclose provider/account state in the response.
    return generic


@router.post("/api/auth/password-recovery/security/verify")
def verify_security_recovery(
    payload: SecurityRecoveryVerify, request: Request, db: DbSession
) -> dict[str, str]:
    _require_tables(db, "user_recovery", "password_reset_tokens")
    remote_host = request.client.host if request.client else "unknown"
    if not _allow_recovery_request(db, remote_host):
        raise HTTPException(status_code=400, detail="Recovery details could not be verified.")
    member = db.scalar(
        select(PgMember)
        .where(func.lower(PgMember.email) == payload.email)
        .limit(1)
    )
    recovery = db.get(PgUserRecovery, member.user_id, with_for_update=True) if member else None
    now = datetime.now(timezone.utc)
    locked_until = _utc(recovery.locked_until) if recovery else None
    if recovery is None or (locked_until and locked_until > now):
        raise HTTPException(status_code=400, detail="Recovery details could not be verified.")
    if locked_until is not None:
        recovery.locked_until = None
        recovery.failed_attempts = 0
    correct = recovery.question_key == payload.question_key and verify_password(payload.answer, recovery.answer_hash)
    if not correct:
        recovery.failed_attempts += 1
        if recovery.failed_attempts >= 5:
            recovery.locked_until = now + timedelta(minutes=15)
            recovery.failed_attempts = 0
        recovery.updated_at = now
        db.commit()
        raise HTTPException(status_code=400, detail="Recovery details could not be verified.")
    recovery.failed_attempts = 0
    recovery.locked_until = None
    recovery.updated_at = now
    raw_token = secrets.token_urlsafe(32)
    db.add(PgPasswordResetToken(
        token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        user_id=member.user_id,
        expires_at=now + timedelta(minutes=10),
    ))
    db.commit()
    return {"reset_token": raw_token}


@router.post("/api/auth/password-recovery/reset", status_code=204)
def reset_password(payload: PasswordRecoveryReset, db: DbSession) -> None:
    _require_tables(db, "password_reset_tokens", "user_security")
    digest = hashlib.sha256(payload.token.encode()).hexdigest()
    reset = db.scalar(select(PgPasswordResetToken).where(PgPasswordResetToken.token_hash == digest).with_for_update())
    now = datetime.now(timezone.utc)
    if reset is None or reset.used_at is not None or (_utc(reset.expires_at) or now) <= now:
        raise HTTPException(status_code=400, detail="This recovery link is invalid or expired.")
    user = db.get(PgUser, reset.user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status_code=400, detail="This recovery link is invalid or expired.")
    security = db.get(PgUserSecurity, user.id)
    if security and security.deactivated_at is not None:
        raise HTTPException(status_code=400, detail="This recovery link is invalid or expired.")
    user.password_hash = hash_password(payload.new_password)
    reset.used_at = now
    _bump_session_version(db, user.id)
    db.commit()


@router.post("/api/auth/deactivate", status_code=204)
def deactivate_account(
    payload: AccountDeactivateInput, db: DbSession, user: PgCurrentUser
) -> None:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    _require_table(db, "user_security")
    _bump_session_version(db, user.id, deactivate=True)
    db.commit()


@router.post("/api/feedback", response_model=FeedbackOut, status_code=201)
def submit_feedback(
    payload: FeedbackCreate, db: DbSession, user: PgCurrentUser
) -> FeedbackOut:
    _member_required(db, user)
    _require_table(db, "feedback")
    item = PgFeedback(
        user_id=user.id,
        category=payload.category,
        subject=payload.subject,
        message=payload.message,
        created_at=datetime.now(timezone.utc),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return FeedbackOut(
        id=item.id,
        category=item.category,
        subject=item.subject,
        message=item.message,
        status=item.status,
        created_at=_utc(item.created_at) or datetime.now(timezone.utc),
    )


@router.get("/api/feedback/me", response_model=list[FeedbackOut])
def my_feedback(db: DbSession, user: PgCurrentUser) -> list[FeedbackOut]:
    _member_required(db, user)
    _require_table(db, "feedback")
    items = db.scalars(
        select(PgFeedback)
        .where(PgFeedback.user_id == user.id)
        .order_by(PgFeedback.created_at.desc(), PgFeedback.id.desc())
        .limit(100)
    ).all()
    return [
        FeedbackOut(
            id=item.id,
            category=item.category,
            subject=item.subject,
            message=item.message,
            status=item.status,
            created_at=_utc(item.created_at) or datetime.now(timezone.utc),
        )
        for item in items
    ]


@router.get("/api/admin/feedback", response_model=list[AdminFeedbackOut])
def admin_feedback(db: DbSession, _admin: PgAdmins) -> list[AdminFeedbackOut]:
    """Keep the private feedback inbox and member contact details Admin-only."""
    _require_table(db, "feedback")
    items = db.scalars(
        select(PgFeedback)
        .order_by(PgFeedback.created_at.desc(), PgFeedback.id.desc())
        .limit(200)
    ).all()
    results: list[AdminFeedbackOut] = []
    for item in items:
        owner = db.get(PgUser, item.user_id)
        member = _member_for_user(db, item.user_id)
        results.append(
            AdminFeedbackOut(
                id=item.id,
                user_id=item.user_id,
                user_name=member.full_name if member else (owner.username if owner else ""),
                user_email=member.email if member else "",
                category=item.category,
                subject=item.subject,
                message=item.message,
                status=item.status,
                created_at=_utc(item.created_at) or datetime.now(timezone.utc),
            )
        )
    return results


@router.patch("/api/admin/feedback/{feedback_id}", response_model=AdminFeedbackOut)
def update_feedback_status(
    feedback_id: int,
    payload: FeedbackStatusUpdate,
    db: DbSession,
    _admin: PgAdmins,
) -> AdminFeedbackOut:
    _require_table(db, "feedback")
    item = db.scalar(
        select(PgFeedback).where(PgFeedback.id == feedback_id).with_for_update()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="This feedback could not be found.")
    item.status = payload.status
    db.commit()
    owner = db.get(PgUser, item.user_id)
    member = _member_for_user(db, item.user_id)
    return AdminFeedbackOut(
        id=item.id,
        user_id=item.user_id,
        user_name=member.full_name if member else (owner.username if owner else ""),
        user_email=member.email if member else "",
        category=item.category,
        subject=item.subject,
        message=item.message,
        status=item.status,
        created_at=_utc(item.created_at) or datetime.now(timezone.utc),
    )


@router.post("/api/auth/logout", status_code=204)
def logout(payload: Annotated[dict, Depends(read_token)], db: DbSession) -> None:
    token_id = payload.get("jti")
    expires = payload.get("exp")
    if token_id and expires and not db.get(PgRevokedToken, token_id):
        db.add(PgRevokedToken(jti=token_id, expires_at=datetime.fromtimestamp(expires, tz=timezone.utc)))
        db.commit()


def _class_schedule_statement(db: Session):
    """Build one class projection with batched capacity, details and rating data."""
    tables = _tables_exist(
        db, "class_details", "branches", "class_booking_holds", "class_reviews"
    )
    active_counts = (
        select(
            PgBooking.gym_class_id.label("class_id"),
            func.count(PgBooking.id).label("active_count"),
        )
        .where(_active_expression())
        .group_by(PgBooking.gym_class_id)
        .subquery()
    )

    columns: list[Any] = [
        PgClass,
        func.coalesce(active_counts.c.active_count, 0).label("active_booking_count"),
    ]
    statement = (
        select(*columns)
        .select_from(PgClass)
        .options(joinedload(PgClass.trainer_record))
        .outerjoin(active_counts, active_counts.c.class_id == PgClass.id)
    )

    if tables["class_booking_holds"]:
        now = datetime.now(timezone.utc)
        pending_counts = (
            select(
                PgClassBookingHold.class_id.label("class_id"),
                func.count(PgClassBookingHold.id).label("pending_count"),
            )
            .where(
                PgClassBookingHold.status == "pending",
                PgClassBookingHold.expires_at > now,
            )
            .group_by(PgClassBookingHold.class_id)
            .subquery()
        )
        pending_count_column = func.coalesce(pending_counts.c.pending_count, 0).label("pending_hold_count")
        statement = statement.add_columns(pending_count_column).outerjoin(
            pending_counts, pending_counts.c.class_id == PgClass.id
        )
    else:
        statement = statement.add_columns(literal(0).label("pending_hold_count"))

    details_available = tables["class_details"]
    branches_available = details_available and tables["branches"]
    if details_available:
        statement = statement.outerjoin(PgClassDetails, PgClassDetails.class_id == PgClass.id)
        statement = statement.add_columns(PgClassDetails)
    else:
        statement = statement.add_columns(literal(None).label("class_details"))

    if branches_available:
        statement = statement.outerjoin(PgBranch, PgBranch.id == PgClassDetails.branch_id)
        statement = statement.add_columns(PgBranch)
    else:
        statement = statement.add_columns(literal(None).label("branch"))

    if tables["class_reviews"]:
        review_summaries = (
            select(
                PgClassReview.class_id.label("class_id"),
                func.avg(PgClassReview.rating).label("average_rating"),
                func.count(PgClassReview.id).label("review_count"),
            )
            .group_by(PgClassReview.class_id)
            .subquery()
        )
        statement = statement.outerjoin(
            review_summaries, review_summaries.c.class_id == PgClass.id
        ).add_columns(
            review_summaries.c.average_rating,
            func.coalesce(review_summaries.c.review_count, 0).label("review_count"),
        )
    else:
        statement = statement.add_columns(
            literal(None).label("average_rating"),
            literal(0).label("review_count"),
        )

    return statement, tables


def _class_from_schedule_row(row) -> PgClass:
    item, active_count, pending_count, details, branch, average, review_count = row
    setattr(item, "_active_booking_count", int(active_count or 0))
    setattr(item, "pending_hold_count", int(pending_count or 0))
    setattr(item, "_expansion_details", details)
    setattr(item, "_expansion_branch", branch)
    setattr(item, "_average_rating", float(average) if average is not None else None)
    setattr(item, "_review_count", int(review_count or 0))
    return item


@router.get("/api/classes", response_model=list[GymClassOut])
def list_classes(
    db: DbSession,
    search: str = Query(default="", max_length=100),
    starts_on: date | None = None,
    trainer_id: int | None = Query(default=None, ge=1),
    branch_id: int | None = Query(default=None, ge=1),
    class_type: str | None = Query(default=None, max_length=100),
    sort: Literal["asc", "desc"] = "asc",
) -> list[GymClassOut]:
    statement, tables = _class_schedule_statement(db)
    cleaned = search.strip()
    if cleaned:
        pattern = f"%{cleaned}%"
        statement = statement.where(
            or_(PgClass.title.ilike(pattern), PgClass.trainer_record.has(PgTrainer.full_name.ilike(pattern)))
        )
    if starts_on is not None:
        starts_at_utc, next_day_utc = application_day_utc_bounds(starts_on)
        statement = statement.where(
            PgClass.starts_at >= starts_at_utc,
            PgClass.starts_at < next_day_utc,
        )
    if trainer_id is not None:
        statement = statement.where(PgClass.trainer_id == trainer_id)
    if branch_id is not None or (class_type and class_type.strip()):
        if not tables["class_details"]:
            _require_table(db, "class_details")
        if branch_id is not None:
            statement = statement.where(PgClassDetails.branch_id == branch_id)
        if class_type and class_type.strip():
            statement = statement.where(func.lower(PgClassDetails.class_type) == class_type.strip().casefold())
    start_order = PgClass.starts_at.desc() if sort == "desc" else PgClass.starts_at.asc()
    rows = db.execute(statement.order_by(start_order, PgClass.id)).unique().all()
    return [_class_out(_class_from_schedule_row(row)) for row in rows]


@router.get("/api/search")
def search_all(
    db: DbSession,
    q: str = Query(default="", max_length=100),
) -> dict[str, list[dict[str, Any]]]:
    """Search public catalog data for guests and signed-in users.

    Results deliberately contain only classes, trainers, and active branches.
    In particular, this public endpoint never returns member records or
    trainer contact details. Empty/whitespace queries are a successful empty
    result and do not issue catalog queries.
    """
    cleaned = q.strip()
    empty = {"classes": [], "trainers": [], "branches": []}
    if not cleaned:
        return empty

    # Treat SQL wildcard characters as literal search text. ILIKE provides
    # case-insensitive partial matching in PostgreSQL.
    escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    escape = "\\"

    statement, tables = _class_schedule_statement(db)
    class_conditions = [
        PgClass.title.ilike(pattern, escape=escape),
        PgClass.trainer_record.has(PgTrainer.full_name.ilike(pattern, escape=escape)),
    ]
    if tables["class_details"]:
        class_conditions.append(PgClassDetails.class_type.ilike(pattern, escape=escape))
    class_branch_data_available = tables["class_details"] and tables["branches"]
    if class_branch_data_available:
        class_conditions.extend((
            PgBranch.name.ilike(pattern, escape=escape),
            PgBranch.address.ilike(pattern, escape=escape),
            PgBranch.city.ilike(pattern, escape=escape),
        ))
    now = _naive_utc(datetime.now(timezone.utc))
    class_rows = db.execute(
        statement.where(
            PgClass.starts_at >= now,
            or_(*class_conditions),
            *([PgBranch.is_active.is_(True)] if class_branch_data_available else []),
        )
        .order_by(PgClass.starts_at, PgClass.id)
        .limit(8)
    ).unique().all()
    classes = [
        _class_out(_class_from_schedule_row(row)).model_dump(mode="json")
        for row in class_rows
    ]

    trainer_results = (
        select(
            literal("trainer").label("category"),
            PgTrainer.id.label("id"),
            PgTrainer.full_name.label("name"),
            PgTrainer.specialization.label("detail"),
            literal(None, type_=PgBranch.address.type).label("address"),
            literal(None, type_=PgBranch.city.type).label("city"),
        )
        .where(or_(
            PgTrainer.full_name.ilike(pattern, escape=escape),
            PgTrainer.specialization.ilike(pattern, escape=escape),
        ))
        .order_by(PgTrainer.full_name, PgTrainer.id)
        .limit(8)
        .cte("trainer_search_results")
    )

    branches: list[dict[str, Any]] = []
    trainers: list[dict[str, Any]] = []
    if _table_exists(db, "branches"):
        branch_results = (
            select(PgBranch)
            .with_only_columns(
                literal("branch").label("category"),
                PgBranch.id.label("id"),
                PgBranch.name.label("name"),
                literal(None, type_=PgTrainer.specialization.type).label("detail"),
                PgBranch.address.label("address"),
                PgBranch.city.label("city"),
            )
            .where(
                PgBranch.is_active.is_(True),
                or_(PgBranch.name.ilike(pattern, escape=escape), PgBranch.address.ilike(pattern, escape=escape), PgBranch.city.ilike(pattern, escape=escape)),
            )
            .order_by(PgBranch.name, PgBranch.id)
            .limit(8)
            .cte("branch_search_results")
        )
        search_results = union_all(
            select(trainer_results),
            select(branch_results),
        ).subquery("catalog_search_results")
        catalog_rows = db.execute(
            select(search_results).order_by(
                search_results.c.category, search_results.c.name, search_results.c.id
            )
        ).all()
        for category, item_id, name, detail, address, city in catalog_rows:
            if category == "trainer":
                trainers.append({"id": item_id, "full_name": name, "specialization": detail})
            else:
                branches.append({"id": item_id, "branch_name": name, "address": address, "city": city})
    else:
        trainer_rows = db.execute(
            select(trainer_results).order_by(trainer_results.c.name, trainer_results.c.id)
        ).all()
        trainers = [
            {"id": item_id, "full_name": name, "specialization": detail}
            for _category, item_id, name, detail, _address, _city in trainer_rows
        ]

    return {"classes": classes, "trainers": trainers, "branches": branches}


def _load_class(db: Session, class_id: int, *, lock: bool = False) -> PgClass | None:
    statement = select(PgClass).options(joinedload(PgClass.trainer_record)).where(PgClass.id == class_id)
    if lock:
        # The trainer is loaded with an outer join. Restricting the lock to
        # the class row avoids PostgreSQL's FOR UPDATE/nullable-side error.
        statement = statement.with_for_update(of=PgClass)
    item = db.scalar(statement)
    if item is not None:
        _attach_class_details(db, [item])
    return item


@router.get("/api/classes/{class_id}", response_model=GymClassOut)
def get_class_details(class_id: int, db: DbSession) -> GymClassOut:
    statement, _tables = _class_schedule_statement(db)
    row = db.execute(statement.where(PgClass.id == class_id)).unique().first()
    if row is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    return _class_out(_class_from_schedule_row(row))


def _pending_hold_count(db: Session, class_id: int) -> int:
    if not _table_exists(db, "class_booking_holds"):
        return 0
    return int(db.scalar(
        select(func.count(PgClassBookingHold.id)).where(
            PgClassBookingHold.class_id == class_id,
            PgClassBookingHold.status == "pending",
            PgClassBookingHold.expires_at > datetime.now(timezone.utc),
        )
    ) or 0)


def _active_booking_count(db: Session, class_id: int) -> int:
    confirmed = int(
        db.scalar(
            select(func.count(PgBooking.id)).where(
                PgBooking.gym_class_id == class_id, _active_expression()
            )
        )
        or 0
    )
    return confirmed + _pending_hold_count(db, class_id)


def _expire_stale_member_holds(db: Session, member_id: int, class_id: int) -> None:
    if not _table_exists(db, "class_booking_holds"):
        return
    now = datetime.now(timezone.utc)
    payment_ids = list(db.scalars(
        select(PgClassBookingHold.payment_id).where(
            PgClassBookingHold.member_id == member_id,
            PgClassBookingHold.class_id == class_id,
            PgClassBookingHold.status == "pending",
            PgClassBookingHold.expires_at <= now,
        ).order_by(PgClassBookingHold.payment_id)
    ))
    if not payment_ids:
        return
    # Capacity-changing paths use class -> payment -> hold lock order. Keep it
    # consistent with webhook/cancel handlers to avoid PostgreSQL deadlocks.
    locked_payments = {
        payment.id: payment
        for payment in db.scalars(
            select(PgPayment)
            .where(PgPayment.id.in_(payment_ids))
            .order_by(PgPayment.id)
            .with_for_update()
        ).all()
    }
    stale = db.scalars(
        select(PgClassBookingHold).where(
            PgClassBookingHold.member_id == member_id,
            PgClassBookingHold.class_id == class_id,
            PgClassBookingHold.status == "pending",
            PgClassBookingHold.expires_at <= now,
        ).order_by(PgClassBookingHold.id).with_for_update()
    ).all()
    for hold in stale:
        hold.status = "expired"
        payment = locked_payments.get(hold.payment_id)
        if payment and _payment_status(payment.status) == "pending":
            payment.status = "failed"


def _release_member_holds(db: Session, member_id: int, class_id: int) -> None:
    if not _table_exists(db, "class_booking_holds"):
        return
    payment_ids = list(db.scalars(
        select(PgClassBookingHold.payment_id).where(
            PgClassBookingHold.member_id == member_id,
            PgClassBookingHold.class_id == class_id,
            PgClassBookingHold.status == "pending",
        ).order_by(PgClassBookingHold.payment_id)
    ))
    if not payment_ids:
        return
    locked_payments = {
        payment.id: payment
        for payment in db.scalars(
            select(PgPayment)
            .where(PgPayment.id.in_(payment_ids))
            .order_by(PgPayment.id)
            .with_for_update()
        ).all()
    }
    holds = db.scalars(
        select(PgClassBookingHold).where(
            PgClassBookingHold.member_id == member_id,
            PgClassBookingHold.class_id == class_id,
            PgClassBookingHold.status == "pending",
        ).order_by(PgClassBookingHold.id).with_for_update()
    ).all()
    for hold in holds:
        hold.status = "cancelled"
        payment = locked_payments.get(hold.payment_id)
        if payment and _payment_status(payment.status) == "pending":
            payment.status = "failed"


DEMO_PAYMENT_BRANDS = {"Visa", "Visa (Demo)"}


def _owned_demo_method(db: Session, member_id: int, method_id: int) -> PgPaymentMethod:
    _require_table(db, "payment_methods")
    item = db.scalar(select(PgPaymentMethod).where(
        PgPaymentMethod.id == method_id,
        PgPaymentMethod.member_id == member_id,
        PgPaymentMethod.provider == "demo",
        PgPaymentMethod.is_active.is_(True),
    ).with_for_update())
    if item is None:
        # Do not reveal whether another member owns this method ID.
        raise HTTPException(status_code=404, detail="This saved demo payment method could not be found.")
    if item.brand not in DEMO_PAYMENT_BRANDS:
        raise HTTPException(status_code=409, detail="This saved payment method is not supported for new payments.")
    return item


def _selected_payment_label(
    db: Session,
    member_id: int,
    selection: DemoPaymentSelection,
) -> str:
    if selection.payment_method == "apple_pay":
        return "Apple Pay"
    if selection.payment_method_id is not None:
        _owned_demo_method(db, member_id, selection.payment_method_id)
        return "Visa"
    raise HTTPException(status_code=422, detail="Choose a payment method.")


def _new_demo_payment(member_id: int, amount: Decimal, method: str, booking_id: int | None = None) -> PgPayment:
    now = datetime.now(timezone.utc)
    return PgPayment(
        member_id=member_id,
        booking_id=booking_id,
        amount=amount,
        currency="KZT",
        method=method,
        status="paid",
        transaction_reference=f"demo-payment-{uuid4().hex}",
        paid_at=_naive_utc(now),
        created_at=_naive_utc(now),
    )


@router.post("/api/classes/{class_id}/promo-quote")
def class_promo_quote(class_id: int, payload: PromoQuoteInput, db: DbSession, user: PgCurrentUser) -> dict:
    _member_required(db, user)
    gym_class = _load_class(db, class_id)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    return promo_quote(gym_class.price or Decimal("0"), payload.code)


@router.post("/api/classes/{class_id}/checkout", response_model=PaymentOutCompat, status_code=201)
def start_class_booking_checkout(
    class_id: int, payload: PromoClassCheckoutInput, db: DbSession, user: PgCurrentUser
) -> PaymentOutCompat:
    """Simulate a class payment and confirm its booking in one transaction."""
    _require_tables(db, "payments", "payment_methods")
    member = _member_required(db, user)
    _refresh_membership_lifecycle(db, member.id)
    gym_class = _load_class(db, class_id, lock=True)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    if _utc(gym_class.starts_at) is None or _utc(gym_class.starts_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="This class has already started or has no valid start time.")
    if gym_class.price is None or gym_class.price <= 0:
        raise HTTPException(status_code=409, detail="This class does not require individual payment.")
    details = _class_metadata(db, class_id)
    class_day = application_date(_utc(gym_class.starts_at))
    if details is not None and _eligible_member_membership(db, member.id, class_day, details.branch_id):
        raise HTTPException(status_code=409, detail="This class is included in your membership. Book it without payment.")
    discounted_amount = checkout_amount(gym_class.price, payload.promo_code, payload.promo_expected_total)
    method = _selected_payment_label(db, member.id, payload)
    _expire_stale_member_holds(db, member.id, class_id)
    # Any older provider checkout for this same member is no longer usable in
    # the demo system. Fail its pending payment and release only that member's
    # temporary hold before calculating capacity for the new atomic payment.
    _release_member_holds(db, member.id, class_id)

    booking = db.scalar(select(PgBooking).where(
        PgBooking.member_id == member.id,
        PgBooking.gym_class_id == class_id,
    ).with_for_update())
    if booking is not None and booking.is_active:
        raise HTTPException(status_code=409, detail="You already booked this class.")
    if _active_booking_count(db, class_id) >= gym_class.capacity:
        raise HTTPException(status_code=409, detail="This class is full.")

    now = datetime.now(timezone.utc)
    if booking is None:
        booking = PgBooking(member_id=member.id, gym_class_id=class_id, status="confirmed")
        db.add(booking)
        db.flush()
    else:
        if _table_exists(db, "membership_booking_usage"):
            previous_coverage = db.get(PgMembershipBookingUsage, booking.id)
            if previous_coverage is not None:
                db.delete(previous_coverage)
        booking.status = "confirmed"
    payment = _new_demo_payment(member.id, discounted_amount, method, booking.id)
    db.add(payment)
    _record_booking_event(db, booking, "confirmed")
    _write_notification(db, user.id, "booking_confirmed", gym_class)
    _write_notification(db, user.id, "payment_confirmed", gym_class, payment.amount)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This class is full or already booked.") from exc
    db.refresh(payment)
    return _payment_out(payment)


@router.post("/api/payments/{payment_id}/cancel", status_code=204)
def cancel_class_booking_checkout(
    payment_id: int, db: DbSession, user: PgCurrentUser
) -> None:
    _require_table(db, "class_booking_holds")
    member = _member_required(db, user)
    payment_probe = db.scalar(select(PgPayment).where(
        PgPayment.id == payment_id,
        PgPayment.member_id == member.id,
    ))
    if payment_probe is None:
        raise HTTPException(status_code=404, detail="This checkout could not be found.")

    # Legacy Stripe-era checkouts are made unusable locally. The route never
    # contacts a provider. Lock the class first where an old capacity hold exists.
    hold_probe = db.scalar(select(PgClassBookingHold).where(
        PgClassBookingHold.payment_id == payment_probe.id,
        PgClassBookingHold.member_id == member.id,
    )) if _table_exists(db, "class_booking_holds") else None
    booking_probe = db.get(PgBooking, payment_probe.booking_id) if payment_probe.booking_id else None
    if hold_probe is not None:
        db.scalar(select(PgClass).where(PgClass.id == hold_probe.class_id).with_for_update())
    elif booking_probe is not None:
        db.scalar(select(PgClass).where(PgClass.id == booking_probe.gym_class_id).with_for_update())

    payment = db.scalar(select(PgPayment).where(
        PgPayment.id == payment_id,
        PgPayment.member_id == member.id,
    ).with_for_update())
    if payment is None:
        raise HTTPException(status_code=404, detail="This checkout could not be found.")
    if _payment_status(payment.status) in {"paid", "refunded"}:
        raise HTTPException(status_code=409, detail="This payment is already complete and cannot be cancelled as a checkout.")

    if payment.booking_id is not None:
        booking = db.get(PgBooking, payment.booking_id, with_for_update=True)
        if booking is None or booking.member_id != member.id:
            raise HTTPException(status_code=404, detail="This checkout could not be found.")
        if _payment_status(payment.status) == "pending":
            payment.status = "failed"
            db.commit()
        return

    hold = db.scalar(select(PgClassBookingHold).where(
        PgClassBookingHold.payment_id == payment.id,
        PgClassBookingHold.member_id == member.id,
    ).with_for_update()) if _table_exists(db, "class_booking_holds") else None
    if hold is not None:
        if hold.status == "pending":
            hold.status = "cancelled"
            if _payment_status(payment.status) == "pending":
                payment.status = "failed"
            db.commit()
        return

    membership = db.scalar(select(PgMembership).where(
        PgMembership.payment_id == payment.id,
        PgMembership.member_id == member.id,
    ).with_for_update()) if _table_exists(db, "memberships") else None
    if membership is not None:
        if membership.status == "pending":
            membership.status = "cancelled"
            if _payment_status(payment.status) == "pending":
                payment.status = "failed"
            db.commit()
        return
    raise HTTPException(status_code=404, detail="This checkout could not be found.")


@router.post("/api/classes/{class_id}/book", response_model=BookingOut, status_code=201)
def book_class(
    class_id: int,
    db: DbSession,
    user: PgCurrentUser,
    payload: BookingRequest = Body(default=BookingRequest()),
) -> BookingOut:
    member = _member_required(db, user)
    _refresh_membership_lifecycle(db, member.id)
    gym_class = _load_class(db, class_id, lock=True)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    class_start = _utc(gym_class.starts_at)
    if class_start is None or class_start <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="This class has already started or has no valid start time.")

    membership: PgMembership | None = None
    guest_pass: PgGuestPass | None = None
    guest_pass_now: datetime | None = None
    class_details = _class_metadata(db, class_id)
    guest_pass_code = payload.guest_pass_code.get_secret_value() if payload.guest_pass_code else None
    if guest_pass_code is not None:
        guest_pass, guest_pass_now = _load_unredeemed_guest_pass(
            db, guest_pass_code, member.id, lock=True
        )
        _release_member_holds(db, member.id, class_id)
    elif payload.membership_id is not None:
        _require_tables(db, "memberships", "membership_plans", "class_details", "membership_booking_usage")
        membership = db.scalar(
            select(PgMembership).where(
                PgMembership.id == payload.membership_id,
                PgMembership.member_id == member.id,
            ).with_for_update()
        )
        if membership is None:
            raise HTTPException(status_code=404, detail="This membership could not be found.")
        if class_details is None:
            raise HTTPException(status_code=409, detail="Class branch or membership plan information is unavailable.")
        covered, _covered_plan = _membership_covers_class_date(
            db, membership, application_date(class_start), class_details.branch_id
        )
        if not covered:
            if membership.status != "active" or membership.start_date is None or membership.end_date is None:
                raise HTTPException(status_code=409, detail="An active membership covering the class date is required.")
            if membership.access_scope == "single_branch" and membership.branch_id != class_details.branch_id:
                raise HTTPException(status_code=403, detail="This membership does not include the class branch.")
            raise HTTPException(status_code=409, detail="This membership does not cover the scheduled class date.")
        # If this member has an open individual checkout for the same class,
        # release its hold. A later successful provider event will be refunded.
        _release_member_holds(db, member.id, class_id)
    elif guest_pass is None:
        if class_details is not None and _table_exists(db, "memberships"):
            eligible = _eligible_member_membership(
                db, member.id, application_date(class_start), class_details.branch_id
            )
            if eligible is not None:
                membership = eligible[0]
                _require_table(db, "membership_booking_usage")
                _release_member_holds(db, member.id, class_id)
        if membership is None and gym_class.price is not None and gym_class.price > 0:
            raise HTTPException(status_code=409, detail="Use secure checkout before booking this paid class.")

    if guest_pass is None:
        _expire_stale_member_holds(db, member.id, class_id)

    active = db.scalar(
        select(PgBooking)
        .where(
            PgBooking.member_id == member.id,
            PgBooking.gym_class_id == class_id,
            _active_expression(),
        )
        .order_by(PgBooking.id.desc())
        .limit(1)
    )
    if active is not None:
        raise HTTPException(status_code=409, detail="You already booked this class.")

    if _active_booking_count(db, class_id) >= gym_class.capacity:
        db.rollback()
        raise HTTPException(status_code=409, detail="This class is full.")

    prior = db.scalar(
        select(PgBooking)
        .where(
            PgBooking.member_id == member.id,
            PgBooking.gym_class_id == class_id,
            func.lower(func.trim(PgBooking.status)).in_(CANCELLED_BOOKING_VALUES),
        )
        .order_by(PgBooking.id.desc())
        .limit(1)
        .with_for_update()
    )
    if prior is not None and guest_pass is not None:
        prior_guest_pass = db.scalar(
            select(PgGuestPass.id).where(PgGuestPass.booking_id == prior.id).limit(1)
        )
        if prior_guest_pass is not None:
            raise HTTPException(
                status_code=409,
                detail="A cancelled guest-pass booking cannot be reused for another free booking.",
            )
    if prior is None:
        booking = PgBooking(member_id=member.id, gym_class_id=class_id, status="confirmed")
        db.add(booking)
    else:
        if membership is None and _table_exists(db, "membership_booking_usage"):
            previous_coverage = db.get(PgMembershipBookingUsage, prior.id)
            if previous_coverage is not None:
                db.delete(previous_coverage)
        prior.status = "confirmed"
        booking = prior
    if membership is not None:
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="You already booked this class.") from exc
        usage = db.get(PgMembershipBookingUsage, booking.id)
        if usage is None:
            db.add(PgMembershipBookingUsage(booking_id=booking.id, membership_id=membership.id))
        else:
            usage.membership_id = membership.id
    if guest_pass is not None:
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="You already booked this class.") from exc
        guest_pass.redeemed_at = guest_pass_now or datetime.now(timezone.utc)
        guest_pass.redeemed_by_user_id = user.id
        guest_pass.redeemed_by_member_id = member.id
        guest_pass.booking_id = booking.id
        issuer_user_id = db.scalar(
            select(PgMember.user_id).where(PgMember.id == guest_pass.member_id)
        )
        if issuer_user_id is not None:
            _write_notification(db, issuer_user_id, "guest_pass_redeemed", gym_class)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already booked this class.") from exc
    _record_booking_event(db, booking, "confirmed")
    _write_notification(db, user.id, "booking_confirmed", gym_class)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already booked this class.") from exc
    db.refresh(booking)
    booking.gym_class = _load_class(db, class_id)
    _attach_booking_payment_context(db, [booking])
    return _booking_out(booking)


def _refund_booking_payments(db: Session, booking_id: int) -> None:
    rows = db.scalars(
        select(PgPayment).where(PgPayment.booking_id == booking_id).with_for_update()
    ).all()
    paid_rows = [payment for payment in rows if payment.status.strip().casefold() in PAID_VALUES]
    if len(paid_rows) > 1:
        raise HTTPException(status_code=409, detail="This booking has multiple successful payments and needs support review before cancellation.")
    for payment in paid_rows:
        # This is a classroom demo ledger only. No external processor is called
        # and no money moves; keep the local payment and booking state aligned.
        payment.status = "refunded"
        _write_notification(
            db,
            payment.member.user_id,
            "payment_refunded",
            payment.booking.gym_class if payment.booking else None,
            payment.amount,
        )


def _member_cancellation_is_open(class_start: datetime | None, now: datetime) -> bool:
    """Members may cancel only strictly before the scheduled class start."""
    start = _utc(class_start)
    current = _utc(now)
    return start is not None and current is not None and start > current


@router.delete("/api/classes/{class_id}/booking", status_code=204)
def cancel_booking(class_id: int, db: DbSession, user: PgCurrentUser) -> None:
    member = _member_required(db, user)
    gym_class = _load_class(db, class_id, lock=True)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    if not _member_cancellation_is_open(gym_class.starts_at, datetime.now(timezone.utc)):
        raise HTTPException(status_code=409, detail="Bookings can only be cancelled before the class starts.")
    booking = db.scalar(
        select(PgBooking)
        .where(
            PgBooking.member_id == member.id,
            PgBooking.gym_class_id == class_id,
            _active_expression(),
        )
        .order_by(PgBooking.id.desc())
        .limit(1)
        .with_for_update()
    )
    if booking is None:
        raise HTTPException(status_code=404, detail="There is no active booking to cancel.")
    booking.status = "cancelled"
    membership_covered = _table_exists(db, "membership_booking_usage") and db.get(PgMembershipBookingUsage, booking.id) is not None
    if not membership_covered:
        _refund_booking_payments(db, booking.id)
    _record_booking_event(db, booking, "cancelled")
    _write_notification(db, user.id, "booking_cancelled", gym_class)
    db.commit()


@router.get("/api/me/bookings", response_model=list[BookingOut])
def my_bookings(db: DbSession, user: PgCurrentUser) -> list[BookingOut]:
    member = _member_required(db, user)
    rows = db.scalars(
        select(PgBooking)
        .options(
            joinedload(PgBooking.gym_class).joinedload(PgClass.trainer_record),
        )
        .where(PgBooking.member_id == member.id, _active_expression())
        .order_by(PgBooking.id.desc())
    ).unique().all()
    classes_by_id = {item.gym_class.id: item.gym_class for item in rows}
    if classes_by_id:
        schedule_statement, _tables = _class_schedule_statement(db)
        schedule_rows = db.execute(
            schedule_statement.where(PgClass.id.in_(classes_by_id))
        ).unique().all()
        for schedule_row in schedule_rows:
            _class_from_schedule_row(schedule_row)
    _attach_booking_payment_context(db, rows)
    return [_booking_out(item) for item in rows]


def _checkin_window(gym_class: PgClass, now: datetime) -> tuple[datetime, datetime, bool]:
    starts_at = _utc(gym_class.starts_at)
    if starts_at is None:
        raise HTTPException(status_code=409, detail="This class has no valid start time.")
    opens_at = starts_at - timedelta(minutes=15)
    expires_at = starts_at + timedelta(minutes=15)
    return starts_at, expires_at, opens_at <= now <= expires_at


def _trainer_owned_class(db: Session, class_id: int, user: PgUser, *, lock: bool = False) -> PgClass:
    role = _normal_role(user.role)
    if role not in {"trainer", "admin"}:
        raise HTTPException(status_code=403, detail="Your account cannot manage class attendance.")
    if role == "trainer" and user.trainer_id is None:
        raise HTTPException(status_code=403, detail="This Trainer account is not linked to a trainer record.")
    statement = select(PgClass).where(PgClass.id == class_id)
    if role == "trainer":
        statement = statement.where(PgClass.trainer_id == user.trainer_id)
    if lock:
        statement = statement.with_for_update()
    item = db.scalar(statement)
    if item is None:
        # Do not disclose a class assigned to a different trainer.
        raise HTTPException(status_code=404, detail="This class could not be found.")
    return item


def _attendance_state(attendance: PgClassAttendance | None, gym_class: PgClass, now: datetime) -> str:
    if attendance is not None and attendance.status == "attended":
        return "attended"
    ends_at = _utc(gym_class.ends_at)
    if ends_at is not None and ends_at <= now:
        return "no_show"
    return "not_checked_in"


@router.get("/api/trainer/dashboard", response_model=TrainerDashboardOut)
def trainer_dashboard(
    db: DbSession,
    user: Annotated[PgUser, Depends(require_pg_roles("trainer", "staff", "admin"))],
) -> TrainerDashboardOut:
    _require_tables(db, "class_checkin_codes", "class_attendance", "class_details", "branches")
    now = datetime.now(timezone.utc)
    statement = select(PgClass)
    if _normal_role(user.role) == "trainer":
        if user.trainer_id is None:
            raise HTTPException(status_code=403, detail="This Trainer account is not linked to a trainer record.")
        statement = statement.where(PgClass.trainer_id == user.trainer_id)
    classes = db.scalars(statement.order_by(PgClass.starts_at.asc(), PgClass.id.asc())).unique().all()
    _attach_class_details(db, classes)
    class_ids = [gym_class.id for gym_class in classes]
    active_bookings = db.scalars(
        select(PgBooking)
        .options(joinedload(PgBooking.member))
        .where(PgBooking.gym_class_id.in_(class_ids), _active_expression())
        .order_by(PgBooking.gym_class_id.asc(), PgBooking.id.asc())
    ).unique().all() if class_ids else []
    bookings_by_class: dict[int, list[PgBooking]] = {}
    booking_ids: list[int] = []
    for booking in active_bookings:
        bookings_by_class.setdefault(booking.gym_class_id, []).append(booking)
        booking_ids.append(booking.id)
    attendance_by_booking = {
        item.booking_id: item
        for item in db.scalars(
            select(PgClassAttendance)
            .options(_attendance_load_options())
            .where(PgClassAttendance.booking_id.in_(booking_ids))
        ).all()
    } if booking_ids else {}
    upcoming: list[TrainerClassSessionOut] = []
    past: list[TrainerClassSessionOut] = []
    role = _normal_role(user.role)
    for gym_class in classes:
        start_at = _utc(gym_class.starts_at)
        if start_at is None:
            continue
        bookings = bookings_by_class.get(gym_class.id, [])
        participant_rows = [
            AttendanceParticipantOut(
                booking_id=booking.id,
                member_name=booking.member.full_name,
                status=_attendance_state(attendance_by_booking.get(booking.id), gym_class, now),
                checked_in_at=_utc(attendance_by_booking[booking.id].checked_in_at)
                if booking.id in attendance_by_booking else None,
            )
            for booking in bookings
        ]
        _, _, in_window = _checkin_window(gym_class, now)
        details = getattr(gym_class, "_expansion_details", None)
        branch = getattr(gym_class, "_expansion_branch", None)
        booked_count = len(bookings)
        capacity_in_use = int(getattr(gym_class, "_active_booking_count", booked_count)) + int(
            getattr(gym_class, "pending_hold_count", 0)
        )
        session = TrainerClassSessionOut(
            class_id=gym_class.id,
            class_name=gym_class.title,
            starts_at=start_at,
            ends_at=_utc(gym_class.ends_at),
            branch_id=details.branch_id if details else None,
            branch_name=branch.name if branch else None,
            capacity=gym_class.capacity,
            booked_count=booked_count,
            available_seats=max(0, gym_class.capacity - capacity_in_use),
            attended_count=sum(row.status == "attended" for row in participant_rows),
            can_view_check_in_code=in_window and role == "trainer",
            can_mark_attendance=(
                now >= start_at - timedelta(minutes=15)
                and role == "admin"
            ),
            participants=participant_rows,
        )
        (upcoming if start_at >= now else past).append(session)
    past.sort(key=lambda row: row.starts_at, reverse=True)
    return TrainerDashboardOut(upcoming_classes=upcoming, past_classes=past)


@router.post("/api/trainer/classes/{class_id}/check-in-code", response_model=TrainerCheckInCodeOut)
def trainer_checkin_code(
    class_id: int,
    db: DbSession,
    user: Annotated[PgUser, Depends(require_pg_roles("trainer"))],
) -> TrainerCheckInCodeOut:
    _require_tables(db, "class_checkin_codes")
    gym_class = _trainer_owned_class(db, class_id, user, lock=True)
    now = datetime.now(timezone.utc)
    starts_at, expires_at, in_window = _checkin_window(gym_class, now)
    if not in_window:
        raise HTTPException(status_code=409, detail="The check-in code is available from 15 minutes before until 15 minutes after class start.")
    # Serialize code selection across classes, then avoid a six-digit collision
    # with every other code whose class is in its active check-in window.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": 0x475950415353})
    active_codes = set(db.scalars(
        select(PgClassCheckinCode.code)
        .join(PgClass, PgClass.id == PgClassCheckinCode.class_id)
        .where(
            PgClass.id != class_id,
            PgClass.starts_at >= _naive_utc(now - timedelta(minutes=15)),
            PgClass.starts_at <= _naive_utc(now + timedelta(minutes=15)),
        )
    ).all())
    code_row = db.get(PgClassCheckinCode, class_id, with_for_update=True)
    if code_row is None or code_row.code in active_codes:
        candidate = None
        for _attempt in range(100):
            candidate = f"{secrets.randbelow(1_000_000):06d}"
            if candidate not in active_codes:
                break
        else:
            db.rollback()
            raise HTTPException(status_code=503, detail="A unique check-in code could not be generated. Try again.")
        if code_row is None:
            code_row = PgClassCheckinCode(
                class_id=class_id,
                code=candidate,
                generated_by_user_id=user.id,
                generated_at=now,
            )
            db.add(code_row)
        else:
            code_row.code = candidate
            code_row.generated_by_user_id = user.id
            code_row.generated_at = now
        db.commit()
        db.refresh(code_row)
    return TrainerCheckInCodeOut(
        class_id=class_id,
        code=code_row.code,
        starts_at=starts_at,
        expires_at=expires_at,
    )


@router.put(
    "/api/trainer/classes/{class_id}/attendance/{booking_id}",
    response_model=AttendanceParticipantOut,
)
def mark_attendance(
    class_id: int,
    booking_id: int,
    payload: AttendanceMarkInput,
    db: DbSession,
    user: Annotated[PgUser, Depends(require_pg_roles("admin"))],
) -> AttendanceParticipantOut:
    """Let an Admin correct one participant's attendance in exceptional cases."""
    _require_tables(db, "class_attendance")
    # Same lock order as member check-in (booking, then class) to avoid deadlocks.
    booking = db.scalar(select(PgBooking).where(PgBooking.id == booking_id).with_for_update())
    gym_class = _trainer_owned_class(db, class_id, user, lock=True)
    if booking is None or booking.gym_class_id != gym_class.id:
        raise HTTPException(status_code=404, detail="This confirmed class booking could not be found.")
    if not booking.is_active:
        raise HTTPException(status_code=409, detail="Only a confirmed booking can be checked in.")
    now = datetime.now(timezone.utc)
    starts_at, _, in_window = _checkin_window(gym_class, now)
    if now < starts_at - timedelta(minutes=15):
        raise HTTPException(status_code=409, detail="Attendance can be marked from 15 minutes before class start.")
    attendance = db.get(
        PgClassAttendance,
        booking.id,
        with_for_update=True,
        options=[_attendance_load_options()],
    )
    if attendance is None:
        attendance = _insert_class_attendance(
            db,
            booking_id=booking.id,
            status=payload.status,
            failed_attempts=0,
            locked_until=None,
            checked_in_at=now if payload.status == "attended" else None,
            updated_at=now,
            trainer_snapshot=(gym_class.trainer_id if payload.status == "attended" and in_window else None),
        )
    elif (
        payload.status == "attended"
        and in_window
        and attendance.status != "attended"
    ):
        # Capture only at the transition into attendance. A legacy row that is
        # already attended but has no trainer snapshot must stay unattributed;
        # today's class assignment cannot prove who led that earlier session.
        _capture_attendance_trainer(db, booking.id, gym_class.trainer_id)
    if payload.status == "attended":
        if attendance.status != "attended":
            attendance.checked_in_at = now
        attendance.locked_until = None
    else:
        attendance.checked_in_at = None
    attendance.status = payload.status
    attendance.updated_at = now
    member_name = booking.member.full_name
    state = _attendance_state(attendance, gym_class, now)
    checked_in_at = _utc(attendance.checked_in_at)
    db.commit()
    return AttendanceParticipantOut(
        booking_id=booking_id, member_name=member_name, status=state, checked_in_at=checked_in_at
    )


@router.get("/api/me/attendance", response_model=list[MemberAttendanceOut])
def my_attendance(
    db: DbSession,
    user: Annotated[PgUser, Depends(require_pg_roles("member"))],
) -> list[MemberAttendanceOut]:
    _require_tables(db, "class_attendance", "class_details", "branches")
    member = _member_required(db, user)
    now = datetime.now(timezone.utc)
    rows = db.scalars(
        select(PgBooking)
        .join(PgClass, PgClass.id == PgBooking.gym_class_id)
        .outerjoin(PgClassAttendance, PgClassAttendance.booking_id == PgBooking.id)
        .options(joinedload(PgBooking.gym_class).joinedload(PgClass.trainer_record))
        .where(
            PgBooking.member_id == member.id,
            or_(_active_expression(), PgClassAttendance.status == "attended"),
        )
        .order_by(PgClass.starts_at.desc(), PgBooking.id.desc())
        .limit(500)
    ).unique().all()
    classes = [row.gym_class for row in rows]
    _attach_class_details(db, classes)
    output: list[MemberAttendanceOut] = []
    for booking in rows:
        gym_class = booking.gym_class
        attendance = db.get(
            PgClassAttendance,
            booking.id,
            options=[_attendance_load_options()],
        )
        starts_at = _utc(gym_class.starts_at)
        if starts_at is None:
            continue
        state = _attendance_state(attendance, gym_class, now)
        _, _, in_window = _checkin_window(gym_class, now)
        code_exists = db.get(PgClassCheckinCode, gym_class.id) is not None
        locked = bool(attendance and attendance.failed_attempts >= 5)
        details = getattr(gym_class, "_expansion_details", None)
        branch = getattr(gym_class, "_expansion_branch", None)
        output.append(MemberAttendanceOut(
            booking_id=booking.id,
            class_id=gym_class.id,
            class_name=gym_class.title,
            starts_at=starts_at,
            ends_at=_utc(gym_class.ends_at),
            branch_name=branch.name if branch else None,
            status=state,
            checked_in_at=_utc(attendance.checked_in_at) if attendance else None,
            can_check_in=(
                booking.is_active and in_window and code_exists and state == "not_checked_in" and not locked
            ),
        ))
    return output


@router.post("/api/me/bookings/{booking_id}/check-in", response_model=AttendanceCheckInOut)
def member_checkin(
    booking_id: int,
    payload: AttendanceCheckInInput,
    db: DbSession,
    user: Annotated[PgUser, Depends(require_pg_roles("member"))],
) -> AttendanceCheckInOut:
    _require_tables(db, "class_checkin_codes", "class_attendance")
    member = _member_required(db, user)
    booking = db.scalar(
        select(PgBooking)
        .where(PgBooking.id == booking_id, PgBooking.member_id == member.id)
        .with_for_update()
    )
    if booking is None:
        raise HTTPException(status_code=404, detail="This confirmed class booking could not be found.")
    if not booking.is_active:
        raise HTTPException(status_code=409, detail="Only a confirmed booking can be checked in.")
    gym_class = db.scalar(select(PgClass).where(PgClass.id == booking.gym_class_id).with_for_update())
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    now = datetime.now(timezone.utc)
    starts_at, expires_at, in_window = _checkin_window(gym_class, now)
    if not in_window:
        raise HTTPException(status_code=409, detail="Check-in is available from 15 minutes before until 15 minutes after class start.")
    code_row = db.get(PgClassCheckinCode, gym_class.id, with_for_update=True)
    if code_row is None:
        raise HTTPException(status_code=409, detail="The Trainer has not made the check-in code available yet.")
    attendance = db.get(
        PgClassAttendance,
        booking.id,
        with_for_update=True,
        options=[_attendance_load_options()],
    )
    if attendance is not None and attendance.status == "attended":
        raise HTTPException(status_code=409, detail="This booking has already been checked in.")
    if attendance is not None and (
        attendance.failed_attempts >= 5 or (attendance.locked_until and attendance.locked_until >= now)
    ):
        raise HTTPException(status_code=429, detail="Too many incorrect codes. Check-in is locked for this class.")
    if not hmac.compare_digest(code_row.code, payload.code):
        if attendance is None:
            _insert_class_attendance(
                db,
                booking_id=booking.id,
                status="not_checked_in",
                failed_attempts=1,
                locked_until=None,
                checked_in_at=None,
                updated_at=now,
            )
            db.commit()
            raise HTTPException(status_code=422, detail="The check-in code is incorrect.")
        attendance.failed_attempts += 1
        if attendance.failed_attempts >= 5:
            attendance.locked_until = expires_at
        attendance.updated_at = now
        attempts_exceeded = attendance.failed_attempts >= 5
        db.commit()  # Persist failed attempts before returning the error.
        raise HTTPException(
            status_code=429 if attempts_exceeded else 422,
            detail="Too many incorrect codes. Check-in is locked for this class." if attempts_exceeded else "The check-in code is incorrect.",
        )
    if attendance is None:
        _insert_class_attendance(
            db,
            booking_id=booking.id,
            status="attended",
            failed_attempts=0,
            locked_until=None,
            checked_in_at=now,
            updated_at=now,
            trainer_snapshot=gym_class.trainer_id,
        )
    else:
        attendance.status = "attended"
        attendance.checked_in_at = now
        attendance.updated_at = now
        attendance.locked_until = None
        _capture_attendance_trainer(db, booking.id, gym_class.trainer_id)
    db.commit()
    return AttendanceCheckInOut(booking_id=booking.id, status="attended", checked_in_at=now)


@router.get("/api/me/bookings/history", response_model=list[BookingHistoryEventOut])
def my_booking_history(db: DbSession, user: PgCurrentUser) -> list[BookingHistoryEventOut]:
    """Return this member's state-change history, with a safe old-schema fallback."""
    member = _member_required(db, user)
    result: list[BookingHistoryEventOut] = []
    known_booking_ids: set[int] = set()
    events: list[PgBookingEvent] = []
    if _table_exists(db, "booking_events"):
        events = db.scalars(
            select(PgBookingEvent)
            .options(joinedload(PgBookingEvent.gym_class).joinedload(PgClass.trainer_record))
            .where(PgBookingEvent.member_id == member.id)
            .order_by(PgBookingEvent.occurred_at.desc().nullslast(), PgBookingEvent.id.desc())
            .limit(500)
        ).unique().all()
        known_booking_ids.update(event.booking_id for event in events)

    # Rows created before the additive history table migration (or on the
    # current schema without it) remain visible as a single current-state item.
    old_rows = db.scalars(
        select(PgBooking)
        .options(joinedload(PgBooking.gym_class).joinedload(PgClass.trainer_record))
        .where(PgBooking.member_id == member.id)
        .order_by(PgBooking.id.desc())
    ).unique().all()
    classes_by_id = {event.gym_class.id: event.gym_class for event in events}
    classes_by_id.update({item.gym_class.id: item.gym_class for item in old_rows})
    _attach_class_details(db, list(classes_by_id.values()))
    event_membership: dict[int, tuple[int, str | None]] = {}
    booking_membership: dict[int, tuple[int, str]] = {}
    if events and _table_exists(db, "membership_booking_event_links"):
        event_membership = {
            event_id: (membership_id, plan_name)
            for event_id, membership_id, plan_name in db.execute(
                select(
                    PgMembershipBookingEvent.event_id,
                    PgMembershipBookingEvent.membership_id,
                    PgMembershipBookingEvent.plan_name,
                ).where(PgMembershipBookingEvent.event_id.in_([item.id for item in events]))
            ).all()
        }
    all_booking_ids = {event.booking_id for event in events} | {item.id for item in old_rows}
    guest_pass_booking_ids: set[int] = set()
    if (
        all_booking_ids
        and _table_exists(db, "guest_passes")
        and _column_exists(db, "guest_passes", "booking_id")
    ):
        guest_pass_booking_ids = set(db.scalars(
            select(PgGuestPass.booking_id).where(PgGuestPass.booking_id.in_(all_booking_ids))
        ).all())
    if all_booking_ids and _table_exists(db, "membership_booking_usage"):
        booking_membership = {
            booking_id: (membership_id, plan_name)
            for booking_id, membership_id, plan_name in db.execute(
                select(PgMembershipBookingUsage.booking_id, PgMembership.id, PgMembershipPlan.name)
                .join(PgMembership, PgMembership.id == PgMembershipBookingUsage.membership_id)
                .join(PgMembershipPlan, PgMembershipPlan.id == PgMembership.plan_id)
                .where(PgMembershipBookingUsage.booking_id.in_(all_booking_ids))
            ).all()
        }
    for event in events:
        linked = event_membership.get(event.id)
        usage = booking_membership.get(event.booking_id)
        # Once a booking has an immutable link, a NULL snapshot means the
        # original plan name was not recorded. Do not substitute the member's
        # current plan name and present it as historical fact.
        membership_name = linked[1] if linked is not None else usage[1] if usage else None
        result.append(BookingHistoryEventOut(
            id=event.id,
            booking_id=event.booking_id,
            status=_booking_status(event.status),
            created_at=_utc(event.occurred_at),
            gym_class=_class_out(event.gym_class),
            booking_type="guest_pass" if event.booking_id in guest_pass_booking_ids else (
                "membership" if linked or usage else (
                "free" if event.gym_class.price is None or event.gym_class.price <= 0 else "single_session"
            )),
            membership_name=membership_name,
        ))
    for item in old_rows:
        if item.id in known_booking_ids:
            continue
        usage = booking_membership.get(item.id)
        result.append(BookingHistoryEventOut(
            id=-item.id,
            booking_id=item.id,
            status=_booking_status(item.status),
            created_at=None,
            gym_class=_class_out(item.gym_class),
            booking_type="guest_pass" if item.id in guest_pass_booking_ids else (
                "membership" if usage else (
                "free" if item.gym_class.price is None or item.gym_class.price <= 0 else "single_session"
            )),
            membership_name=usage[1] if usage else None,
        ))
    return result


def _guest_pass_status(item: PgGuestPass, now: datetime | None = None) -> Literal["active", "redeemed", "expired"]:
    current = now or datetime.now(timezone.utc)
    if item.redeemed_at is not None:
        return "redeemed"
    return "expired" if (_utc(item.expires_at) or current) <= current else "active"


def _guest_pass_out(item: PgGuestPass, *, code: str | None = None) -> GuestPassOut:
    now = datetime.now(timezone.utc)
    return GuestPassOut(
        id=item.id,
        status=_guest_pass_status(item, now),
        created_at=_utc(item.created_at) or now,
        expires_at=_utc(item.expires_at) or now,
        redeemed_at=_utc(item.redeemed_at),
        code=code,
    )


def _load_unredeemed_guest_pass(
    db: Session, code: str, recipient_member_id: int, *, lock: bool = False
) -> tuple[PgGuestPass, datetime]:
    _require_guest_pass_booking_schema(db)
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    statement = select(PgGuestPass).where(PgGuestPass.code_hash == digest)
    if lock:
        statement = statement.with_for_update()
    item = db.scalar(statement)
    if item is None:
        raise HTTPException(status_code=404, detail="This guest pass is invalid.")
    now = datetime.now(timezone.utc)
    if item.redeemed_at is not None or item.booking_id is not None or item.redeemed_by_member_id is not None:
        raise HTTPException(status_code=409, detail="This guest pass has already been used.")
    if (_utc(item.expires_at) or now) <= now:
        raise HTTPException(status_code=409, detail="This guest pass has expired.")
    if item.member_id == recipient_member_id:
        raise HTTPException(status_code=409, detail="You cannot redeem your own guest pass.")
    return item, now


@router.get("/api/me/guest-passes", response_model=list[GuestPassOut])
def my_guest_passes(db: DbSession, user: PgCurrentUser) -> list[GuestPassOut]:
    _require_guest_pass_booking_schema(db)
    member = _member_required(db, user)
    passes = db.scalars(
        select(PgGuestPass)
        .where(PgGuestPass.member_id == member.id)
        .order_by(PgGuestPass.created_at.desc(), PgGuestPass.id.desc())
        .limit(100)
    ).all()
    return [_guest_pass_out(item) for item in passes]


@router.post("/api/me/guest-passes", response_model=GuestPassOut, status_code=201)
def create_guest_pass(db: DbSession, user: PgCurrentUser) -> GuestPassOut:
    _require_guest_pass_booking_schema(db)
    _require_table(db, "memberships")
    member = _member_required(db, user)
    _refresh_membership_lifecycle(db, member.id)
    # Serialize pass issuance per member to make the active-pass limit reliable.
    db.scalar(select(PgMember).where(PgMember.id == member.id).with_for_update())
    now = datetime.now(timezone.utc)
    today = application_today()
    active_membership = db.scalar(
        select(PgMembership)
        .where(
            PgMembership.member_id == member.id,
            PgMembership.status == "active",
            PgMembership.start_date <= today,
            PgMembership.end_date >= today,
        )
        .order_by(PgMembership.id.desc())
        .with_for_update()
    )
    if active_membership is None:
        db.rollback()
        raise HTTPException(status_code=403, detail="An active membership is required to create a guest pass.")
    active_count = db.scalar(
        select(func.count(PgGuestPass.id)).where(
            PgGuestPass.member_id == member.id,
            PgGuestPass.redeemed_at.is_(None),
            PgGuestPass.expires_at > now,
        )
    ) or 0
    if active_count >= 3:
        raise HTTPException(status_code=409, detail="You already have the maximum number of active guest passes.")
    code = secrets.token_urlsafe(12)
    item = PgGuestPass(
        member_id=member.id,
        code_hash=hashlib.sha256(code.encode("utf-8")).hexdigest(),
        expires_at=now + timedelta(hours=24),
        created_at=now,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    # The clear-text code is returned once and is never stored in the database.
    return _guest_pass_out(item, code=code)


@router.post("/api/classes/{class_id}/guest-pass/validate", response_model=GuestPassValidateOut)
def validate_guest_pass_for_class(
    class_id: int,
    payload: GuestPassValidateInput,
    db: DbSession,
    user: Annotated[PgUser, Depends(require_pg_roles("member"))],
) -> GuestPassValidateOut:
    member = _member_required(db, user)
    gym_class = _load_class(db, class_id)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    class_start = _utc(gym_class.starts_at)
    if class_start is None or class_start <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="This class has already started or has no valid start time.")
    guest_pass, _now = _load_unredeemed_guest_pass(db, payload.code.get_secret_value(), member.id)
    if _active_booking_count(db, class_id) >= gym_class.capacity:
        raise HTTPException(status_code=409, detail="This class is full.")
    active = db.scalar(select(PgBooking.id).where(
        PgBooking.member_id == member.id,
        PgBooking.gym_class_id == class_id,
        _active_expression(),
    ).limit(1))
    if active is not None:
        raise HTTPException(status_code=409, detail="You already booked this class.")
    return GuestPassValidateOut(
        class_id=class_id,
        original_price=gym_class.price or Decimal("0.00"),
        final_price=Decimal("0.00"),
        expires_at=_utc(guest_pass.expires_at) or datetime.now(timezone.utc),
    )


@router.post("/api/guest-passes/redeem", status_code=410)
def legacy_guest_pass_redeem(_user: PgCurrentUser) -> None:
    """Prevent the old front-desk flow from consuming a pass without a booking."""
    raise HTTPException(
        status_code=410,
        detail="Guest passes are redeemed by a Member when confirming a class booking.",
    )


@router.get("/api/admin/guest-passes", response_model=list[AdminGuestPassOut])
def admin_guest_pass_history(
    db: DbSession, _admin: PgAdmins
) -> list[AdminGuestPassOut]:
    _require_guest_pass_booking_schema(db)
    issuer = aliased(PgMember)
    recipient = aliased(PgMember)
    rows = db.execute(
        select(
            PgGuestPass,
            issuer.full_name,
            recipient.id,
            recipient.full_name,
            PgBooking.id,
            PgClass.id,
            PgClass.title,
            PgClass.starts_at,
        )
        .join(issuer, issuer.id == PgGuestPass.member_id)
        .outerjoin(recipient, recipient.id == PgGuestPass.redeemed_by_member_id)
        .outerjoin(PgBooking, PgBooking.id == PgGuestPass.booking_id)
        .outerjoin(PgClass, PgClass.id == PgBooking.gym_class_id)
        .order_by(PgGuestPass.created_at.desc(), PgGuestPass.id.desc())
        .limit(200)
    ).all()
    now = datetime.now(timezone.utc)
    return [
        AdminGuestPassOut(
            id=item.id,
            status=_guest_pass_status(item, now),
            issuer_member_id=item.member_id,
            issuer_name=issuer_name,
            recipient_member_id=recipient_id,
            recipient_name=recipient_name,
            booking_id=booking_id,
            class_id=class_id,
            class_name=class_name,
            class_starts_at=_utc(class_starts_at),
            created_at=_utc(item.created_at) or now,
            expires_at=_utc(item.expires_at) or now,
            redeemed_at=_utc(item.redeemed_at),
        )
        for item, issuer_name, recipient_id, recipient_name, booking_id, class_id, class_name, class_starts_at in rows
    ]


def _class_review_out(item: PgClassReview) -> ClassReviewOut:
    return ClassReviewOut(
        id=item.id,
        class_id=item.class_id,
        # Reviews are public, but member names/emails are private profile data.
        member_name=None,
        rating=item.rating,
        comment=item.comment or "",
        created_at=_utc(item.created_at) or datetime.now(timezone.utc),
        updated_at=_utc(item.updated_at) or datetime.now(timezone.utc),
    )


def _class_review_load_options():
    # Keep reads compatible until the additive trainer-rating column is
    # applied: selecting the ORM entity wholesale would request that column
    # from older schemas even for endpoints that do not need it.
    return load_only(
        PgClassReview.id,
        PgClassReview.booking_id,
        PgClassReview.member_id,
        PgClassReview.class_id,
        PgClassReview.rating,
        PgClassReview.comment,
        PgClassReview.created_at,
        PgClassReview.updated_at,
    )


def _attendance_load_options():
    """Select only stable columns until the optional trainer snapshot migration exists."""
    return load_only(
        PgClassAttendance.booking_id,
        PgClassAttendance.status,
        PgClassAttendance.failed_attempts,
        PgClassAttendance.locked_until,
        PgClassAttendance.checked_in_at,
        PgClassAttendance.updated_at,
    )


def _insert_class_attendance(
    db: Session,
    *,
    booking_id: int,
    status: str,
    failed_attempts: int,
    locked_until: datetime | None,
    checked_in_at: datetime | None,
    updated_at: datetime,
    trainer_snapshot: int | None = None,
) -> PgClassAttendance:
    values: dict[str, Any] = {
        "booking_id": booking_id,
        "status": status,
        "failed_attempts": failed_attempts,
        "locked_until": locked_until,
        "checked_in_at": checked_in_at,
        "updated_at": updated_at,
    }
    if _column_exists(db, "class_attendance", "trainer_id"):
        values["trainer_id"] = trainer_snapshot
    db.execute(PgClassAttendance.__table__.insert().values(**values))
    return PgClassAttendance(**values)


def _capture_attendance_trainer(db: Session, booking_id: int, trainer_id: int | None) -> None:
    """Capture the session's assigned trainer once, without backfilling history."""
    if trainer_id is None or not _column_exists(db, "class_attendance", "trainer_id"):
        return
    attendance_table = PgClassAttendance.__table__
    db.execute(
        update(attendance_table)
        .where(
            attendance_table.c.booking_id == booking_id,
            attendance_table.c.trainer_id.is_(None),
        )
        .values(trainer_id=trainer_id)
    )


@router.get("/api/classes/{class_id}/reviews", response_model=list[ClassReviewOut])
def class_reviews(class_id: int, db: DbSession) -> list[ClassReviewOut]:
    _require_table(db, "class_reviews")
    if db.get(PgClass, class_id) is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    items = db.scalars(
        select(PgClassReview)
        .options(_class_review_load_options())
        .where(PgClassReview.class_id == class_id)
        .order_by(PgClassReview.created_at.desc(), PgClassReview.id.desc())
        .limit(100)
    ).all()
    return [_class_review_out(item) for item in items]


@router.get("/api/me/reviewable-classes", response_model=list[ReviewableClassOut])
def reviewable_classes(db: DbSession, user: PgCurrentUser) -> list[ReviewableClassOut]:
    _require_tables(db, "class_reviews", "class_attendance")
    member = _member_required(db, user)
    now = datetime.now(timezone.utc)
    rows = db.scalars(
        select(PgBooking)
        .join(PgClass, PgClass.id == PgBooking.gym_class_id)
        # Only members who actually attended the class may leave feedback.
        .join(PgClassAttendance, PgClassAttendance.booking_id == PgBooking.id)
        .options(
            joinedload(PgBooking.gym_class).joinedload(PgClass.trainer_record),
        )
        .where(
            PgBooking.member_id == member.id,
            _active_expression(),
            PgClassAttendance.status == "attended",
            # Do not offer a review until the class has definitely finished.
            # Some legacy rows have no end_time; their completion cannot be
            # established safely, so they remain non-reviewable.
            PgClass.ends_at.is_not(None),
            PgClass.ends_at < _naive_utc(now),
        )
        .order_by(PgClass.starts_at.desc(), PgBooking.id.desc())
        .limit(100)
    ).unique().all()
    classes_by_id = {item.gym_class.id: item.gym_class for item in rows}
    _attach_class_details(db, list(classes_by_id.values()))
    booking_ids = [item.id for item in rows]
    reviews = db.scalars(
        select(PgClassReview)
        .options(_class_review_load_options())
        .where(PgClassReview.booking_id.in_(booking_ids))
    ).all() if booking_ids else []
    review_by_booking = {item.booking_id: item for item in reviews}
    return [
        ReviewableClassOut(
            booking_id=item.id,
            gym_class=_class_out(item.gym_class),
            review=_class_review_out(review_by_booking[item.id]) if item.id in review_by_booking else None,
        )
        for item in rows
    ]


@router.put("/api/me/bookings/{booking_id}/review", response_model=ClassReviewOut)
def save_class_review(
    booking_id: int,
    payload: ClassReviewCreate,
    db: DbSession,
    user: PgCurrentUser,
) -> ClassReviewOut:
    _require_tables(db, "class_reviews", "class_attendance")
    member = _member_required(db, user)
    booking = db.scalar(
        select(PgBooking).where(PgBooking.id == booking_id).with_for_update()
    )
    if booking is None or booking.member_id != member.id:
        raise HTTPException(status_code=404, detail="This completed booking could not be found.")
    if not booking.is_active:
        raise HTTPException(status_code=409, detail="Only a confirmed booking can be reviewed.")
    gym_class = db.get(PgClass, booking.gym_class_id)
    now = datetime.now(timezone.utc)
    if (
        gym_class is None
        or gym_class.ends_at is None
        or gym_class.ends_at >= _naive_utc(now)
    ):
        raise HTTPException(status_code=409, detail="A class can be reviewed after it has finished.")
    attendance = db.get(
        PgClassAttendance,
        booking.id,
        options=[_attendance_load_options()],
    )
    if attendance is None or attendance.status != "attended":
        raise HTTPException(status_code=403, detail="Only members who attended this class can leave a review.")
    item = db.scalar(
        select(PgClassReview)
        .options(_class_review_load_options())
        .where(PgClassReview.booking_id == booking.id)
        .with_for_update()
    )
    if item is None:
        values = {
            "booking_id": booking.id,
            "member_id": member.id,
            "class_id": gym_class.id,
            "rating": payload.rating,
            "comment": payload.comment,
            "created_at": now,
            "updated_at": now,
        }
        trainer_snapshot = None
        if (
            _column_exists(db, "class_reviews", "trainer_id")
            and _column_exists(db, "class_attendance", "trainer_id")
        ):
            trainer_snapshot = db.scalar(
                select(PgClassAttendance.__table__.c.trainer_id).where(
                    PgClassAttendance.__table__.c.booking_id == booking.id
                )
            )
        if trainer_snapshot is not None:
            values["trainer_id"] = trainer_snapshot
        inserted = db.execute(PgClassReview.__table__.insert().values(**values))
        item = PgClassReview(id=inserted.inserted_primary_key[0], **values)
    else:
        if item.member_id != member.id:
            raise HTTPException(status_code=403, detail="You cannot edit another member's review.")
        item.rating = payload.rating
        item.comment = payload.comment
        item.updated_at = now
    db.commit()
    return _class_review_out(item)


@router.get("/api/branches", response_model=list[BranchOut])
def list_active_branches(db: DbSession) -> list[BranchOut]:
    _require_table(db, "branches")
    items = db.scalars(
        select(PgBranch).where(PgBranch.is_active.is_(True)).order_by(PgBranch.name, PgBranch.id)
    ).all()
    return [_branch_out(item) for item in items]


@router.get("/api/manage/branches", response_model=list[BranchOut])
def list_managed_branches(db: DbSession, _manager: PgManagers) -> list[BranchOut]:
    _require_table(db, "branches")
    return [_branch_out(item) for item in db.scalars(select(PgBranch).order_by(PgBranch.name, PgBranch.id)).all()]


@router.post("/api/branches", response_model=BranchOut, status_code=201)
def create_branch(payload: BranchCreate, db: DbSession, _manager: PgManagers) -> BranchOut:
    _require_table(db, "branches")
    values = payload.model_dump()
    values["name"] = values.pop("branch_name")
    item = PgBranch(**values)
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A branch with this name already exists.") from exc
    db.refresh(item)
    return _branch_out(item)


@router.patch("/api/branches/{branch_id}", response_model=BranchOut)
def update_branch(branch_id: int, payload: BranchUpdate, db: DbSession, _manager: PgManagers) -> BranchOut:
    _require_table(db, "branches")
    item = db.get(PgBranch, branch_id, with_for_update=True)
    if item is None:
        raise HTTPException(status_code=404, detail="This branch could not be found.")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, "name" if key == "branch_name" else key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A branch with this name already exists.") from exc
    db.refresh(item)
    return _branch_out(item)


@router.patch("/api/trainers/{trainer_id}/branches", response_model=list[BranchOut])
def assign_trainer_branches(
    trainer_id: int, payload: TrainerBranchUpdate, db: DbSession, _manager: PgManagers
) -> list[BranchOut]:
    _require_tables(db, "trainer_branches", "branches", "class_details")
    if db.get(PgTrainer, trainer_id) is None:
        raise HTTPException(status_code=404, detail="This trainer could not be found.")
    branches = db.scalars(
        select(PgBranch).where(PgBranch.id.in_(payload.branch_ids), PgBranch.is_active.is_(True))
    ).all() if payload.branch_ids else []
    if len(branches) != len(payload.branch_ids):
        raise HTTPException(status_code=422, detail="Choose active branches that exist.")
    class_branch_ids = set(db.scalars(
        select(PgClassDetails.branch_id)
        .join(PgClass, PgClass.id == PgClassDetails.class_id)
        .where(PgClass.trainer_id == trainer_id)
    ).all())
    if not class_branch_ids.issubset(set(payload.branch_ids)):
        raise HTTPException(
            status_code=409,
            detail="A trainer must remain assigned to every branch where they teach a class.",
        )
    db.execute(delete(PgTrainerBranch).where(PgTrainerBranch.trainer_id == trainer_id))
    db.add_all(PgTrainerBranch(trainer_id=trainer_id, branch_id=item.id) for item in branches)
    db.commit()
    return [_branch_out(item) for item in branches]


@router.get("/api/trainers/{trainer_id}/branches", response_model=list[BranchOut])
def get_trainer_branches(trainer_id: int, db: DbSession) -> list[BranchOut]:
    _require_tables(db, "trainer_branches", "branches")
    if db.get(PgTrainer, trainer_id) is None:
        raise HTTPException(status_code=404, detail="This trainer could not be found.")
    rows = db.scalars(
        select(PgBranch).join(PgTrainerBranch, PgTrainerBranch.branch_id == PgBranch.id)
        .where(PgTrainerBranch.trainer_id == trainer_id).order_by(PgBranch.name)
    ).all()
    return [_branch_out(item) for item in rows]


@router.get("/api/membership-plans", response_model=list[MembershipPlanOut])
def list_membership_plans(db: DbSession) -> list[MembershipPlanOut]:
    _require_table(db, "membership_plans")
    rows = db.scalars(
        select(PgMembershipPlan).where(PgMembershipPlan.is_active.is_(True)).order_by(PgMembershipPlan.price, PgMembershipPlan.name)
    ).all()
    return [MembershipPlanOut(
        id=item.id, plan_name=item.name, description=item.description, price=item.price,
        duration_months=item.duration_months, access_scope=item.access_scope,
        is_active=item.is_active, created_at=_utc(item.created_at),
    ) for item in rows]


@router.get("/api/manage/membership-plans", response_model=list[MembershipPlanOut])
def list_managed_membership_plans(db: DbSession, _manager: PgManagers) -> list[MembershipPlanOut]:
    _require_table(db, "membership_plans")
    rows = db.scalars(select(PgMembershipPlan).order_by(PgMembershipPlan.name)).all()
    return [MembershipPlanOut(
        id=item.id, plan_name=item.name, description=item.description, price=item.price,
        duration_months=item.duration_months, access_scope=item.access_scope,
        is_active=item.is_active, created_at=_utc(item.created_at),
    ) for item in rows]


@router.post("/api/membership-plans", response_model=MembershipPlanOut, status_code=201)
def create_membership_plan(payload: MembershipPlanCreate, db: DbSession, _manager: PgManagers) -> MembershipPlanOut:
    _require_table(db, "membership_plans")
    if payload.access_scope == "single_branch" and not db.scalar(select(PgBranch.id).where(PgBranch.is_active.is_(True)).limit(1)):
        raise HTTPException(status_code=409, detail="Create an active branch before adding a single-branch plan.")
    item = PgMembershipPlan(
        name=payload.plan_name.strip(), description=payload.description,
        price=payload.price, duration_months=payload.duration_months,
        access_scope=payload.access_scope, is_active=payload.is_active,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A plan with this name already exists.") from exc
    db.refresh(item)
    return MembershipPlanOut(
        id=item.id, plan_name=item.name, description=item.description, price=item.price,
        duration_months=item.duration_months, access_scope=item.access_scope,
        is_active=item.is_active, created_at=_utc(item.created_at),
    )


@router.patch("/api/membership-plans/{plan_id}", response_model=MembershipPlanOut)
def update_membership_plan(
    plan_id: int, payload: MembershipPlanUpdate, db: DbSession, _manager: PgManagers
) -> MembershipPlanOut:
    _require_table(db, "membership_plans")
    item = db.get(PgMembershipPlan, plan_id, with_for_update=True)
    if item is None:
        raise HTTPException(status_code=404, detail="This membership plan could not be found.")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, "name" if key == "plan_name" else key, value.strip() if key == "plan_name" and value else value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A plan with this name already exists.") from exc
    db.refresh(item)
    return MembershipPlanOut(
        id=item.id, plan_name=item.name, description=item.description, price=item.price,
        duration_months=item.duration_months, access_scope=item.access_scope,
        is_active=item.is_active, created_at=_utc(item.created_at),
    )


@router.get("/api/me/memberships", response_model=list[MembershipOut])
def my_memberships(db: DbSession, user: PgCurrentUser) -> list[MembershipOut]:
    _require_tables(db, "memberships", "membership_plans")
    member = _member_required(db, user)
    _refresh_membership_lifecycle(db, member.id)
    rows = db.execute(
        select(PgMembership, PgMembershipPlan, PgBranch)
        .outerjoin(PgMembershipPlan, PgMembershipPlan.id == PgMembership.plan_id)
        .outerjoin(PgBranch, PgBranch.id == PgMembership.branch_id)
        .where(PgMembership.member_id == member.id)
        .order_by(PgMembership.created_at.desc(), PgMembership.id.desc())
    ).all()
    memberships = [item for item, _plan, _branch in rows]
    cancelled, scheduled = _membership_extras(db, memberships)
    lifecycle_available = _membership_lifecycle_available(db)
    return [
        _membership_out(
            item, plan, branch,
            cancel_at_period_end=item.id in cancelled,
            scheduled=scheduled.get(item.id),
            lifecycle_available=lifecycle_available,
        )
        for item, plan, branch in rows
    ]


@router.get("/api/admin/memberships", response_model=list[MembershipOut])
def all_memberships(db: DbSession, _manager: PgManagers) -> list[MembershipOut]:
    _require_tables(db, "memberships", "membership_plans")
    rows = db.execute(
        select(PgMembership, PgMembershipPlan, PgBranch)
        .outerjoin(PgMembershipPlan, PgMembershipPlan.id == PgMembership.plan_id)
        .outerjoin(PgBranch, PgBranch.id == PgMembership.branch_id)
        .order_by(PgMembership.created_at.desc(), PgMembership.id.desc())
        .limit(500)
    ).all()
    return [_membership_out(item, plan, branch) for item, plan, branch in rows]


@router.post("/api/membership-plans/{plan_id}/checkout", response_model=MembershipCheckoutOut, status_code=201)
def start_membership_checkout(
    plan_id: int, payload: MembershipCheckoutInput, db: DbSession, user: PgCurrentUser
) -> MembershipCheckoutOut:
    _require_tables(
        db, "memberships", "membership_plans", "branches", "payments",
        *MEMBERSHIP_LIFECYCLE_TABLES,
    )
    member = _member_required(db, user)
    _refresh_membership_lifecycle(db, member.id)
    # Serialize purchases for this member; the partial unique index is the
    # database-level backstop if concurrent requests race across connections.
    member = db.scalar(select(PgMember).where(PgMember.id == member.id).with_for_update())
    assert member is not None
    plan = db.get(PgMembershipPlan, plan_id)
    if plan is None or not plan.is_active:
        raise HTTPException(status_code=404, detail="This membership plan is unavailable.")
    if plan.access_scope == "single_branch":
        branch = db.get(PgBranch, payload.branch_id) if payload.branch_id else None
        if branch is None or not branch.is_active:
            raise HTTPException(status_code=422, detail="Select an active branch for this membership.")
        branch_id = branch.id
    else:
        branch_id = None
    today = application_today()
    if payload.operation_key:
        purchase_event_key = f"purchase:{payload.operation_key}"
        existing_event = db.scalar(
            select(PgMembershipEvent)
            .join(PgMembership, PgMembership.id == PgMembershipEvent.membership_id)
            .where(PgMembershipEvent.event_key == purchase_event_key, PgMembership.member_id == member.id)
        )
        if existing_event:
            if existing_event.plan_id != plan.id:
                raise HTTPException(status_code=409, detail="This purchase request key was already used.")
            membership = db.get(PgMembership, existing_event.membership_id)
            if membership is None:
                raise HTTPException(status_code=409, detail="The saved membership purchase is unavailable.")
            return MembershipCheckoutOut(
                membership_id=membership.id, payment_id=existing_event.payment_id, activated=True
            )
        if db.scalar(select(PgMembershipEvent.id).where(PgMembershipEvent.event_key == purchase_event_key)):
            raise HTTPException(status_code=409, detail="This purchase request key was already used.")
    existing = db.scalars(
        select(PgMembership).where(
            PgMembership.member_id == member.id,
            PgMembership.status.in_(("pending", "active")),
        ).order_by(PgMembership.id.desc()).with_for_update()
    ).all()
    for item in existing:
        if item.status == "active" and item.end_date and item.end_date < today:
            item.status = "expired"
        else:
            raise HTTPException(status_code=409, detail="You already have a pending or active membership.")
    is_free = plan.price <= 0
    if not is_free and payload.payment_method_id is None and payload.payment_method != "apple_pay":
        raise HTTPException(status_code=422, detail="Choose Visa or Apple Pay.")
    payment_method_label = None if is_free else _selected_payment_label(db, member.id, payload)
    membership = PgMembership(
        member_id=member.id, plan_id=plan.id, branch_id=branch_id,
        access_scope=plan.access_scope,
        status="active",
        start_date=today,
        end_date=_add_months(today, plan.duration_months),
    )
    db.add(membership)
    db.flush()
    payment: PgPayment | None = None
    if not is_free:
        assert payment_method_label is not None
        payment = _new_demo_payment(member.id, plan.price, payment_method_label, booking_id=None)
        db.add(payment)
        db.flush()
        membership.payment_id = payment.id
        _write_notification(db, user.id, "payment_confirmed", amount=payment.amount)
    event_key = f"purchase:{payload.operation_key or uuid4().hex}"
    _record_membership_event(
        db, membership, "purchased", plan=plan, amount=plan.price,
        payment=payment, effective_on=today, event_key=event_key,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already have a pending or active membership.") from exc
    return MembershipCheckoutOut(
        checkout_url=None, membership_id=membership.id, payment_id=payment.id if payment else None, activated=True
    )


@router.get("/api/me/membership-history", response_model=list[MembershipHistoryOut])
def my_membership_history(db: DbSession, user: PgCurrentUser) -> list[MembershipHistoryOut]:
    _require_table(db, "membership_events")
    member = _member_required(db, user)
    _refresh_membership_lifecycle(db, member.id)
    rows = db.execute(
        select(PgMembershipEvent, PgPayment)
        .join(PgMembership, PgMembership.id == PgMembershipEvent.membership_id)
        .outerjoin(PgPayment, PgPayment.id == PgMembershipEvent.payment_id)
        .where(PgMembership.member_id == member.id)
        .order_by(PgMembershipEvent.created_at.desc(), PgMembershipEvent.id.desc())
        .limit(300)
    ).all()
    return [MembershipHistoryOut(
        id=event.id, event_type=event.event_type, plan_name=event.plan_name,
        amount=event.amount, payment_method=payment.method if payment else None,
        payment_status=_payment_status(payment.status) if payment else None,
        effective_on=event.effective_on, created_at=_utc(event.created_at),
    ) for event, payment in rows]


@router.post("/api/me/memberships/{membership_id}/cancel", response_model=MembershipOut)
def cancel_membership(membership_id: int, db: DbSession, user: PgCurrentUser) -> MembershipOut:
    _require_tables(db, *MEMBERSHIP_LIFECYCLE_TABLES)
    member = _member_required(db, user)
    _refresh_membership_lifecycle(db, member.id)
    membership = _membership_for_member(db, membership_id, member.id)
    today = application_today()
    if membership.status != "active" or membership.end_date is None or membership.end_date < today:
        raise HTTPException(status_code=409, detail="Only an unexpired membership can be cancelled.")
    if not _membership_cancelled(db, membership.id):
        scheduled = db.scalar(select(PgMembershipPlanChange).where(
            PgMembershipPlanChange.membership_id == membership.id,
            PgMembershipPlanChange.status == "scheduled",
        ).with_for_update())
        if scheduled:
            scheduled.status = "cancelled"
            scheduled.updated_at = _naive_utc(datetime.now(timezone.utc))
            if scheduled.payment_id is not None:
                payment = db.get(PgPayment, scheduled.payment_id, with_for_update=True)
                if payment and _payment_status(payment.status) == "paid":
                    payment.status = "refunded"
                    _write_notification(db, user.id, "payment_refunded", amount=payment.amount)
            plan = db.get(PgMembershipPlan, scheduled.target_plan_id)
            _record_membership_event(
                db, membership, "plan_change_cancelled", plan=plan,
                payment=db.get(PgPayment, scheduled.payment_id) if scheduled.payment_id else None,
                plan_change=scheduled,
                effective_on=scheduled.effective_on, event_key=f"plan-cancel:{uuid4().hex}",
            )
        _set_membership_cancellation(db, membership.id, True)
        _record_membership_event(
            db, membership, "cancelled", effective_on=membership.end_date,
            event_key=f"membership-cancel:{membership.id}:{uuid4().hex}",
        )
        db.commit()
    return _membership_view(db, membership)


@router.post("/api/me/memberships/{membership_id}/reactivate", response_model=MembershipOut)
def reactivate_membership(membership_id: int, db: DbSession, user: PgCurrentUser) -> MembershipOut:
    _require_tables(db, *MEMBERSHIP_LIFECYCLE_TABLES)
    member = _member_required(db, user)
    _refresh_membership_lifecycle(db, member.id)
    membership = _membership_for_member(db, membership_id, member.id)
    today = application_today()
    if membership.status != "active" or membership.end_date is None or membership.end_date < today:
        raise HTTPException(status_code=409, detail="An expired membership must be purchased again.")
    if _membership_cancelled(db, membership.id):
        _set_membership_cancellation(db, membership.id, False)
        _record_membership_event(
            db, membership, "reactivated", effective_on=today,
            event_key=f"membership-reactivate:{membership.id}:{uuid4().hex}",
        )
        db.commit()
    return _membership_view(db, membership)


@router.post("/api/me/memberships/{membership_id}/renew", response_model=MembershipActionOut)
def renew_membership(
    membership_id: int, payload: MembershipOperationInput, db: DbSession, user: PgCurrentUser
) -> MembershipActionOut:
    _require_tables(db, "memberships", "membership_plans", "payments", *MEMBERSHIP_LIFECYCLE_TABLES)
    member = _member_required(db, user)
    _refresh_membership_lifecycle(db, member.id)
    membership = _membership_for_member(db, membership_id, member.id)
    event_key = f"renew:{payload.operation_key}"
    existing = db.scalar(
        select(PgMembershipEvent)
        .join(PgMembership, PgMembership.id == PgMembershipEvent.membership_id)
        .where(PgMembershipEvent.event_key == event_key, PgMembership.member_id == member.id)
    )
    if existing:
        payment = db.get(PgPayment, existing.payment_id) if existing.payment_id else None
        return MembershipActionOut(
            membership_id=membership.id, action="renewed", payment_id=existing.payment_id,
            amount=existing.amount, effective_on=existing.effective_on or application_today(), activated=True,
        )
    today = application_today()
    if membership.status not in {"active", "expired"}:
        raise HTTPException(status_code=409, detail="This membership cannot be renewed.")
    if _has_scheduled_membership_change(db, membership.id):
        raise HTTPException(status_code=409, detail="Cancel the scheduled plan change before renewing.")
    plan = db.get(PgMembershipPlan, membership.plan_id)
    if plan is None:
        raise HTTPException(status_code=409, detail="Membership plan information is unavailable.")
    starts_on = (
        membership.end_date + timedelta(days=1)
        if membership.status == "active" and membership.end_date and membership.end_date >= today
        else today
    )
    amount = plan.price
    method_label = _selected_payment_label(db, member.id, payload) if amount > 0 else None
    payment = _new_demo_payment(member.id, amount, method_label) if amount > 0 and method_label else None
    if payment:
        db.add(payment)
        db.flush()
    membership.status = "active"
    if starts_on == today and (membership.end_date is None or membership.end_date < today):
        membership.start_date = today
    membership.end_date = _add_months(starts_on, plan.duration_months)
    if payment:
        membership.payment_id = payment.id
        _write_notification(db, user.id, "payment_confirmed", amount=payment.amount)
    _set_membership_cancellation(db, membership.id, False)
    _record_membership_event(
        db, membership, "renewed", plan=plan, amount=amount, payment=payment,
        effective_on=starts_on, event_key=event_key,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This renewal could not be completed safely.") from exc
    return MembershipActionOut(
        membership_id=membership.id, action="renewed", payment_id=payment.id if payment else None,
        amount=amount, effective_on=starts_on, activated=True,
    )


@router.get("/api/me/memberships/{membership_id}/change-preview", response_model=MembershipChangePreviewOut)
def preview_membership_change(
    membership_id: int, db: DbSession, user: PgCurrentUser,
    plan_id: int = Query(ge=1), branch_id: int | None = Query(default=None, ge=1),
) -> MembershipChangePreviewOut:
    _require_tables(db, *MEMBERSHIP_LIFECYCLE_TABLES)
    member = _member_required(db, user)
    membership = _membership_for_member(db, membership_id, member.id, lock=False)
    if _membership_cancelled(db, membership.id):
        raise HTTPException(status_code=409, detail="Reactivate the membership before changing its plan.")
    if _has_scheduled_membership_change(db, membership.id):
        raise HTTPException(status_code=409, detail="A plan change is already scheduled.")
    current_plan = db.get(PgMembershipPlan, membership.plan_id)
    if current_plan is None:
        raise HTTPException(status_code=409, detail="Membership plan information is unavailable.")
    target_plan, target_branch_id, target_branch = _membership_target(db, plan_id, branch_id)
    if (target_plan.id, target_plan.access_scope, target_branch_id) == (
        current_plan.id, membership.access_scope, membership.branch_id
    ):
        raise HTTPException(status_code=409, detail="This is already your current membership plan.")
    today = application_today()
    return _membership_change_preview(
        membership, current_plan, target_plan, target_branch_id, target_branch,
        today,
        _membership_remaining_term_months(db, membership, current_plan, today),
    )


@router.post("/api/me/memberships/{membership_id}/change", response_model=MembershipActionOut)
def change_membership_plan(
    membership_id: int, payload: MembershipPlanChangeInput, db: DbSession, user: PgCurrentUser
) -> MembershipActionOut:
    _require_tables(db, "memberships", "membership_plans", "payments", *MEMBERSHIP_LIFECYCLE_TABLES)
    member = _member_required(db, user)
    membership = _membership_for_member(db, membership_id, member.id)
    operation_event = db.scalar(
        select(PgMembershipEvent)
        .join(PgMembership, PgMembership.id == PgMembershipEvent.membership_id)
        .where(
            PgMembershipEvent.event_key.in_((f"upgrade:{payload.operation_key}", f"downgrade:{payload.operation_key}")),
            PgMembership.member_id == member.id,
        )
    )
    if operation_event:
        payment = db.get(PgPayment, operation_event.payment_id) if operation_event.payment_id else None
        action = "upgraded" if operation_event.event_type == "upgraded" else "downgrade_scheduled"
        return MembershipActionOut(
            membership_id=membership.id, action=action,
            payment_id=operation_event.payment_id, amount=operation_event.amount,
            effective_on=operation_event.effective_on or application_today(), activated=action == "upgraded",
        )
    if _has_scheduled_membership_change(db, membership.id):
        raise HTTPException(status_code=409, detail="A plan change is already scheduled.")
    if _membership_cancelled(db, membership.id):
        raise HTTPException(status_code=409, detail="Reactivate the membership before changing its plan.")
    current_plan = db.get(PgMembershipPlan, membership.plan_id)
    if current_plan is None:
        raise HTTPException(status_code=409, detail="Membership plan information is unavailable.")
    target_plan, target_branch_id, target_branch = _membership_target(db, payload.target_plan_id, payload.branch_id)
    today = application_today()
    preview = _membership_change_preview(
        membership, current_plan, target_plan, target_branch_id, target_branch, today,
        _membership_remaining_term_months(db, membership, current_plan, today),
    )
    if preview.amount > 0 and payload.payment_method_id is None and payload.payment_method != "apple_pay":
        raise HTTPException(status_code=422, detail="Choose Visa or Apple Pay.")
    method_label = _selected_payment_label(db, member.id, payload) if preview.amount > 0 else None
    payment = _new_demo_payment(member.id, preview.amount, method_label) if method_label else None
    if payment:
        db.add(payment)
        db.flush()
        _write_notification(db, user.id, "payment_confirmed", amount=payment.amount)
    if preview.change_type == "upgrade":
        membership.plan_id = target_plan.id
        membership.access_scope = target_plan.access_scope
        membership.branch_id = target_branch_id
        if payment:
            membership.payment_id = payment.id
        _record_membership_event(
            db, membership, "upgraded", plan=target_plan, amount=preview.amount,
            payment=payment, effective_on=today,
            event_key=f"upgrade:{payload.operation_key}",
        )
        action: Literal["upgraded", "downgrade_scheduled"] = "upgraded"
        effective_on = today
    else:
        plan_change = PgMembershipPlanChange(
            membership_id=membership.id, target_plan_id=target_plan.id,
            target_access_scope=target_plan.access_scope, target_branch_id=target_branch_id,
            payment_id=payment.id if payment else None, effective_on=preview.effective_on,
            status="scheduled", operation_key=payload.operation_key,
            created_at=_naive_utc(datetime.now(timezone.utc)),
            updated_at=_naive_utc(datetime.now(timezone.utc)),
        )
        db.add(plan_change)
        _record_membership_event(
            db, membership, "downgrade_scheduled", plan=target_plan, amount=preview.amount,
            payment=payment, plan_change=plan_change, effective_on=preview.effective_on,
            event_key=f"downgrade:{payload.operation_key}",
        )
        action = "downgrade_scheduled"
        effective_on = preview.effective_on
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="The membership changed while this request was being processed.") from exc
    return MembershipActionOut(
        membership_id=membership.id, action=action, payment_id=payment.id if payment else None,
        amount=preview.amount, effective_on=effective_on, activated=action == "upgraded",
    )


@router.delete("/api/me/memberships/{membership_id}/scheduled-change", status_code=204)
def cancel_scheduled_membership_change(membership_id: int, db: DbSession, user: PgCurrentUser) -> None:
    _require_tables(db, *MEMBERSHIP_LIFECYCLE_TABLES)
    member = _member_required(db, user)
    membership = _membership_for_member(db, membership_id, member.id)
    scheduled = db.scalar(select(PgMembershipPlanChange).where(
        PgMembershipPlanChange.membership_id == membership.id,
        PgMembershipPlanChange.status == "scheduled",
    ).with_for_update())
    if scheduled is None:
        raise HTTPException(status_code=404, detail="There is no scheduled plan change to cancel.")
    scheduled.status = "cancelled"
    scheduled.updated_at = _naive_utc(datetime.now(timezone.utc))
    payment = db.get(PgPayment, scheduled.payment_id, with_for_update=True) if scheduled.payment_id else None
    amount = Decimal("0")
    if payment is not None and _payment_status(payment.status) == "paid":
        amount = payment.amount
        payment.status = "refunded"
        _write_notification(db, user.id, "payment_refunded", amount=payment.amount)
    target_plan = db.get(PgMembershipPlan, scheduled.target_plan_id)
    _record_membership_event(
        db, membership, "plan_change_cancelled", plan=target_plan, amount=amount,
        payment=payment, plan_change=scheduled, effective_on=scheduled.effective_on,
        event_key=f"plan-cancel:{uuid4().hex}",
    )
    db.commit()


@router.get("/api/trainers", response_model=list[TrainerOut])
def list_trainers(db: DbSession, search: str = Query(default="", max_length=100)) -> list[TrainerOut]:
    has_snapshot_column = _column_exists(db, "class_reviews", "trainer_id")
    filters = []
    if search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(or_(PgTrainer.full_name.ilike(pattern), PgTrainer.specialization.ilike(pattern)))
    statement = select(PgTrainer).where(*filters)
    if not has_snapshot_column:
        return [_trainer_out(item) for item in db.scalars(statement.order_by(PgTrainer.full_name, PgTrainer.id)).all()]

    review_summaries = (
        select(
            PgClassReview.trainer_id.label("trainer_id"),
            func.avg(PgClassReview.rating).label("average_rating"),
            func.count(PgClassReview.id).label("review_count"),
        )
        .where(PgClassReview.trainer_id.is_not(None))
        .group_by(PgClassReview.trainer_id)
        .subquery()
    )
    rows = db.execute(
        select(
            PgTrainer,
            review_summaries.c.average_rating,
            func.coalesce(review_summaries.c.review_count, 0),
        )
        .outerjoin(review_summaries, review_summaries.c.trainer_id == PgTrainer.id)
        .where(*filters)
        .order_by(PgTrainer.full_name, PgTrainer.id)
    ).all()
    return [
        _trainer_out(
            trainer,
            average_rating=float(average) if average is not None else None,
            review_count=int(count or 0),
        )
        for trainer, average, count in rows
    ]


@router.post("/api/trainers", response_model=TrainerOut, status_code=201)
def create_trainer(payload: TrainerCreate, db: DbSession, _manager: PgManagers) -> TrainerOut:
    if not payload.email:
        raise HTTPException(status_code=422, detail="Trainer email is required.")
    if payload.description and payload.description.strip():
        raise HTTPException(status_code=422, detail="The PostgreSQL trainers table has no description column.")
    if db.scalar(select(PgTrainer.id).where(func.lower(PgTrainer.full_name) == payload.full_name.casefold())):
        raise HTTPException(status_code=409, detail="A trainer with this name already exists.")
    trainer = PgTrainer(
        full_name=payload.full_name,
        email=payload.email,
        specialization=payload.specialization,
        experience=payload.experience,
        phone=payload.phone,
        created_at=_naive_utc(datetime.now(timezone.utc)),
    )
    db.add(trainer)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Trainer could not be saved; check existing constraints and required contact fields.") from exc
    db.refresh(trainer)
    return _trainer_out(trainer)


@router.patch("/api/trainers/{trainer_id}", response_model=TrainerOut)
def update_trainer(trainer_id: int, payload: TrainerUpdate, db: DbSession, _manager: PgManagers) -> TrainerOut:
    trainer = db.get(PgTrainer, trainer_id)
    if trainer is None:
        raise HTTPException(status_code=404, detail="This trainer could not be found.")
    changes = payload.model_dump(exclude_unset=True)
    description = changes.pop("description", None)
    if description and description.strip():
        raise HTTPException(status_code=422, detail="The PostgreSQL trainers table has no description column.")
    if not changes:
        raise HTTPException(status_code=422, detail="Provide a PostgreSQL-supported trainer field to update.")
    if "email" in changes and changes["email"] is None:
        raise HTTPException(status_code=422, detail="Trainer email is required.")
    for field, value in changes.items():
        mapped_field = "experience" if field == "experience" else field
        setattr(trainer, mapped_field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Trainer update conflicts with a database constraint.") from exc
    db.refresh(trainer)
    return _trainer_out(trainer)


@router.delete("/api/trainers/{trainer_id}", status_code=204)
def delete_trainer(trainer_id: int, db: DbSession, _manager: PgManagers) -> None:
    trainer = db.get(PgTrainer, trainer_id)
    if trainer is None:
        raise HTTPException(status_code=404, detail="This trainer could not be found.")
    if db.scalar(select(PgClass.id).where(PgClass.trainer_id == trainer_id).limit(1)) is not None:
        raise HTTPException(status_code=409, detail="This trainer is assigned to one or more classes. Reassign them before deleting.")
    db.delete(trainer)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This trainer is assigned to one or more classes.") from exc


def _duration_end(start: datetime, duration: int) -> datetime:
    return start + timedelta(minutes=duration)


def _get_trainer(db: Session, trainer_id: int | None, trainer_name: str | None) -> PgTrainer:
    trainer = db.get(PgTrainer, trainer_id) if trainer_id is not None else None
    if trainer is None and trainer_name:
        trainer = db.scalar(select(PgTrainer).where(func.lower(PgTrainer.full_name) == trainer_name.casefold()))
    if trainer is None:
        raise HTTPException(status_code=422, detail="Select an existing trainer for this class.")
    return trainer


def _require_trainer_branch(db: Session, trainer_id: int, branch_id: int) -> None:
    _require_table(db, "trainer_branches")
    assigned_trainer_id = db.scalar(
        select(PgTrainerBranch.trainer_id)
        .where(
            PgTrainerBranch.trainer_id == trainer_id,
            PgTrainerBranch.branch_id == branch_id,
        )
        .limit(1)
    )
    if assigned_trainer_id is None:
        raise HTTPException(
            status_code=422,
            detail="Assign this trainer to the selected branch before scheduling the class.",
        )


@router.post("/api/classes", response_model=GymClassOut, status_code=201)
def create_class(payload: ClassCreate, db: DbSession, _manager: PgManagers) -> GymClassOut:
    _require_tables(db, "class_details", "branches", "trainer_branches")
    if payload.branch_id is None:
        raise HTTPException(status_code=422, detail="Choose an active branch for this class.")
    branch = db.get(PgBranch, payload.branch_id)
    if branch is None or not branch.is_active:
        raise HTTPException(status_code=422, detail="Choose an active branch for this class.")
    trainer = _get_trainer(db, payload.trainer_id, payload.trainer)
    _require_trainer_branch(db, trainer.id, branch.id)
    starts_at = _naive_utc(payload.starts_at)
    item = PgClass(
        title=payload.title,
        starts_at=starts_at,
        ends_at=_duration_end(starts_at, payload.duration_minutes),
        capacity=payload.capacity,
        price=payload.price,
        trainer_id=trainer.id,
    )
    db.add(item)
    db.flush()
    db.add(PgClassDetails(
        class_id=item.id, branch_id=branch.id,
        class_type=payload.class_type.strip() if payload.class_type else None,
        description=payload.description.strip() or None,
        difficulty_level=payload.difficulty_level.strip() if payload.difficulty_level else None,
        exact_location=(payload.exact_location or payload.location).strip() or None,
        what_to_bring=payload.what_to_bring.strip() if payload.what_to_bring else None,
        class_rules=payload.class_rules.strip() if payload.class_rules else None,
        cancellation_policy=payload.cancellation_policy.strip() if payload.cancellation_policy else None,
    ))
    db.commit()
    loaded = _load_class(db, item.id)
    return _class_out(loaded)


@router.patch("/api/classes/{class_id}", response_model=GymClassOut)
def update_class(class_id: int, payload: ClassUpdate, db: DbSession, _manager: PgManagers) -> GymClassOut:
    item = _load_class(db, class_id, lock=True)
    if item is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    _require_tables(db, "class_details", "branches", "trainer_branches")
    details = _class_metadata(db, class_id)
    if details is None:
        raise HTTPException(
            status_code=409,
            detail="Assign this class to a branch before editing it.",
        )
    changes = payload.model_dump(exclude_unset=True)
    old_schedule = (item.starts_at, item.ends_at, item.trainer_id)
    extension_fields = {
        "description", "location", "branch_id", "class_type", "difficulty_level",
        "exact_location", "what_to_bring", "class_rules", "cancellation_policy",
    }
    extension_changes = {key: changes.pop(key) for key in list(changes) if key in extension_fields}
    branch_id = extension_changes.pop("branch_id", details.branch_id)
    branch = db.get(PgBranch, branch_id) if branch_id is not None else None
    if branch is None or not branch.is_active:
        raise HTTPException(status_code=422, detail="Choose an active branch for this class.")
    trainer_name = changes.pop("trainer", None)
    has_trainer_id = "trainer_id" in changes
    trainer_id = changes.pop("trainer_id", None)
    if has_trainer_id and trainer_id is None and trainer_name is None:
        next_trainer_id = None
    elif has_trainer_id or trainer_name is not None:
        trainer = _get_trainer(db, trainer_id, trainer_name)
        next_trainer_id = trainer.id
    else:
        next_trainer_id = item.trainer_id
    if next_trainer_id is not None:
        _require_trainer_branch(db, next_trainer_id, branch.id)

    details.branch_id = branch.id
    for api_field, detail_field in (
        ("description", "description"), ("class_type", "class_type"),
        ("difficulty_level", "difficulty_level"), ("exact_location", "exact_location"),
        ("what_to_bring", "what_to_bring"), ("class_rules", "class_rules"),
        ("cancellation_policy", "cancellation_policy"),
    ):
        if api_field in extension_changes:
            value = extension_changes[api_field]
            setattr(details, detail_field, value.strip() or None if value else None)
    if "location" in extension_changes:
        value = extension_changes["location"]
        details.exact_location = value.strip() or None if value else None
    if has_trainer_id or trainer_name is not None:
        item.trainer_id = next_trainer_id
    if "starts_at" in changes or "duration_minutes" in changes:
        start = changes.pop("starts_at", item.starts_at)
        duration = changes.pop("duration_minutes", item.duration_minutes)
        start = _naive_utc(start)
        item.starts_at = start
        item.ends_at = _duration_end(start, duration) if duration > 0 else None
    if "capacity" in changes:
        new_capacity = changes.pop("capacity")
        if _active_booking_count(db, class_id) > new_capacity:
            raise HTTPException(status_code=409, detail="Capacity cannot be lower than existing bookings.")
        item.capacity = new_capacity
    for field, value in changes.items():
        if field == "title":
            item.title = value
        elif field == "price":
            item.price = value
    _notify_class_change(db, item, old_schedule)
    db.commit()
    return _class_out(_load_class(db, class_id))


@router.delete("/api/classes/{class_id}", status_code=204)
def delete_class(class_id: int, db: DbSession, _manager: PgManagers) -> None:
    item = db.scalar(select(PgClass).where(PgClass.id == class_id).with_for_update())
    if item is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    if db.scalar(select(PgBooking.id).where(PgBooking.gym_class_id == class_id).limit(1)) is not None:
        raise HTTPException(status_code=409, detail="This class has booking history and cannot be deleted.")
    db.delete(item)
    db.commit()


@router.get("/api/admin/users", response_model=list[UserOut])
def list_users(db: DbSession, _admin: PgAdmins, search: str = Query(default="", max_length=100)) -> list[UserOut]:
    _require_table(db, "user_security")
    statement = select(PgUser).options(
        selectinload(PgUser.member_profiles),
        selectinload(PgUser.trainer_record),
        selectinload(PgUser.security),
    ).outerjoin(PgMember).outerjoin(PgTrainer, PgUser.trainer_id == PgTrainer.id)
    if search.strip():
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(
            PgUser.username.ilike(pattern), PgMember.full_name.ilike(pattern),
            PgMember.email.ilike(pattern), PgTrainer.full_name.ilike(pattern),
            PgTrainer.email.ilike(pattern),
        ))
    rows = db.scalars(statement.distinct().order_by(PgUser.id.desc()).limit(100)).unique().all()
    return [_user_out(item) for item in rows]


@router.post("/api/admin/users", response_model=UserOut, status_code=201)
def create_user(payload: AdminUserCreate, db: DbSession, _admin: PgAdmins) -> UserOut:
    trainer = None
    account_name = payload.name
    account_email = payload.email
    if payload.role == "trainer":
        trainer = db.get(PgTrainer, payload.trainer_id)
        if trainer is None:
            raise HTTPException(status_code=404, detail="Select an existing trainer record.")
        linked_user_id = db.scalar(select(PgUser.id).where(PgUser.trainer_id == trainer.id))
        if linked_user_id is not None:
            raise HTTPException(status_code=409, detail="This trainer already has an account.")
        # The Admin explicitly selects a trainer_id. The linked trainer record
        # is the source of truth for display name and login-name generation.
        account_name, account_email = trainer.full_name, trainer.email
    if payload.role == "member" and db.scalar(select(PgMember.id).where(func.lower(PgMember.email) == account_email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = PgUser(
        username=_create_unique_username(db, account_email),
        password_hash=hash_password(payload.password),
        role=payload.role,
        trainer_id=trainer.id if trainer else None,
    )
    member = None
    if payload.role == "member":
        member = PgMember(
            full_name=account_name,
            email=account_email,
            created_at=_naive_utc(datetime.now(timezone.utc)),
        )
        user.member_profiles.append(member)
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Account could not be saved; check existing constraints.") from exc
    return _user_out(user, member)


@router.patch("/api/admin/users/{user_id}", response_model=UserOut)
def change_user_role(user_id: int, payload: UserRoleUpdate, db: DbSession, admin: PgAdmins) -> UserOut:
    _require_table(db, "user_security")
    user = db.scalar(select(PgUser).options(selectinload(PgUser.member_profiles), selectinload(PgUser.security)).where(PgUser.id == user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="This account could not be found.")
    if user.id == admin.id and payload.role != "admin":
        raise HTTPException(status_code=409, detail="You cannot remove your own admin access.")
    if payload.role == "member" and not user.member_profiles:
        raise HTTPException(status_code=409, detail="A member profile is required before this account can become a member.")
    trainer = None
    if payload.role == "trainer":
        trainer = db.get(PgTrainer, payload.trainer_id)
        if trainer is None:
            raise HTTPException(status_code=404, detail="Select an existing trainer record.")
        linked_user_id = db.scalar(
            select(PgUser.id).where(PgUser.trainer_id == trainer.id, PgUser.id != user.id)
        )
        if linked_user_id is not None:
            raise HTTPException(status_code=409, detail="This trainer already has an account.")
    was_active_admin = _normal_role(user.role) == "admin" and not (user.security and user.security.deactivated_at is not None)
    if was_active_admin and payload.role != "admin" and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=409, detail="At least one active admin account must remain.")
    trainer_link_changed = user.trainer_id != (trainer.id if trainer else None)
    if payload.role != user.role or trainer_link_changed:
        _bump_session_version(db, user.id)
    user.role = payload.role
    user.trainer_id = trainer.id if trainer else None
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Trainer access could not be saved; check the trainer assignment.") from exc
    db.refresh(user)
    return _user_out(user)


def _active_admin_count(db: Session) -> int:
    _require_table(db, "user_security")
    return int(
        db.scalar(
            select(func.count(PgUser.id))
            .outerjoin(PgUserSecurity, PgUserSecurity.user_id == PgUser.id)
            .where(
                func.lower(PgUser.role) == "admin",
                or_(PgUserSecurity.user_id.is_(None), PgUserSecurity.deactivated_at.is_(None)),
            )
        )
        or 0
    )


@router.patch("/api/admin/users/{user_id}/status", response_model=UserOut)
def update_user_status(
    user_id: int,
    payload: AdminAccountStatusUpdate,
    db: DbSession,
    admin: PgAdmins,
) -> UserOut:
    _require_table(db, "user_security")
    user = db.scalar(
        select(PgUser)
        .options(selectinload(PgUser.member_profiles), selectinload(PgUser.security))
        .where(PgUser.id == user_id)
        .with_for_update()
    )
    if user is None:
        raise HTTPException(status_code=404, detail="This account could not be found.")
    if user.id == admin.id and not payload.is_active:
        raise HTTPException(status_code=409, detail="You cannot deactivate your own account.")
    currently_active = not (user.security and user.security.deactivated_at is not None)
    if currently_active and not payload.is_active and _normal_role(user.role) == "admin" and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=409, detail="At least one active admin account must remain.")
    if currently_active == payload.is_active:
        return _user_out(user)

    now = datetime.now(timezone.utc)
    table = PgUserSecurity.__table__
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    db.execute(
        insert(table)
        .values(
            user_id=user.id,
            session_version=1,
            deactivated_at=None if payload.is_active else now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[table.c.user_id],
            set_={
                "session_version": table.c.session_version + 1,
                "deactivated_at": None if payload.is_active else now,
                "updated_at": now,
            },
        )
    )
    db.commit()
    db.refresh(user)
    db.expire(user, ["security"])
    return _user_out(user)


@router.delete("/api/admin/users/{user_id}", status_code=204)
def delete_user(user_id: int, db: DbSession, admin: PgAdmins) -> None:
    user = db.get(PgUser, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="This account could not be found.")
    if user.id == admin.id:
        raise HTTPException(status_code=409, detail="You cannot delete your own account.")
    if _normal_role(user.role) == "admin" and not (user.security and user.security.deactivated_at is not None) and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=409, detail="At least one active admin account must remain.")
    member_ids = select(PgMember.id).where(PgMember.user_id == user_id)
    has_history = db.scalar(select(PgBooking.id).where(PgBooking.member_id.in_(member_ids)).limit(1))
    has_payments = db.scalar(select(PgPayment.id).where(PgPayment.member_id.in_(member_ids)).limit(1))
    if has_history or has_payments:
        raise HTTPException(status_code=409, detail="This account has booking or payment history and cannot be deleted.")
    if db.scalar(select(PgNotification.id).where(PgNotification.user_id == user_id).limit(1)):
        raise HTTPException(status_code=409, detail="This account has notification history and cannot be deleted.")
    if db.scalar(select(PgFeedback.id).where(PgFeedback.user_id == user_id).limit(1)):
        raise HTTPException(status_code=409, detail="This account has feedback history and cannot be deleted.")
    for member in db.scalars(select(PgMember).where(PgMember.user_id == user_id)).all():
        db.delete(member)
    db.delete(user)
    db.commit()


def _notify_class_change(db: Session, item: PgClass, old: tuple[Any, ...]) -> None:
    new = (item.starts_at, item.ends_at, item.trainer_id)
    if old == new:
        return
    member_ids = db.scalars(
        select(PgBooking.member_id).where(PgBooking.gym_class_id == item.id, _active_expression())
    ).all()
    for member_id in set(member_ids):
        member = db.get(PgMember, member_id)
        if member:
            _write_notification(db, member.user_id, "class_changed", item)


def _simulate_existing_booking_payment(
    payload: PaymentCreateCompat, db: Session, user: PgUser
) -> PaymentOutCompat:
    _require_tables(db, "payments", "payment_methods")
    member = _member_required(db, user)
    booking = db.scalar(
        select(PgBooking)
        .options(joinedload(PgBooking.gym_class), selectinload(PgBooking.payments))
        .where(PgBooking.id == payload.booking_id, PgBooking.member_id == member.id)
        .with_for_update(of=PgBooking)
    )
    if booking is None:
        raise HTTPException(status_code=404, detail="This booking could not be found.")
    if not booking.is_active:
        raise HTTPException(status_code=409, detail="Only an active booking can be paid.")
    price = booking.gym_class.price
    if price is None or price <= 0:
        raise HTTPException(status_code=409, detail="This class is free. No payment is needed.")
    if _table_exists(db, "membership_booking_usage") and db.get(PgMembershipBookingUsage, booking.id):
        raise HTTPException(status_code=409, detail="This booking is covered by an active membership.")
    method = _selected_payment_label(db, member.id, payload)
    existing_payments = db.scalars(
        select(PgPayment)
        .where(PgPayment.booking_id == booking.id)
        .order_by(PgPayment.id.desc())
        .with_for_update()
    ).all()
    if any(_payment_status(payment.status) == "paid" for payment in existing_payments):
        raise HTTPException(status_code=409, detail="This booking is already paid.")
    if any(payment.member_id != member.id for payment in existing_payments):
        raise HTTPException(status_code=409, detail="The payment owner does not match this booking.")
    if any(_payment_status(payment.status) == "pending" for payment in existing_payments):
        raise HTTPException(status_code=409, detail="Cancel the old pending checkout before starting a demo payment.")

    payment = _new_demo_payment(member.id, price, method, booking.id)
    payment.booking = booking
    payment.member = member
    db.add(payment)
    _write_notification(db, user.id, "payment_confirmed", booking.gym_class, payment.amount)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This booking already has a successful payment.") from exc
    db.refresh(payment)
    return _payment_out(payment)


@router.post("/api/payments", response_model=PaymentOutCompat, status_code=201)
def pay_for_booking(payload: PaymentCreateCompat, db: DbSession, user: PgCurrentUser) -> PaymentOutCompat:
    return _simulate_existing_booking_payment(payload, db, user)


@router.post("/api/payments/checkout", response_model=PaymentOutCompat, status_code=201)
def start_class_payment_checkout(
    payload: PaymentCreateCompat, db: DbSession, user: PgCurrentUser
) -> PaymentOutCompat:
    # The path is retained for frontend compatibility; this checkout is local
    # and simulated. No hosted payment provider is contacted.
    return _simulate_existing_booking_payment(payload, db, user)


@router.post("/api/me/payment-methods/setup", status_code=410)
def start_payment_method_setup(_db: DbSession, _user: PgCurrentUser) -> None:
    raise HTTPException(
        status_code=410,
        detail="External payment-provider setup is disabled. Add a Demo payment method instead.",
    )


def _save_demo_payment_method(
    payload: DemoVisaCardCreate, db: Session, user: PgUser
) -> PaymentMethodOut:
    _require_table(db, "payment_methods")
    member = _member_required(db, user)
    card_number = payload.card_number.get_secret_value()
    item = PgPaymentMethod(
        member_id=member.id,
        provider="demo",
        provider_customer_reference=None,
        provider_method_reference=f"demo-visa-{uuid4().hex}",
        brand="Visa",
        last4=card_number[-4:],
        is_active=True,
        created_at=_naive_utc(datetime.now(timezone.utc)),
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This demo payment method could not be saved.") from exc
    db.refresh(item)
    return PaymentMethodOut(
        id=item.id, provider=item.provider, brand=item.brand, last4=item.last4,
        is_active=item.is_active, created_at=_utc(item.created_at),
    )


@router.post(
    "/api/me/payment-methods",
    response_model=PaymentMethodOut,
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "required": ["card_number", "expiry"],
                        "additionalProperties": False,
                        "properties": {
                            "card_number": {"type": "string", "minLength": 16, "maxLength": 23},
                            "expiry": {"type": "string", "pattern": "^(0[1-9]|1[0-2])/[0-9]{2}$"},
                        },
                    }
                }
            },
        }
    },
)
async def add_demo_payment_method(request: Request, db: DbSession, user: PgCurrentUser) -> PaymentMethodOut:
    try:
        request_data = await request.json()
    except Exception:
        raise HTTPException(status_code=422, detail="Enter the supported Visa test card and expiry date.") from None
    if not isinstance(request_data, dict):
        raise HTTPException(status_code=422, detail="Enter the supported Visa test card and expiry date.")
    try:
        payload = DemoVisaCardCreate.model_validate(request_data)
    except ValidationError:
        # Never echo validation inputs: they may contain card details.
        raise HTTPException(status_code=422, detail="Enter the supported Visa test card and expiry date.") from None
    # Keep synchronous SQLAlchemy work off the event loop while retaining the
    # custom safe-validation response for potentially sensitive card input.
    return await run_in_threadpool(_save_demo_payment_method, payload, db, user)


@router.get("/api/me/payment-methods", response_model=list[PaymentMethodOut])
def my_payment_methods(db: DbSession, user: PgCurrentUser) -> list[PaymentMethodOut]:
    _require_table(db, "payment_methods")
    member = _member_required(db, user)
    rows = db.scalars(
        select(PgPaymentMethod).where(
            PgPaymentMethod.member_id == member.id,
            PgPaymentMethod.provider == "demo",
            PgPaymentMethod.is_active.is_(True),
        ).order_by(PgPaymentMethod.created_at.desc(), PgPaymentMethod.id.desc())
    ).all()
    return [PaymentMethodOut(
        id=item.id, provider=item.provider, brand=item.brand, last4=item.last4,
        is_active=item.is_active, created_at=_utc(item.created_at),
    ) for item in rows]


@router.delete("/api/me/payment-methods/{payment_method_id}", status_code=204)
def remove_payment_method(payment_method_id: int, db: DbSession, user: PgCurrentUser) -> None:
    _require_table(db, "payment_methods")
    member = _member_required(db, user)
    item = db.scalar(select(PgPaymentMethod).where(
        PgPaymentMethod.id == payment_method_id,
        PgPaymentMethod.member_id == member.id,
        PgPaymentMethod.provider == "demo",
        PgPaymentMethod.is_active.is_(True),
    ).with_for_update())
    if item is None:
        raise HTTPException(status_code=404, detail="This saved demo payment method could not be found.")
    item.is_active = False
    db.commit()


@router.post("/api/payments/stripe/webhook", status_code=410)
async def stripe_payment_webhook(_request: Request) -> None:
    raise HTTPException(
        status_code=410,
        detail="Stripe and external payment webhooks are disabled; payments in this project are Demo/Test only.",
    )


@router.get("/api/me/payments", response_model=list[MyBookingPaymentCompat])
def my_payments(db: DbSession, user: PgCurrentUser) -> list[MyBookingPaymentCompat]:
    member = _member_required(db, user)
    bookings = db.scalars(
        select(PgBooking)
        .options(
            joinedload(PgBooking.gym_class).joinedload(PgClass.trainer_record),
            selectinload(PgBooking.payments),
        )
        .where(PgBooking.member_id == member.id, _active_expression())
        .order_by(PgBooking.id.desc())
    ).unique().all()
    membership_booking_names: dict[int, str] = {}
    guest_pass_booking_ids: set[int] = set()
    if bookings and _table_exists(db, "guest_passes") and _column_exists(db, "guest_passes", "booking_id"):
        guest_pass_booking_ids = set(db.scalars(
            select(PgGuestPass.booking_id).where(
                PgGuestPass.booking_id.in_([item.id for item in bookings])
            )
        ).all())
    if bookings and _table_exists(db, "membership_booking_usage"):
        membership_booking_names = {
            booking_id: plan_name for booking_id, plan_name in db.execute(
                select(PgMembershipBookingUsage.booking_id, PgMembershipPlan.name)
                .join(PgMembership, PgMembership.id == PgMembershipBookingUsage.membership_id)
                .join(PgMembershipPlan, PgMembershipPlan.id == PgMembership.plan_id)
                .where(PgMembershipBookingUsage.booking_id.in_([item.id for item in bookings]))
            ).all()
        }
    results = []
    for booking in bookings:
        price = booking.gym_class.price or Decimal("0")
        payment = max(booking.payments, key=lambda row: row.id, default=None)
        membership_name = membership_booking_names.get(booking.id)
        covered_by_membership = membership_name is not None
        guest_pass_covered = booking.id in guest_pass_booking_ids
        status_value = "free" if guest_pass_covered or price <= 0 else "included" if covered_by_membership else _payment_status(payment.status) if payment else "unpaid"
        results.append(
            MyBookingPaymentCompat(
                booking_id=booking.id,
                payment_id=payment.id if payment else None,
                gym_class_id=booking.gym_class_id,
                class_title=booking.gym_class.title,
                starts_at=_utc(booking.gym_class.starts_at) or booking.gym_class.starts_at,
                # Paid/refunded receipts retain the actual transaction amount,
                # including a promo discount, even if the catalogue price changes.
                price=Decimal("0") if guest_pass_covered or covered_by_membership else (
                    payment.amount if payment and status_value in {"paid", "refunded"} else price
                ),
                payment_status=status_value,
                paid_at=_utc(payment.paid_at) if payment else None,
                booking_type="guest_pass" if guest_pass_covered else "membership" if covered_by_membership else "free" if price <= 0 else "single_session",
                membership_name=membership_name,
            )
        )
    return results


@router.get("/api/me/payment-history", response_model=list[PaymentHistoryCompat])
def my_payment_history(
    db: DbSession, user: PgCurrentUser
) -> list[PaymentHistoryCompat]:
    member = _member_required(db, user)
    rows = db.scalars(
        select(PgPayment)
        .options(
            joinedload(PgPayment.booking).joinedload(PgBooking.gym_class),
            joinedload(PgPayment.member),
        )
        .where(PgPayment.member_id == member.id)
        .order_by(
            func.coalesce(PgPayment.paid_at, PgPayment.created_at).desc().nulls_last(),
            PgPayment.id.desc(),
        )
        .limit(200)
    ).unique().all()
    class_titles, membership_names = _payment_related_titles(db, rows)
    return [
        _payment_history_out(
            item,
            class_titles.get(item.id),
            membership_names.get(item.id),
        )
        for item in rows
    ]


@router.get("/api/admin/payments", response_model=list[PaymentOutCompat])
def all_payments(db: DbSession, _admin: PgAdmins) -> list[PaymentOutCompat]:
    rows = db.scalars(
        select(PgPayment)
        .options(
            joinedload(PgPayment.booking).joinedload(PgBooking.member),
            joinedload(PgPayment.booking).joinedload(PgBooking.gym_class),
            joinedload(PgPayment.member),
        )
        .order_by(
            func.coalesce(PgPayment.created_at, PgPayment.paid_at).desc().nulls_last(),
            PgPayment.id.desc(),
        )
        .limit(200)
    ).unique().all()
    class_titles, _membership_names = _payment_related_titles(db, rows)
    return [_payment_out(item, class_titles.get(item.id)) for item in rows]


@router.get("/api/notifications/me", response_model=list[NotificationOutCompat])
def my_notifications(db: DbSession, user: PgCurrentUser) -> list[NotificationOutCompat]:
    items = db.scalars(
        select(PgNotification)
        .where(PgNotification.user_id == user.id)
        .order_by(PgNotification.created_at.desc(), PgNotification.id.desc())
        .limit(50)
    ).all()
    return [_notification_out(item) for item in items]


@router.get("/api/notifications/me/unread-count", response_model=UnreadCountCompat)
def my_unread_count(db: DbSession, user: PgCurrentUser) -> UnreadCountCompat:
    count = db.scalar(
        select(func.count(PgNotification.id)).where(
            PgNotification.user_id == user.id, PgNotification.is_read.is_(False)
        )
    )
    return UnreadCountCompat(unread=count or 0)


@router.patch("/api/notifications/me/read-all", response_model=UnreadCountCompat)
def mark_all_read(db: DbSession, user: PgCurrentUser) -> UnreadCountCompat:
    db.execute(
        update(PgNotification)
        .where(PgNotification.user_id == user.id, PgNotification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return UnreadCountCompat(unread=0)


@router.patch("/api/notifications/{notification_id}/read", response_model=NotificationOutCompat)
def mark_read(notification_id: int, db: DbSession, user: PgCurrentUser) -> NotificationOutCompat:
    item = db.get(PgNotification, notification_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="This notification could not be found.")
    item.is_read = True
    db.commit()
    db.refresh(item)
    return _notification_out(item)


@router.get("/api/admin/overview", response_model=AdminOverviewCompat)
def admin_overview(db: DbSession, _admin: PgAdmins) -> AdminOverviewCompat:
    users_by_role = {role: 0 for role in ("member", "trainer", "staff", "admin")}
    summary_rows = db.execute(union_all(
        select(
            literal("user_role").label("category"),
            PgUser.role.label("value"),
            func.count(PgUser.id).label("count"),
        ).group_by(PgUser.role),
        select(
            literal("booking_status").label("category"),
            PgBooking.status.label("value"),
            func.count(PgBooking.id).label("count"),
        ).group_by(PgBooking.status),
        select(
            literal("trainer_count").label("category"),
            literal("").label("value"),
            func.count(PgTrainer.id).label("count"),
        ),
    )).all()
    trainer_count = 0
    status_rows: list[tuple[str, int]] = []
    for category, value, count in summary_rows:
        if category == "user_role":
            users_by_role[_normal_role(value)] = int(count)
        elif category == "booking_status":
            status_rows.append((value, int(count)))
        elif category == "trainer_count":
            trainer_count = int(count)
    active_count = sum(count for value, count in status_rows if value.strip().casefold() in ACTIVE_BOOKING_VALUES)
    cancelled_count = sum(count for value, count in status_rows if value.strip().casefold() in CANCELLED_BOOKING_VALUES)
    booking_counts = (
        select(
            PgBooking.gym_class_id.label("class_id"),
            func.count(PgBooking.id).label("booked_count"),
        )
        .where(_active_expression())
        .group_by(PgBooking.gym_class_id)
        .subquery()
    )
    class_rows = db.execute(
        select(PgClass, func.coalesce(booking_counts.c.booked_count, 0))
        .outerjoin(booking_counts, booking_counts.c.class_id == PgClass.id)
        .options(joinedload(PgClass.trainer_record))
    ).all()
    rows = []
    total_capacity = 0
    total_booked = 0
    for item, raw_booked_count in class_rows:
        booked_count = int(raw_booked_count)
        total_capacity += item.capacity
        total_booked += booked_count
        rows.append(ClassOccupancyCompat(
            id=item.id,
            title=item.title,
            trainer=item.trainer,
            starts_at=_utc(item.starts_at) or item.starts_at,
            capacity=item.capacity,
            booked_count=booked_count,
            occupancy_percent=round(booked_count * 100 / item.capacity, 1) if item.capacity else 0,
        ))
    rows.sort(key=lambda row: (-row.occupancy_percent, -row.booked_count, row.starts_at))
    return AdminOverviewCompat(
        total_users=sum(users_by_role.values()),
        users_by_role=users_by_role,
        total_trainers=trainer_count,
        total_classes=len(class_rows),
        active_bookings=active_count,
        cancelled_bookings=cancelled_count,
        total_capacity=total_capacity,
        occupancy_percent=round(total_booked * 100 / total_capacity, 1) if total_capacity else 0,
        classes=rows,
    )


@router.get("/api/admin/bookings", response_model=list[AdminBookingCompat])
def admin_bookings(
    db: DbSession,
    _admin: PgAdmins,
    status: str = Query(default="", pattern="^(|booked|cancelled)$"),
) -> list[AdminBookingCompat]:
    statement = select(PgBooking).options(
        joinedload(PgBooking.member),
        joinedload(PgBooking.gym_class).joinedload(PgClass.trainer_record),
    )
    if status == "booked":
        statement = statement.where(_active_expression())
    elif status == "cancelled":
        statement = statement.where(func.lower(func.trim(PgBooking.status)).in_(CANCELLED_BOOKING_VALUES))
    rows = db.scalars(statement.order_by(PgBooking.id.desc()).limit(200)).unique().all()
    return [
        AdminBookingCompat(
            id=item.id,
            status=_booking_status(item.status),
            created_at=None,
            member_name=item.member.full_name,
            member_email=item.member.email,
            class_title=item.gym_class.title,
            class_starts_at=_utc(item.gym_class.starts_at) or item.gym_class.starts_at,
            trainer=item.gym_class.trainer,
        )
        for item in rows
    ]
