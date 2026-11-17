"""User notifications (owner: Nazym, Week 12).

A notification is created when a member books a class, cancels a booking,
pays for a booking, or when staff change the schedule of a class the member
has booked. Each user sees only their own notifications and can mark them
as read.

The text is NOT stored in one language. We store the event type and its
data (class title, time, amount); the frontend builds the sentence in the
user's language (English, Russian or Kazakh).

Other modules call notify(...) / notify_class_change(...) BEFORE their
db.commit(), so the notification is saved in the same transaction as the
booking, cancellation, payment or class change.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    func,
    select,
    update,
)
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.auth import CurrentUser, DbSession
from app.database import Base
from app.models import Booking, GymClass

NotificationKind = Literal[
    "booking_confirmed", "booking_cancelled", "payment_confirmed", "class_changed"
]
KINDS = ("booking_confirmed", "booking_cancelled", "payment_confirmed", "class_changed")

# Changing one of these fields of a class counts as a schedule change.
SCHEDULE_FIELDS = ("starts_at", "duration_minutes", "location", "trainer")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite drops the timezone marker; values are stored in UTC, so add it back."""
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


# ------------------------------------------------------------------ table
class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('booking_confirmed', 'booking_cancelled', "
            "'payment_confirmed', 'class_changed')",
            name="ck_notifications_kind",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))
    # A copy of the class title and time: the notification stays readable
    # even if the class is later deleted.
    class_title: Mapped[str] = mapped_column(String(120), default="")
    class_starts_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


# ------------------------------------------------------------------ helpers
def notify(
    db: Session,
    user_id: int,
    kind: NotificationKind,
    gym_class: GymClass | None,
    amount: Decimal | None = None,
) -> None:
    """Add one notification. The caller commits it together with its own change."""
    db.add(
        Notification(
            user_id=user_id,
            kind=kind,
            class_title=gym_class.title if gym_class else "",
            class_starts_at=gym_class.starts_at if gym_class else None,
            amount=amount,
            is_read=False,
            created_at=utc_now(),
        )
    )


def notify_class_change(db: Session, gym_class: GymClass, changes: dict) -> None:
    """Notify every member with an active booking when the schedule really changes.

    Call it BEFORE the new values are written to gym_class, so the old and the
    new values can be compared. Editing only the title or description sends nothing.
    """
    schedule_changed = False
    for field in SCHEDULE_FIELDS:
        if field not in changes:
            continue
        old_value, new_value = getattr(gym_class, field), changes[field]
        if field == "starts_at":
            old_value, new_value = as_utc(old_value), as_utc(new_value)
        if old_value != new_value:
            schedule_changed = True
            break
    if not schedule_changed:
        return

    user_ids = db.scalars(
        select(Booking.user_id).where(
            Booking.gym_class_id == gym_class.id, Booking.status == "booked"
        )
    ).all()
    new_title = changes.get("title", gym_class.title)
    new_start = changes.get("starts_at", gym_class.starts_at)
    for user_id in user_ids:
        db.add(
            Notification(
                user_id=user_id,
                kind="class_changed",
                class_title=new_title,
                class_starts_at=new_start,
                is_read=False,
                created_at=utc_now(),
            )
        )


# ------------------------------------------------------------------ API
router = APIRouter(prefix="/api/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: int
    kind: str
    class_title: str
    class_starts_at: datetime | None
    amount: Decimal | None
    is_read: bool
    created_at: datetime


class UnreadCount(BaseModel):
    unread: int


def to_out(item: Notification) -> NotificationOut:
    return NotificationOut(
        id=item.id,
        kind=item.kind,
        class_title=item.class_title,
        class_starts_at=as_utc(item.class_starts_at),
        amount=item.amount,
        is_read=item.is_read,
        created_at=as_utc(item.created_at),
    )


@router.get("/me", response_model=list[NotificationOut])
def my_notifications(db: DbSession, user: CurrentUser) -> list[NotificationOut]:
    # Only the logged-in user's notifications, newest first.
    items = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(50)
    ).all()
    return [to_out(item) for item in items]


@router.get("/me/unread-count", response_model=UnreadCount)
def my_unread_count(db: DbSession, user: CurrentUser) -> UnreadCount:
    count = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.user_id == user.id, Notification.is_read.is_(False)
        )
    )
    return UnreadCount(unread=count or 0)


@router.patch("/me/read-all", response_model=UnreadCount)
def mark_all_read(db: DbSession, user: CurrentUser) -> UnreadCount:
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return UnreadCount(unread=0)


@router.patch("/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: int, db: DbSession, user: CurrentUser) -> NotificationOut:
    item = db.get(Notification, notification_id)
    if item is None or item.user_id != user.id:
        # Same answer for "not found" and "not yours": other users' data stays hidden.
        raise HTTPException(status_code=404, detail="This notification could not be found.")
    item.is_read = True
    db.commit()
    db.refresh(item)
    return to_out(item)
