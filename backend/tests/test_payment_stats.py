"""Focused tests for the PostgreSQL admin payment statistics endpoint."""

import os

# Keep this test module isolated from any configured developer or staging DB.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"

import unittest
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.payment_stats import (
    PAYMENT_STATS_BATCH_SIZE,
    _payment_related_titles,
    payment_stats,
)
from app.postgres_api import require_pg_roles
from app.postgres_models import (
    PgBooking,
    PgClass,
    PgMember,
    PgPayment,
    PgTrainer,
    PgUser,
    PostgresBase,
)


class PaymentStatsEndpointTests(unittest.TestCase):
    def test_all_time_totals_include_more_than_ten_thousand_payments(self):
        engine = create_engine("sqlite://")
        tables = [
            PgTrainer.__table__, PgUser.__table__, PgMember.__table__,
            PgClass.__table__, PgBooking.__table__, PgPayment.__table__,
        ]
        PostgresBase.metadata.create_all(engine, tables=tables)
        payment_count = 10_005
        try:
            with Session(engine) as db:
                user = PgUser(username="stats-member", password_hash="unused", role="member")
                db.add(user)
                db.flush()
                member = PgMember(user_id=user.id, full_name="Stats Member", email="stats@example.test")
                db.add(member)
                db.flush()
                now = datetime.now(timezone.utc).replace(tzinfo=None)
                db.add_all([
                    PgPayment(
                        member_id=member.id,
                        amount=Decimal("100.00"),
                        currency="KZT",
                        method="Visa",
                        status="Paid",
                        paid_at=now,
                        created_at=now,
                    )
                    for _ in range(payment_count)
                ])
                db.commit()
                with patch(
                    "app.payment_stats._payment_related_titles",
                    wraps=_payment_related_titles,
                ) as related_titles:
                    result = payment_stats(
                        db,
                        SimpleNamespace(role="admin"),
                        days=30,
                        tz_offset_minutes=300,
                    )
                batches = [len(call.args[1]) for call in related_titles.call_args_list]
        finally:
            engine.dispose()

        self.assertEqual(result.totals.paid_count, payment_count)
        self.assertEqual(result.totals.revenue, Decimal("1000500.00"))
        self.assertEqual(result.totals.period_revenue, Decimal("1000500.00"))
        self.assertEqual(sum(batches), payment_count)
        self.assertTrue(all(0 < size <= PAYMENT_STATS_BATCH_SIZE for size in batches))
        self.assertEqual(batches[-1], 5)

    def test_payment_statistics_are_admin_only(self):
        guard = require_pg_roles("admin")
        self.assertEqual(guard(SimpleNamespace(role="admin")).role, "admin")
        with self.assertRaises(HTTPException) as error:
            guard(SimpleNamespace(role="staff"))
        self.assertEqual(error.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
