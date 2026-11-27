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

from app.payment_stats import (
    PAYMENT_STATS_BATCH_SIZE,
    MembershipStats,
    payment_stats,
)
from app.postgres_api import require_pg_roles


class PaymentStatsEndpointTests(unittest.TestCase):
    def _payment(self, payment_id: int, status: str = "Paid"):
        return SimpleNamespace(
            id=payment_id,
            status=status,
            amount=Decimal("100.00"),
            currency="KZT",
            paid_at=datetime.now(timezone.utc),
            created_at=None,
            method="Visa",
            booking=None,
        )

    def test_all_time_totals_include_more_than_ten_thousand_payments(self):
        payments = [self._payment(payment_id) for payment_id in range(1, 10_006)]
        batches = []

        class FakeSession:
            def scalars(self, _statement):
                return iter(payments)

        def related_titles(_db, batch):
            batches.append(len(batch))
            return {}, {}

        with (
            patch("app.payment_stats._payment_related_titles", side_effect=related_titles),
            patch(
                "app.payment_stats._membership_stats",
                return_value=MembershipStats(
                    available=True,
                    active=0,
                    pending=0,
                    expired=0,
                    cancelled=0,
                    active_by_plan=[],
                ),
            ),
        ):
            result = payment_stats(
                FakeSession(),
                SimpleNamespace(role="admin"),
                days=30,
                tz_offset_minutes=300,
            )

        self.assertEqual(result.totals.paid_count, 10_005)
        self.assertEqual(result.totals.revenue, Decimal("1000500.00"))
        self.assertEqual(result.totals.period_revenue, Decimal("1000500.00"))
        self.assertEqual(sum(batches), 10_005)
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
