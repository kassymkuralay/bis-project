from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import case, delete, or_, select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app import models
from app.admin_overview import router as admin_overview_router
from app.payments import refund_booking_payment, router as payments_router
from app.notifications import notify, notify_class_change, router as notifications_router
from app.support import build_support_router
from app.auth import CurrentUser, DbSession, get_current_user, read_token, require_roles
from app.config import CORS_ORIGINS
from app.database import Base, engine
from app.models import Booking, GymClass, RevokedToken, Trainer, User
from app.schemas import (
    AdminUserCreate,
    BookingOut,
    ClassCreate,
    ClassUpdate,
    GymClassOut,
    LoginInput,
    ProfileUpdate,
    TokenOut,
    TrainerCreate,
    TrainerOut,
    TrainerUpdate,
    UserCreate,
    UserOut,
    UserRoleUpdate,
)
from app.security import create_access_token, hash_password, verify_password


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Preserve the local SQLite development workflow by creating only missing
    # tables. PostgreSQL never runs create_all; use reviewed migrations there.
    if engine.dialect.name == "sqlite":
        Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="Gym Booking System API",
    description="Class schedules, member bookings, and role-based gym management.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.exception_handler(OperationalError)
def database_operational_error_handler(_request: Request, _exc: OperationalError) -> JSONResponse:
    """Return a safe retryable response when PostgreSQL drops a connection."""
    return JSONResponse(
        status_code=503,
        content={"detail": "The database connection is temporarily unavailable. Please retry."},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
legacy_router = APIRouter()


def issue_token(user: User) -> TokenOut:
    token, _token_id, _expires_at = create_access_token(user.id)
    return TokenOut(access_token=token, user=user)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/health/ready")
def database_readiness_check(db: DbSession) -> dict[str, str]:
    """Return ready only when the configured database accepts a simple query."""
    try:
        # Bound the readiness query itself; the Render liveness probe uses
        # /api/health and therefore does not wait on database availability.
        if engine.dialect.name == "postgresql":
            # set_config(..., true) applies only for the current transaction,
            # and combines the timeout and readiness probe in one round trip.
            db.execute(text("SELECT set_config('statement_timeout', '1000ms', true)"))
        else:
            db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        db.rollback()
        # Keep connection details and credentials out of public health output.
        raise HTTPException(status_code=503, detail="Database is unavailable.") from exc
    return {"status": "ready", "database": "ready"}


@legacy_router.post("/api/auth/register", response_model=TokenOut, status_code=201)
def register(payload: UserCreate, db: DbSession) -> TokenOut:
    if db.scalar(select(User).where(User.email == payload.email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(
        name=payload.name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role="member",
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    db.refresh(user)
    return issue_token(user)


@legacy_router.post("/api/auth/login", response_model=TokenOut)
def login(payload: LoginInput, db: DbSession) -> TokenOut:
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    return issue_token(user)


@legacy_router.get("/api/auth/me", response_model=UserOut)
def get_me(user: CurrentUser) -> User:
    return user


@legacy_router.patch("/api/auth/me", response_model=UserOut)
def update_my_profile(payload: ProfileUpdate, db: DbSession, user: CurrentUser) -> User:
    duplicate = db.scalar(
        select(User.id).where(User.email == payload.email, User.id != user.id)
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user.name = payload.name
    user.email = payload.email
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="An account with this email already exists."
        ) from exc
    db.refresh(user)
    return user


@legacy_router.post("/api/auth/logout", status_code=204)
def logout(payload: Annotated[dict, Depends(read_token)], db: DbSession) -> None:
    token_id = payload.get("jti")
    expires = payload.get("exp")
    if token_id and expires and not db.get(RevokedToken, token_id):
        db.add(
            RevokedToken(
                jti=token_id,
                expires_at=datetime.fromtimestamp(expires, tz=timezone.utc),
            )
        )
        db.commit()
    return None


@legacy_router.get("/api/classes", response_model=list[GymClassOut])
def list_classes(
    db: DbSession,
    search: str = Query(default="", max_length=100),
) -> list[GymClass]:
    # Schedule search covers class titles and trainer names. No account is
    # needed to browse the public schedule.
    statement = select(GymClass)
    cleaned = search.strip()
    if cleaned:
        pattern = f"%{cleaned}%"
        statement = statement.where(
            or_(GymClass.title.ilike(pattern), GymClass.trainer.ilike(pattern))
        )
    return list(db.scalars(statement.order_by(GymClass.starts_at, GymClass.id)).all())


@legacy_router.get("/api/search")
def search_all(
    db: DbSession,
    user: CurrentUser,
    q: str = Query(min_length=1, max_length=100),
) -> dict:
    phrase = f"%{q.strip()}%"
    classes = db.scalars(
        select(GymClass)
        .where(or_(GymClass.title.ilike(phrase), GymClass.trainer.ilike(phrase)))
        .order_by(GymClass.starts_at)
        .limit(20)
    ).all()
    members: list[User] = []
    if user.role in ("staff", "admin"):
        members = list(
            db.scalars(
                select(User)
                .where(or_(User.name.ilike(phrase), User.email.ilike(phrase)))
                .order_by(User.name)
                .limit(20)
            ).all()
        )
    return {
        "classes": [GymClassOut.model_validate(item).model_dump(mode="json") for item in classes],
        "members": [UserOut.model_validate(item).model_dump(mode="json") for item in members],
    }


@legacy_router.post("/api/classes/{class_id}/book", response_model=BookingOut, status_code=201)
def book_class(class_id: int, db: DbSession, user: CurrentUser) -> Booking:
    gym_class = db.get(GymClass, class_id)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")

    existing = db.scalar(
        select(Booking).where(
            Booking.user_id == user.id, Booking.gym_class_id == class_id
        )
    )
    if existing is not None and existing.status == "booked":
        raise HTTPException(status_code=409, detail="You already booked this class.")

    # This conditional update is atomic in PostgreSQL and SQLite. Concurrent
    # requests cannot reserve the same final place beyond the class capacity.
    reserved = db.execute(
        update(GymClass)
        .where(GymClass.id == class_id, GymClass.booked_count < GymClass.capacity)
        .values(booked_count=GymClass.booked_count + 1)
    )
    if reserved.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="This class is full.")

    if existing is None:
        booking = Booking(user_id=user.id, gym_class_id=class_id, status="booked")
        db.add(booking)
    else:
        reactivated = db.execute(
            update(Booking)
            .where(Booking.id == existing.id, Booking.status == "cancelled")
            .values(status="booked", created_at=datetime.now(timezone.utc))
        )
        if reactivated.rowcount != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="You already booked this class.")
        booking = existing

    notify(db, user.id, "booking_confirmed", gym_class)  # Notification (Week 12)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already booked this class.") from exc
    return db.scalar(
        select(Booking)
        .options(joinedload(Booking.gym_class))
        .where(Booking.id == booking.id)
    )


@legacy_router.delete("/api/classes/{class_id}/booking", status_code=204)
def cancel_booking(class_id: int, db: DbSession, user: CurrentUser) -> None:
    booking = db.scalar(
        select(Booking).where(
            Booking.user_id == user.id,
            Booking.gym_class_id == class_id,
            Booking.status == "booked",
        )
    )
    if booking is None:
        raise HTTPException(status_code=404, detail="There is no active booking to cancel.")
    changed = db.execute(
        update(Booking)
        .where(Booking.id == booking.id, Booking.status == "booked")
        .values(status="cancelled")
    )
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=404, detail="There is no active booking to cancel.")
    db.execute(
        update(GymClass)
        .where(GymClass.id == class_id)
        .values(
            booked_count=case(
                (GymClass.booked_count > 0, GymClass.booked_count - 1),
                else_=0,
            )
        )
    )
    refund_booking_payment(db, booking.id)  # Payment (Week 11): paid -> refunded
    notify(db, user.id, "booking_cancelled", db.get(GymClass, class_id))  # Notification (Week 12)
    db.commit()
    return None


@legacy_router.get("/api/me/bookings", response_model=list[BookingOut])
def my_bookings(db: DbSession, user: CurrentUser) -> list[Booking]:
    statement = (
        select(Booking)
        .options(joinedload(Booking.gym_class))
        .where(Booking.user_id == user.id, Booking.status == "booked")
        .order_by(Booking.created_at.desc())
    )
    return list(db.scalars(statement).all())


ClassManagers = Annotated[User, Depends(require_roles("staff", "admin"))]
Admins = Annotated[User, Depends(require_roles("admin"))]


@legacy_router.get("/api/trainers", response_model=list[TrainerOut])
def list_trainers(
    db: DbSession,
    search: str = Query(default="", max_length=100),
) -> list[Trainer]:
    statement = select(Trainer)
    cleaned = search.strip()
    if cleaned:
        pattern = f"%{cleaned}%"
        statement = statement.where(
            or_(Trainer.full_name.ilike(pattern), Trainer.specialization.ilike(pattern))
        )
    return list(db.scalars(statement.order_by(Trainer.full_name, Trainer.id)).all())


@legacy_router.post("/api/trainers", response_model=TrainerOut, status_code=201)
def create_trainer(
    payload: TrainerCreate, db: DbSession, _manager: ClassManagers
) -> Trainer:
    if db.scalar(select(Trainer.id).where(Trainer.full_name == payload.full_name)):
        raise HTTPException(status_code=409, detail="A trainer with this name already exists.")
    trainer = Trainer(**payload.model_dump(exclude={"email", "phone"}))
    db.add(trainer)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A trainer with this name already exists."
        ) from exc
    db.refresh(trainer)
    return trainer


@legacy_router.patch("/api/trainers/{trainer_id}", response_model=TrainerOut)
def update_trainer(
    trainer_id: int,
    payload: TrainerUpdate,
    db: DbSession,
    _manager: ClassManagers,
) -> Trainer:
    trainer = db.get(Trainer, trainer_id)
    if trainer is None:
        raise HTTPException(status_code=404, detail="This trainer could not be found.")

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Provide at least one trainer field to update.")
    if {"email", "phone"} & changes.keys():
        raise HTTPException(status_code=422, detail="Trainer contact fields are unavailable in the SQLite schema.")
    if any(changes.get(field) is None for field in ("full_name", "specialization", "experience") if field in changes):
        raise HTTPException(status_code=422, detail="Trainer fields cannot be empty.")

    updated_name = changes.get("full_name")
    if updated_name is not None and db.scalar(
        select(Trainer.id).where(
            Trainer.full_name == updated_name,
            Trainer.id != trainer_id,
        )
    ):
        raise HTTPException(status_code=409, detail="A trainer with this name already exists.")

    old_name = trainer.full_name
    for field, value in changes.items():
        setattr(trainer, field, value)
    if updated_name is not None and updated_name != old_name:
        db.execute(
            update(GymClass)
            .where(GymClass.trainer_id == trainer_id)
            .values(trainer=updated_name)
        )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A trainer with this name already exists."
        ) from exc
    db.refresh(trainer)
    return trainer


@legacy_router.delete("/api/trainers/{trainer_id}", status_code=204)
def delete_trainer(
    trainer_id: int, db: DbSession, _manager: ClassManagers
) -> None:
    trainer = db.get(Trainer, trainer_id)
    if trainer is None:
        raise HTTPException(status_code=404, detail="This trainer could not be found.")
    assigned_class = db.scalar(
        select(GymClass.id).where(GymClass.trainer_id == trainer_id).limit(1)
    )
    if assigned_class is not None:
        raise HTTPException(
            status_code=409,
            detail="This trainer is assigned to one or more classes. Reassign them before deleting.",
        )
    db.delete(trainer)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This trainer is assigned to one or more classes. Reassign them before deleting.",
        ) from exc
    return None


@legacy_router.post("/api/classes", response_model=GymClassOut, status_code=201)
def create_class(payload: ClassCreate, db: DbSession, _manager: ClassManagers) -> GymClass:
    values = payload.model_dump()
    expansion_fields = (
        "branch_id", "class_type", "difficulty_level", "exact_location",
        "what_to_bring", "class_rules", "cancellation_policy",
    )
    if any(values.get(field) not in (None, "") for field in expansion_fields):
        raise HTTPException(
            status_code=409,
            detail="Branch and expanded class details require the PostgreSQL additive migration.",
        )
    for field in expansion_fields:
        values.pop(field, None)
    trainer_id = values.pop("trainer_id")
    trainer_name = values.get("trainer")
    if trainer_id is not None:
        trainer_record = db.get(Trainer, trainer_id)
        if trainer_record is None:
            raise HTTPException(status_code=404, detail="This trainer could not be found.")
        if trainer_name is not None and trainer_name != trainer_record.full_name:
            raise HTTPException(
                status_code=422,
                detail="The trainer name must match the selected trainer.",
            )
        values["trainer"] = trainer_record.full_name
    gym_class = GymClass(**values, trainer_id=trainer_id)
    db.add(gym_class)
    db.commit()
    db.refresh(gym_class)
    return gym_class


@legacy_router.patch("/api/classes/{class_id}", response_model=GymClassOut)
def update_class(
    class_id: int, payload: ClassUpdate, db: DbSession, _manager: ClassManagers
) -> GymClass:
    gym_class = db.get(GymClass, class_id)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    changes = payload.model_dump(exclude_unset=True)
    expansion_fields = (
        "branch_id", "class_type", "difficulty_level", "exact_location",
        "what_to_bring", "class_rules", "cancellation_policy",
    )
    if any(changes.get(field) not in (None, "") for field in expansion_fields):
        raise HTTPException(
            status_code=409,
            detail="Branch and expanded class details require the PostgreSQL additive migration.",
        )
    for field in expansion_fields:
        changes.pop(field, None)
    if any(value is None for field, value in changes.items() if field != "trainer_id"):
        raise HTTPException(status_code=422, detail="Class fields cannot be empty.")
    if "trainer_id" in changes:
        new_trainer_id = changes.pop("trainer_id")
        if new_trainer_id is None:
            gym_class.trainer_id = None
        else:
            trainer_record = db.get(Trainer, new_trainer_id)
            if trainer_record is None:
                raise HTTPException(status_code=404, detail="This trainer could not be found.")
            if "trainer" in changes and changes["trainer"] != trainer_record.full_name:
                raise HTTPException(
                    status_code=422,
                    detail="The trainer name must match the selected trainer.",
                )
            changes["trainer"] = trainer_record.full_name
            gym_class.trainer_id = new_trainer_id
    elif "trainer" in changes:
        # Legacy clients still submit the trainer name directly. Keep that
        # behavior and detach any structured trainer assignment.
        gym_class.trainer_id = None
    if "capacity" in changes:
        new_capacity = changes.pop("capacity")
        capacity_update = db.execute(
            update(GymClass)
            .where(
                GymClass.id == class_id,
                GymClass.booked_count <= new_capacity,
            )
            .values(capacity=new_capacity)
        )
        if capacity_update.rowcount != 1:
            db.rollback()
            still_exists = db.scalar(
                select(GymClass.id).where(GymClass.id == class_id)
            )
            if still_exists is None:
                raise HTTPException(status_code=404, detail="This class could not be found.")
            raise HTTPException(
                status_code=409, detail="Capacity cannot be lower than existing bookings."
            )
        db.refresh(gym_class)
    notify_class_change(db, gym_class, changes)  # Notification (Week 12)
    for field, value in changes.items():
        setattr(gym_class, field, value)
    db.commit()
    db.refresh(gym_class)
    return gym_class


@legacy_router.delete("/api/classes/{class_id}", status_code=204)
def delete_class(class_id: int, db: DbSession, _manager: ClassManagers) -> None:
    gym_class = db.get(GymClass, class_id)
    if gym_class is None:
        raise HTTPException(status_code=404, detail="This class could not be found.")
    deleted = db.execute(
        delete(GymClass).where(
            GymClass.id == class_id,
            GymClass.booked_count == 0,
        )
    )
    if deleted.rowcount != 1:
        db.rollback()
        still_exists = db.scalar(select(GymClass.id).where(GymClass.id == class_id))
        if still_exists is None:
            raise HTTPException(status_code=404, detail="This class could not be found.")
        raise HTTPException(
            status_code=409, detail="Cancel active bookings before deleting this class."
        )
    db.commit()
    return None


@legacy_router.get("/api/admin/users", response_model=list[UserOut])
def list_users(
    db: DbSession,
    _admin: Admins,
    search: str = Query(default="", max_length=100),
) -> list[User]:
    statement = select(User)
    cleaned = search.strip()
    if cleaned:
        pattern = f"%{cleaned}%"
        statement = statement.where(or_(User.name.ilike(pattern), User.email.ilike(pattern)))
    return list(db.scalars(statement.order_by(User.created_at.desc()).limit(100)).all())


@legacy_router.post("/api/admin/users", response_model=UserOut, status_code=201)
def create_user(payload: AdminUserCreate, db: DbSession, _admin: Admins) -> User:
    if payload.role == "trainer":
        raise HTTPException(
            status_code=409,
            detail="Trainer account linking is available only with the PostgreSQL Trainer Attendance migration.",
        )
    if db.scalar(select(User).where(User.email == payload.email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(
        name=payload.name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    db.refresh(user)
    return user


@legacy_router.patch("/api/admin/users/{user_id}", response_model=UserOut)
def change_user_role(
    user_id: int, payload: UserRoleUpdate, db: DbSession, admin: Admins
) -> User:
    if payload.role == "trainer":
        raise HTTPException(
            status_code=409,
            detail="Trainer account linking is available only with the PostgreSQL Trainer Attendance migration.",
        )
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="This account could not be found.")
    if user.id == admin.id and payload.role != "admin":
        raise HTTPException(status_code=409, detail="You cannot remove your own admin access.")
    user.role = payload.role
    db.commit()
    db.refresh(user)
    return user


@legacy_router.delete("/api/admin/users/{user_id}", response_model=None, status_code=204)
def delete_user(user_id: int, db: DbSession, admin: Admins) -> None:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="This account could not be found.")
    if user.id == admin.id:
        raise HTTPException(status_code=409, detail="You cannot delete your own account.")
    active_bookings = db.scalars(
        select(Booking).where(Booking.user_id == user_id, Booking.status == "booked")
    ).all()
    for booking in active_bookings:
        db.execute(
            update(GymClass)
            .where(GymClass.id == booking.gym_class_id)
            .values(
                booked_count=case(
                    (GymClass.booked_count > 0, GymClass.booked_count - 1),
                    else_=0,
                )
            )
        )
    db.delete(user)
    db.commit()
    return None


if engine.dialect.name == "postgresql":
    from app.postgres_api import get_current_pg_user, router as postgres_router
    from app.payment_stats import router as payment_stats_router  # Week 13: admin payment dashboard

    app.include_router(postgres_router)
    app.include_router(payment_stats_router)
    app.include_router(build_support_router(get_current_pg_user))  # AI support (Week 13)
else:
    app.include_router(legacy_router)
    app.include_router(admin_overview_router)
    app.include_router(payments_router)
    app.include_router(notifications_router)
    app.include_router(build_support_router(get_current_user))  # AI support (Week 13)
