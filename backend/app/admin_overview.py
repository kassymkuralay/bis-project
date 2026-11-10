"""Admin overview: KPIs and the full booking list for the admin page.

Owner: Nazym (Admin area, Week 11).
Every endpoint here is admin-only: a member or staff user receives 403,
a request without a token receives 401.
"""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.auth import DbSession, require_roles
from app.models import Booking, GymClass, Trainer, User

router = APIRouter(prefix="/api/admin", tags=["admin"])
Admins = Annotated[User, Depends(require_roles("admin"))]

ROLES = ("member", "staff", "admin")
BOOKING_STATUSES = ("booked", "cancelled")


class ClassOccupancy(BaseModel):
    id: int
    title: str
    trainer: str
    starts_at: datetime
    capacity: int
    booked_count: int
    occupancy_percent: float


class AdminOverview(BaseModel):
    total_users: int
    users_by_role: dict[str, int]
    total_trainers: int
    total_classes: int
    active_bookings: int
    cancelled_bookings: int
    total_capacity: int
    occupancy_percent: float
    classes: list[ClassOccupancy]


class AdminBooking(BaseModel):
    id: int
    status: str
    created_at: datetime
    member_name: str
    member_email: str
    class_title: str
    class_starts_at: datetime
    trainer: str


def as_utc(value: datetime) -> datetime:
    """SQLite drops the timezone marker; values are stored in UTC, so add it back."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def percent(part: int, whole: int) -> float:
    """Share of `part` in `whole` as a percentage with one decimal; 0 when whole is 0."""
    return round(part * 100 / whole, 1) if whole > 0 else 0.0


@router.get("/overview", response_model=AdminOverview)
def admin_overview(db: DbSession, _admin: Admins) -> AdminOverview:
    # Users per role. Roles with no accounts are reported as 0.
    role_rows = db.execute(select(User.role, func.count(User.id)).group_by(User.role)).all()
    users_by_role = {role: 0 for role in ROLES}
    users_by_role.update({role: count for role, count in role_rows})

    # Bookings per status.
    status_rows = db.execute(
        select(Booking.status, func.count(Booking.id)).group_by(Booking.status)
    ).all()
    bookings_by_status = {status: 0 for status in BOOKING_STATUSES}
    bookings_by_status.update({status: count for status, count in status_rows})

    # Occupancy per class, most popular first.
    classes = db.scalars(select(GymClass)).all()
    class_rows = sorted(
        (
            ClassOccupancy(
                id=item.id,
                title=item.title,
                trainer=item.trainer,
                starts_at=as_utc(item.starts_at),
                capacity=item.capacity,
                booked_count=item.booked_count,
                occupancy_percent=percent(item.booked_count, item.capacity),
            )
            for item in classes
        ),
        key=lambda row: (-row.occupancy_percent, -row.booked_count, row.starts_at),
    )
    total_capacity = sum(item.capacity for item in classes)
    total_booked = sum(item.booked_count for item in classes)

    return AdminOverview(
        total_users=sum(users_by_role.values()),
        users_by_role=users_by_role,
        total_trainers=db.scalar(select(func.count(Trainer.id))) or 0,
        total_classes=len(classes),
        active_bookings=bookings_by_status["booked"],
        cancelled_bookings=bookings_by_status["cancelled"],
        total_capacity=total_capacity,
        occupancy_percent=percent(total_booked, total_capacity),
        classes=class_rows,
    )


@router.get("/bookings", response_model=list[AdminBooking])
def admin_bookings(
    db: DbSession,
    _admin: Admins,
    status: str = Query(default="", pattern="^(|booked|cancelled)$"),
) -> list[AdminBooking]:
    # All members' bookings with member and class details, newest first.
    statement = (
        select(Booking)
        .options(joinedload(Booking.user), joinedload(Booking.gym_class))
        .order_by(Booking.created_at.desc())
        .limit(200)
    )
    if status:
        statement = statement.where(Booking.status == status)
    return [
        AdminBooking(
            id=booking.id,
            status=booking.status,
            created_at=as_utc(booking.created_at),
            member_name=booking.user.name,
            member_email=booking.user.email,
            class_title=booking.gym_class.title,
            class_starts_at=as_utc(booking.gym_class.starts_at),
            trainer=booking.gym_class.trainer,
        )
        for booking in db.scalars(statement).unique().all()
    ]
