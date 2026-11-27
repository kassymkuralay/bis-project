"""Admin payment statistics dashboard (Week 13, Kassym Gulnaz).

GET /api/admin/payment-stats - admin only, READ-ONLY.
Uses only existing tables (payments, bookings, classes, memberships,
membership_plans): no new tables and no migrations are needed.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date as Date, datetime, timedelta, timezone
from decimal import Decimal
from itertools import islice

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload

from app.auth import DbSession
from app.postgres_api import (
    PgAdmins,
    _payment_related_titles,
    _payment_status,
    _table_exists,
    _utc,
)
from app.postgres_models import PgBooking, PgMembership, PgMembershipPlan, PgPayment

router = APIRouter(prefix="/api/admin", tags=["admin"])

ZERO = Decimal("0")
PAYMENT_STATS_BATCH_SIZE = 500


# ---------------------------------------------------------------- response shapes
class PaymentStatsTotals(BaseModel):
    revenue: Decimal              # sum of paid payments (all time)
    paid_count: int
    refunded_amount: Decimal
    refunded_count: int
    pending_count: int
    failed_count: int
    average_payment: Decimal      # revenue / paid_count
    period_revenue: Decimal       # paid in the selected period (last N days)
    previous_period_revenue: Decimal  # paid in the N days before that
    currency: str


class RevenueDay(BaseModel):
    date: Date
    revenue: Decimal
    count: int


class RevenueBreakdown(BaseModel):
    label: str
    revenue: Decimal
    count: int


class PlanCount(BaseModel):
    plan_name: str
    count: int


class MembershipStats(BaseModel):
    available: bool               # False when the memberships table does not exist
    active: int
    pending: int
    expired: int
    cancelled: int
    active_by_plan: list[PlanCount]


class PaymentStatsOut(BaseModel):
    days: int
    totals: PaymentStatsTotals
    revenue_by_day: list[RevenueDay]
    revenue_by_method: list[RevenueBreakdown]
    revenue_by_source: list[RevenueBreakdown]   # class / membership / other
    top_items: list[RevenueBreakdown]           # classes and plans with the most revenue
    memberships: MembershipStats


# ---------------------------------------------------------------- helpers
def _breakdown(values: dict[str, list]) -> list[RevenueBreakdown]:
    rows = [
        RevenueBreakdown(label=label, revenue=revenue, count=count)
        for label, (revenue, count) in values.items()
    ]
    rows.sort(key=lambda row: (-row.revenue, -row.count, row.label))
    return rows


def _membership_stats(db, today: Date) -> MembershipStats:
    if not _table_exists(db, "memberships"):
        return MembershipStats(
            available=False, active=0, pending=0, expired=0, cancelled=0, active_by_plan=[]
        )

    # "Active" = status active AND the end date has not passed yet.
    still_valid = or_(PgMembership.end_date.is_(None), PgMembership.end_date >= today)
    counts = {"active": 0, "pending": 0, "expired": 0, "cancelled": 0}
    for status_value, count in db.execute(
        select(PgMembership.status, func.count(PgMembership.id)).group_by(PgMembership.status)
    ).all():
        key = (status_value or "").strip().casefold()
        if key in counts:
            counts[key] = count
    counts["active"] = db.scalar(
        select(func.count(PgMembership.id)).where(
            func.lower(PgMembership.status) == "active", still_valid
        )
    ) or 0

    by_plan: list[PlanCount] = []
    if _table_exists(db, "membership_plans"):
        plan_rows = db.execute(
            select(PgMembershipPlan.name, func.count(PgMembership.id))
            .join(PgMembershipPlan, PgMembershipPlan.id == PgMembership.plan_id)
            .where(func.lower(PgMembership.status) == "active", still_valid)
            .group_by(PgMembershipPlan.name)
            .order_by(func.count(PgMembership.id).desc(), PgMembershipPlan.name)
        ).all()
        by_plan = [PlanCount(plan_name=name, count=count) for name, count in plan_rows]

    return MembershipStats(available=True, active_by_plan=by_plan, **counts)


# ---------------------------------------------------------------- endpoint
@router.get("/payment-stats", response_model=PaymentStatsOut)
def payment_stats(
    db: DbSession,
    _admin: PgAdmins,
    days: int = Query(default=30, ge=7, le=365),
    tz_offset_minutes: int = Query(default=300, ge=-720, le=840),  # 300 = Almaty (UTC+5)
) -> PaymentStatsOut:
    offset = timedelta(minutes=tz_offset_minutes)
    today = (datetime.now(timezone.utc) + offset).date()
    period_start = today - timedelta(days=days - 1)
    previous_start = period_start - timedelta(days=days)

    payments = db.scalars(
        select(PgPayment)
        .options(joinedload(PgPayment.booking).joinedload(PgBooking.gym_class))
        .order_by(PgPayment.id)
        # Stream bounded batches so all-time totals include every payment
        # without loading the entire payment history into memory.
        .execution_options(yield_per=PAYMENT_STATS_BATCH_SIZE)
    )

    revenue = refunded_amount = period_revenue = previous_revenue = ZERO
    paid_count = refunded_count = pending_count = failed_count = 0
    currency = "KZT"
    by_day: dict[Date, list] = {
        period_start + timedelta(days=i): [ZERO, 0] for i in range(days)
    }
    by_method: dict[str, list] = defaultdict(lambda: [ZERO, 0])
    by_source: dict[str, list] = defaultdict(lambda: [ZERO, 0])
    by_item: dict[str, list] = defaultdict(lambda: [ZERO, 0])

    payment_rows = iter(payments)
    while batch := list(islice(payment_rows, PAYMENT_STATS_BATCH_SIZE)):
        class_titles, membership_names = _payment_related_titles(db, batch)
        for payment in batch:
            status = _payment_status(payment.status or "")
            amount = Decimal(payment.amount or 0)
            if payment.currency:
                currency = payment.currency

            if status == "refunded":
                refunded_count += 1
                refunded_amount += amount
                continue
            if status == "failed":
                failed_count += 1
                continue
            if status != "paid":
                pending_count += 1
                continue

            paid_count += 1
            revenue += amount

            when = _utc(payment.paid_at or payment.created_at)
            if when is not None:
                local_day = (when + offset).date()
                if local_day in by_day:
                    by_day[local_day][0] += amount
                    by_day[local_day][1] += 1
                    period_revenue += amount
                elif previous_start <= local_day < period_start:
                    previous_revenue += amount

            method = (payment.method or "").strip() or "other"
            by_method[method][0] += amount
            by_method[method][1] += 1

            membership_name = membership_names.get(payment.id)
            class_title = (
                payment.booking.gym_class.title
                if payment.booking is not None and payment.booking.gym_class is not None
                else class_titles.get(payment.id)
            )
            if membership_name:
                source, item = "membership", membership_name
            elif class_title:
                source, item = "class", class_title
            else:
                source, item = "other", None
            by_source[source][0] += amount
            by_source[source][1] += 1
            if item:
                by_item[item][0] += amount
                by_item[item][1] += 1

    totals = PaymentStatsTotals(
        revenue=revenue,
        paid_count=paid_count,
        refunded_amount=refunded_amount,
        refunded_count=refunded_count,
        pending_count=pending_count,
        failed_count=failed_count,
        average_payment=(revenue / paid_count).quantize(Decimal("0.01")) if paid_count else ZERO,
        period_revenue=period_revenue,
        previous_period_revenue=previous_revenue,
        currency=currency,
    )
    return PaymentStatsOut(
        days=days,
        totals=totals,
        revenue_by_day=[
            RevenueDay(date=day, revenue=value[0], count=value[1])
            for day, value in sorted(by_day.items())
        ],
        revenue_by_method=_breakdown(by_method),
        revenue_by_source=_breakdown(by_source),
        top_items=_breakdown(by_item)[:5],
        memberships=_membership_stats(db, today),
    )
