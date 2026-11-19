"""API adapter for the existing PostgreSQL schema.

This router keeps the current endpoint paths and JSON shapes while querying
the existing users/members/classes tables. It is mounted only when the
configured SQLAlchemy dialect is PostgreSQL. No schema is created here.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy import inspect
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.auth import DbSession, read_token
from app.postgres_models import (
    PgBooking,
    PgClass,
    PgFeedback,
    PgMember,
    PgNotification,
    PgPayment,
    PgRevokedToken,
    PgTrainer,
    PgUser,
    PgUserSecurity,
)
from app.schemas import (
    AdminUserCreate,
    BookingOut,
    ClassCreate,
    ClassUpdate,
    AccountDeactivateInput,
    FeedbackCreate,
    FeedbackOut,
    GymClassOut,
    LoginInput,
    ProfileUpdate,
    PasswordChangeInput,
    RoleName,
    TokenOut,
    TrainerCreate,
    TrainerOut,
    TrainerUpdate,
    UserCreate,
    UserOut,
    UserRoleUpdate,
)
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(tags=["PostgreSQL compatibility"])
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


class PaymentCreateCompat(BaseModel):
    booking_id: int
    method: str = "card"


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


class MyBookingPaymentCompat(BaseModel):
    booking_id: int
    gym_class_id: int
    class_title: str
    starts_at: datetime
    price: Decimal
    payment_status: str
    paid_at: datetime | None = None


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
    return inspect(db.get_bind()).has_table(table_name, schema=schema)


def _require_table(db: Session, table_name: str) -> None:
    if not _table_exists(db, table_name):
        raise HTTPException(
            status_code=503,
            detail="This feature is unavailable until its approved additive database migration is applied.",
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


def _user_out(user: PgUser, member: PgMember | None = None) -> UserOut:
    profile = member or (user.member_profiles[0] if user.member_profiles else None)
    return UserOut(
        id=user.id,
        username=user.username,
        name=profile.full_name if profile else user.username,
        email=profile.email if profile else "",
        role=_normal_role(user.role),
        created_at=_utc(profile.created_at) if profile else None,
    )


def _class_out(item: PgClass) -> GymClassOut:
    start = _utc(item.starts_at) or item.starts_at
    return GymClassOut(
        id=item.id,
        title=item.title,
        description=item.description,
        trainer=item.trainer,
        trainer_id=item.trainer_id,
        starts_at=start,
        ends_at=_utc(item.ends_at),
        duration_minutes=item.duration_minutes,
        capacity=item.capacity,
        booked_count=item.booked_count,
        remaining_capacity=item.remaining_capacity,
        location=item.location,
        price=item.price,
    )


def _booking_out(item: PgBooking) -> BookingOut:
    return BookingOut(
        id=item.id,
        status=_booking_status(item.status),
        created_at=None,
        gym_class=_class_out(item.gym_class),
    )


def _trainer_out(item: PgTrainer) -> TrainerOut:
    return TrainerOut(
        id=item.id,
        full_name=item.full_name,
        specialization=item.specialization,
        experience=item.experience or 0,
        description=None,
        email=item.email,
        phone=item.phone,
        created_at=_utc(item.created_at),
    )


def _payment_out(item: PgPayment) -> PaymentOutCompat:
    if item.booking is not None and item.booking.member_id != item.member_id:
        raise HTTPException(status_code=409, detail="The payment and booking member do not match.")
    return PaymentOutCompat(
        id=item.id,
        booking_id=item.booking_id,
        member_name=item.member.full_name,
        member_email=item.member.email,
        class_title=(item.booking.gym_class.title if item.booking and item.booking.gym_class else None),
        amount=item.amount,
        currency=item.currency,
        method=item.method,
        status=_payment_status(item.status),
        created_at=_utc(item.created_at),
        paid_at=_utc(item.paid_at),
    )


def _payment_history_out(item: PgPayment) -> PaymentHistoryCompat:
    if item.booking is not None and item.booking.member_id != item.member_id:
        raise HTTPException(status_code=409, detail="The payment and booking member do not match.")
    return PaymentHistoryCompat(
        id=item.id,
        booking_id=item.booking_id,
        class_title=item.booking.gym_class.title if item.booking and item.booking.gym_class else None,
        payment_date=_utc(item.paid_at or item.created_at),
        amount=item.amount,
        currency=item.currency,
        method=item.method,
        status=_payment_status(item.status),
    )


def _canonical_notification_kind(value: str | None) -> str:
    if not value:
        return "other"
    normalized = re.sub(r"[^a-z]+", "_", value.casefold()).strip("_")
    aliases = {
        "booking": "booking_confirmed",
        "booked": "booking_confirmed",
        "booking_created": "booking_confirmed",
        "booking_confirmed": "booking_confirmed",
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
    member = _member_for_user(db, user.id)
    if member is None:
        raise HTTPException(status_code=403, detail="This action is available to member accounts with a member profile.")
    return member


@router.post("/api/auth/register", response_model=TokenOut, status_code=201)
def register(payload: UserCreate, db: DbSession) -> TokenOut:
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
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email or username already exists.") from exc
    db.refresh(user)
    token, _jti, _expires = create_access_token(user.id)
    return TokenOut(access_token=token, user=_user_out(user, member))


@router.post("/api/auth/login", response_model=TokenOut)
def login(payload: LoginInput, db: DbSession) -> TokenOut:
    identifier = payload.email.strip()
    member = db.scalar(
        select(PgMember)
        .options(joinedload(PgMember.user).selectinload(PgUser.member_profiles))
        .where(func.lower(PgMember.email) == identifier.casefold())
        .limit(1)
    )
    user = member.user if member else db.scalar(
        select(PgUser)
        .options(selectinload(PgUser.member_profiles))
        .where(func.lower(PgUser.username) == identifier.casefold())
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
    return TokenOut(access_token=token, user=_user_out(user, member))


@router.get("/api/auth/me", response_model=UserOut)
def get_me(user: PgCurrentUser) -> UserOut:
    return _user_out(user)


@router.patch("/api/auth/me", response_model=UserOut)
def update_my_profile(payload: ProfileUpdate, db: DbSession, user: PgCurrentUser) -> UserOut:
    member = _member_required(db, user)
    duplicate = db.scalar(
        select(PgMember.id).where(
            func.lower(PgMember.email) == payload.email,
            PgMember.id != member.id,
        )
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    member.full_name = payload.name
    member.email = payload.email
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    db.refresh(member)
    return _user_out(user, member)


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


@router.post("/api/auth/logout", status_code=204)
def logout(payload: Annotated[dict, Depends(read_token)], db: DbSession) -> None:
    token_id = payload.get("jti")
    expires = payload.get("exp")
    if token_id and expires and not db.get(PgRevokedToken, token_id):
        db.add(PgRevokedToken(jti=token_id, expires_at=datetime.fromtimestamp(expires, tz=timezone.utc)))
        db.commit()


@router.get("/api/classes", response_model=list[GymClassOut])
def list_classes(
    db: DbSession,
    search: str = Query(default="", max_length=100),
    starts_on: date | None = None,
    trainer_id: int | None = Query(default=None, ge=1),
    sort: Literal["asc", "desc"] = "asc",
) -> list[GymClassOut]:
    statement = select(PgClass).options(
        joinedload(PgClass.trainer_record), selectinload(PgClass.bookings)
    )
    cleaned = search.strip()
    if cleaned:
        pattern = f"%{cleaned}%"
        statement = statement.outerjoin(PgClass.trainer_record).where(
            or_(PgClass.title.ilike(pattern), PgTrainer.full_name.ilike(pattern))
        )
    if starts_on is not None:
        statement = statement.where(func.date(PgClass.starts_at) == starts_on)
    if trainer_id is not None:
        statement = statement.where(PgClass.trainer_id == trainer_id)
    start_order = PgClass.starts_at.desc() if sort == "desc" else PgClass.starts_at.asc()
    classes = db.scalars(statement.order_by(start_order, PgClass.id)).unique().all()
    return [_class_out(item) for item in classes]


@router.get("/api/search")
def search_all(
    db: DbSession,
    user: PgCurrentUser,
    q: str = Query(min_length=1, max_length=100),
) -> dict[str, list[dict[str, Any]]]:
    pattern = f"%{q.strip()}%"
    class_rows = db.scalars(
        select(PgClass)
        .options(joinedload(PgClass.trainer_record), selectinload(PgClass.bookings))
        .outerjoin(PgClass.trainer_record)
        .where(or_(PgClass.title.ilike(pattern), PgTrainer.full_name.ilike(pattern)))
        .order_by(PgClass.starts_at)
        .limit(20)
    ).unique().all()
    classes = [_class_out(item).model_dump(mode="json") for item in class_rows]
    trainers: list[dict[str, Any]] = []
    members: list[dict[str, Any]] = []
    if _normal_role(user.role) in {"staff", "admin"}:
        trainer_rows = db.scalars(
            select(PgTrainer)
            .where(or_(PgTrainer.full_name.ilike(pattern), PgTrainer.specialization.ilike(pattern)))
            .order_by(PgTrainer.full_name)
            .limit(20)
        ).all()
        trainers = [_trainer_out(item).model_dump(mode="json") for item in trainer_rows]
        member_rows = db.scalars(
            select(PgMember)
            .options(joinedload(PgMember.user))
            .where(or_(PgMember.full_name.ilike(pattern), PgMember.email.ilike(pattern)))
            .order_by(PgMember.full_name)
            .limit(20)
        ).all()
        members = [_user_out(item.user, item).model_dump(mode="json") for item in member_rows]
    return {"classes": classes, "trainers": trainers, "members": members}


def _load_class(db: Session, class_id: int, *, lock: bool = False) -> PgClass | None:
    statement = select(PgClass).options(
        joinedload(PgClass.trainer_record), selectinload(PgClass.bookings)
    ).where(PgClass.id == class_id)
    if lock:
        # The trainer is loaded with an outer join. Restricting the lock to
        # the class row avoids PostgreSQL's FOR UPDATE/nullable-side error.
        statement = statement.with_for_update(of=PgClass)
    return db.scalar(statement)


@router.get("/api/classes/{class_id}", response_model=GymClassOut)
def get_class_details(class_id: int, db: DbSession) -> GymClassOut:
    item = _load_class(db, class_id)
    if item is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    return _class_out(item)


def _active_booking_count(db: Session, class_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(PgBooking.id)).where(
                PgBooking.gym_class_id == class_id, _active_expression()
            )
        )
        or 0
    )


@router.post("/api/classes/{class_id}/book", response_model=BookingOut, status_code=201)
def book_class(class_id: int, db: DbSession, user: PgCurrentUser) -> BookingOut:
    member = _member_required(db, user)
    gym_class = _load_class(db, class_id, lock=True)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")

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
    if prior is None:
        booking = PgBooking(member_id=member.id, gym_class_id=class_id, status="confirmed")
        db.add(booking)
    else:
        prior.status = "confirmed"
        booking = prior
    _write_notification(db, user.id, "booking_confirmed", gym_class)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already booked this class.") from exc
    db.refresh(booking)
    booking.gym_class = _load_class(db, class_id)
    return _booking_out(booking)


def _refund_booking_payments(db: Session, booking_id: int) -> None:
    rows = db.scalars(
        select(PgPayment).where(PgPayment.booking_id == booking_id).with_for_update()
    ).all()
    for payment in rows:
        if payment.status.strip().casefold() in PAID_VALUES:
            payment.status = "refunded"
            # Keep payment_date as the original payment date; no refund timestamp exists.


@router.delete("/api/classes/{class_id}/booking", status_code=204)
def cancel_booking(class_id: int, db: DbSession, user: PgCurrentUser) -> None:
    member = _member_required(db, user)
    gym_class = _load_class(db, class_id, lock=True)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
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
    _refund_booking_payments(db, booking.id)
    _write_notification(db, user.id, "booking_cancelled", gym_class)
    db.commit()


@router.get("/api/me/bookings", response_model=list[BookingOut])
def my_bookings(db: DbSession, user: PgCurrentUser) -> list[BookingOut]:
    member = _member_required(db, user)
    rows = db.scalars(
        select(PgBooking)
        .options(
            joinedload(PgBooking.gym_class).joinedload(PgClass.trainer_record),
            joinedload(PgBooking.gym_class).selectinload(PgClass.bookings),
        )
        .where(PgBooking.member_id == member.id, _active_expression())
        .order_by(PgBooking.id.desc())
    ).unique().all()
    return [_booking_out(item) for item in rows]


@router.get("/api/trainers", response_model=list[TrainerOut])
def list_trainers(db: DbSession, search: str = Query(default="", max_length=100)) -> list[TrainerOut]:
    statement = select(PgTrainer)
    if search.strip():
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(PgTrainer.full_name.ilike(pattern), PgTrainer.specialization.ilike(pattern)))
    return [_trainer_out(item) for item in db.scalars(statement.order_by(PgTrainer.full_name, PgTrainer.id)).all()]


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


@router.post("/api/classes", response_model=GymClassOut, status_code=201)
def create_class(payload: ClassCreate, db: DbSession, _manager: PgManagers) -> GymClassOut:
    _require_class_extension_fields(payload.description, payload.location)
    trainer = _get_trainer(db, payload.trainer_id, payload.trainer)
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
    db.commit()
    loaded = _load_class(db, item.id)
    return _class_out(loaded)


@router.patch("/api/classes/{class_id}", response_model=GymClassOut)
def update_class(class_id: int, payload: ClassUpdate, db: DbSession, _manager: PgManagers) -> GymClassOut:
    item = _load_class(db, class_id, lock=True)
    if item is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    changes = payload.model_dump(exclude_unset=True)
    old_schedule = (item.starts_at, item.ends_at, item.trainer_id)
    description = changes.pop("description", "")
    location = changes.pop("location", "")
    _require_class_extension_fields(description or "", location or "")
    trainer_name = changes.pop("trainer", None)
    has_trainer_id = "trainer_id" in changes
    trainer_id = changes.pop("trainer_id", None)
    if has_trainer_id and trainer_id is None and trainer_name is None:
        item.trainer_id = None
    elif has_trainer_id or trainer_name is not None:
        trainer = _get_trainer(db, trainer_id, trainer_name)
        item.trainer_id = trainer.id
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
    statement = select(PgUser).options(selectinload(PgUser.member_profiles)).outerjoin(PgMember)
    if search.strip():
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(PgUser.username.ilike(pattern), PgMember.full_name.ilike(pattern), PgMember.email.ilike(pattern)))
    rows = db.scalars(statement.distinct().order_by(PgUser.id.desc()).limit(100)).unique().all()
    return [_user_out(item) for item in rows]


@router.post("/api/admin/users", response_model=UserOut, status_code=201)
def create_user(payload: AdminUserCreate, db: DbSession, _admin: PgAdmins) -> UserOut:
    if payload.role == "member" and db.scalar(select(PgMember.id).where(func.lower(PgMember.email) == payload.email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = PgUser(
        username=_create_unique_username(db, payload.email),
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    member = None
    if payload.role == "member":
        member = PgMember(
            full_name=payload.name,
            email=payload.email,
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
    user = db.scalar(select(PgUser).options(selectinload(PgUser.member_profiles)).where(PgUser.id == user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="This account could not be found.")
    if user.id == admin.id and payload.role != "admin":
        raise HTTPException(status_code=409, detail="You cannot remove your own admin access.")
    if payload.role == "member" and not user.member_profiles:
        raise HTTPException(status_code=409, detail="A member profile is required before this account can become a member.")
    user.role = payload.role
    db.commit()
    return _user_out(user)


@router.delete("/api/admin/users/{user_id}", status_code=204)
def delete_user(user_id: int, db: DbSession, admin: PgAdmins) -> None:
    user = db.get(PgUser, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="This account could not be found.")
    if user.id == admin.id:
        raise HTTPException(status_code=409, detail="You cannot delete your own account.")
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


@router.post("/api/payments", response_model=PaymentOutCompat, status_code=201)
def pay_for_booking(payload: PaymentCreateCompat, db: DbSession, user: PgCurrentUser) -> PaymentOutCompat:
    if payload.method not in {"card", "kaspi", "cash"}:
        raise HTTPException(status_code=422, detail="Choose a supported payment method.")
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
    existing_payments = db.scalars(
        select(PgPayment)
        .where(PgPayment.booking_id == booking.id)
        .order_by(PgPayment.id.desc())
        .with_for_update()
    ).all()
    if any(payment.status.strip().casefold() in PAID_VALUES for payment in existing_payments):
        raise HTTPException(status_code=409, detail="This booking is already paid.")
    if any(payment.member_id != member.id for payment in existing_payments):
        db.rollback()
        raise HTTPException(status_code=409, detail="The payment owner does not match this booking.")
    if any(payment.status.strip().casefold() in {"pending", "processing"} for payment in existing_payments):
        raise HTTPException(status_code=409, detail="This booking already has a pending payment.")
    now = _naive_utc(datetime.now(timezone.utc))
    # Keep failed/refunded attempts as history and add a fresh attempt. The
    # booking-row lock above serializes retries and prevents duplicate paid rows.
    payment = PgPayment(
        member_id=member.id,
        booking_id=booking.id,
        amount=price,
        currency="KZT",
        method=payload.method,
        status="paid",
        transaction_reference=f"gym-demo-{uuid4().hex}",
        paid_at=now,
        created_at=now,
    )
    db.add(payment)
    _write_notification(db, user.id, "payment_confirmed", booking.gym_class, price)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This booking is already paid.") from exc
    item = db.scalar(
        select(PgPayment)
        .options(
            joinedload(PgPayment.booking).joinedload(PgBooking.member),
            joinedload(PgPayment.booking).joinedload(PgBooking.gym_class),
            joinedload(PgPayment.member),
        )
        .where(PgPayment.id == payment.id)
    )
    return _payment_out(item)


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
    results = []
    for booking in bookings:
        price = booking.gym_class.price or Decimal("0")
        payment = max(booking.payments, key=lambda row: row.id, default=None)
        status_value = "free" if price <= 0 else _payment_status(payment.status) if payment else "unpaid"
        results.append(
            MyBookingPaymentCompat(
                booking_id=booking.id,
                gym_class_id=booking.gym_class_id,
                class_title=booking.gym_class.title,
                starts_at=_utc(booking.gym_class.starts_at) or booking.gym_class.starts_at,
                price=price,
                payment_status=status_value,
                paid_at=_utc(payment.paid_at) if payment else None,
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
    return [_payment_history_out(item) for item in rows]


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
    return [_payment_out(item) for item in rows]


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
    user_rows = db.execute(select(PgUser.role, func.count(PgUser.id)).group_by(PgUser.role)).all()
    users_by_role = {role: 0 for role in ("member", "staff", "admin")}
    for role, count in user_rows:
        users_by_role[_normal_role(role)] = count
    status_rows = db.execute(select(PgBooking.status, func.count(PgBooking.id)).group_by(PgBooking.status)).all()
    active_count = sum(count for value, count in status_rows if value.strip().casefold() in ACTIVE_BOOKING_VALUES)
    cancelled_count = sum(count for value, count in status_rows if value.strip().casefold() in CANCELLED_BOOKING_VALUES)
    classes = db.scalars(
        select(PgClass).options(joinedload(PgClass.trainer_record), selectinload(PgClass.bookings))
    ).unique().all()
    rows = [
        ClassOccupancyCompat(
            id=item.id,
            title=item.title,
            trainer=item.trainer,
            starts_at=_utc(item.starts_at) or item.starts_at,
            capacity=item.capacity,
            booked_count=item.booked_count,
            occupancy_percent=round(item.booked_count * 100 / item.capacity, 1) if item.capacity else 0,
        )
        for item in classes
    ]
    rows.sort(key=lambda row: (-row.occupancy_percent, -row.booked_count, row.starts_at))
    total_capacity = sum(item.capacity for item in classes)
    total_booked = sum(item.booked_count for item in classes)
    return AdminOverviewCompat(
        total_users=sum(users_by_role.values()),
        users_by_role=users_by_role,
        total_trainers=db.scalar(select(func.count(PgTrainer.id))) or 0,
        total_classes=len(classes),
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
        joinedload(PgBooking.gym_class).selectinload(PgClass.bookings),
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
