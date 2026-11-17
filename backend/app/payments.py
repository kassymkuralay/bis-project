"""Payment endpoints - new file: backend/app/payments.py  (author: Kassym Gulnaz)

Built in the same way as app/admin_overview.py: a separate router that
main.py adds with app.include_router(...).

Demo payment only: no card number or CVV is sent or stored. The amount is
always taken from the class price in the database, never from the client.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.auth import CurrentUser, DbSession, require_roles
from app.models import Booking, Payment, User
from app.notifications import notify

router = APIRouter(prefix="/api", tags=["payments"])
Admins = Annotated[User, Depends(require_roles("admin"))]


# ---------------------------------------------------------------- schemas
class PaymentCreate(BaseModel):
    booking_id: int
    method: Literal["card", "kaspi", "cash"] = "card"


class PaymentOut(BaseModel):
    id: int
    booking_id: int
    member_name: str
    member_email: str
    class_title: str
    amount: Decimal
    currency: str
    method: str
    status: str
    created_at: datetime
    paid_at: datetime | None = None


class MyBookingPayment(BaseModel):
    """One active booking of the member with its payment state."""

    booking_id: int
    gym_class_id: int
    class_title: str
    starts_at: datetime
    price: Decimal
    payment_status: str  # unpaid / paid / failed / refunded / free
    paid_at: datetime | None = None


# ---------------------------------------------------------------- helpers
def _to_out(payment: Payment) -> PaymentOut:
    booking = payment.booking
    return PaymentOut(
        id=payment.id,
        booking_id=payment.booking_id,
        member_name=booking.user.name,
        member_email=booking.user.email,
        class_title=booking.gym_class.title,
        amount=payment.amount,
        currency=payment.currency,
        method=payment.method,
        status=payment.status,
        created_at=payment.created_at,
        paid_at=payment.paid_at,
    )


def _load_payment(db: Session, payment_id: int) -> Payment:
    return db.scalar(
        select(Payment)
        .options(
            joinedload(Payment.booking).joinedload(Booking.user),
            joinedload(Payment.booking).joinedload(Booking.gym_class),
        )
        .where(Payment.id == payment_id)
    )


def refund_booking_payment(db: Session, booking_id: int) -> None:
    """Called from cancel_booking in main.py, BEFORE db.commit().

    A paid payment becomes "refunded" in the same transaction as the
    cancellation, so a cancelled booking never keeps a "paid" payment.
    """
    db.execute(
        update(Payment)
        .where(Payment.booking_id == booking_id, Payment.status == "paid")
        .values(status="refunded")
    )


# ---------------------------------------------------------------- endpoints
@router.post("/payments", response_model=PaymentOut, status_code=201)
def pay_for_booking(payload: PaymentCreate, db: DbSession, user: CurrentUser) -> PaymentOut:
    booking = db.scalar(
        select(Booking)
        .options(joinedload(Booking.gym_class), joinedload(Booking.payment))
        .where(Booking.id == payload.booking_id)
    )
    if booking is None or booking.user_id != user.id:
        # Same answer for "not found" and "not yours": do not reveal other bookings.
        raise HTTPException(status_code=404, detail="This booking could not be found.")
    if booking.status != "booked":
        raise HTTPException(status_code=409, detail="Only an active booking can be paid.")

    price = booking.gym_class.price
    if price is None or price <= 0:
        raise HTTPException(status_code=409, detail="This class is free. No payment is needed.")

    now = datetime.now(timezone.utc)
    payment = booking.payment
    if payment is not None and payment.status == "paid":
        raise HTTPException(status_code=409, detail="This booking is already paid.")

    if payment is None:
        payment = Payment(
            booking_id=booking.id,
            amount=price,
            currency="KZT",
            method=payload.method,
            status="paid",
            paid_at=now,
        )
        db.add(payment)
    else:
        # A refunded / failed payment of a re-activated booking is paid again.
        payment.amount = price
        payment.method = payload.method
        payment.status = "paid"
        payment.paid_at = now

    notify(db, user.id, "payment_confirmed", booking.gym_class, amount=price)  # Notification (Week 12)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This booking is already paid.") from exc
    return _to_out(_load_payment(db, payment.id))


@router.get("/me/payments", response_model=list[MyBookingPayment])
def my_payments(db: DbSession, user: CurrentUser) -> list[MyBookingPayment]:
    """Active bookings of the logged-in member with their payment status."""
    bookings = db.scalars(
        select(Booking)
        .options(joinedload(Booking.gym_class), joinedload(Booking.payment))
        .where(Booking.user_id == user.id, Booking.status == "booked")
        .order_by(Booking.created_at.desc())
    ).unique().all()

    result: list[MyBookingPayment] = []
    for booking in bookings:
        price = booking.gym_class.price or Decimal("0")
        if price <= 0:
            status = "free"
        elif booking.payment is None:
            status = "unpaid"
        else:
            status = booking.payment.status
        result.append(
            MyBookingPayment(
                booking_id=booking.id,
                gym_class_id=booking.gym_class_id,
                class_title=booking.gym_class.title,
                starts_at=booking.gym_class.starts_at,
                price=price,
                payment_status=status,
                paid_at=booking.payment.paid_at if booking.payment else None,
            )
        )
    return result


@router.get("/admin/payments", response_model=list[PaymentOut])
def all_payments(db: DbSession, _admin: Admins) -> list[PaymentOut]:
    """All payments, newest first - admin only."""
    payments = db.scalars(
        select(Payment)
        .options(
            joinedload(Payment.booking).joinedload(Booking.user),
            joinedload(Payment.booking).joinedload(Booking.gym_class),
        )
        .order_by(Payment.created_at.desc())
        .limit(200)
    ).unique().all()
    return [_to_out(p) for p in payments]
