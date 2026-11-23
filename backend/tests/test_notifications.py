"""Tests for the notification system (owner: Nazym, Week 12)."""

import os

# Keep test collection isolated from the developer's configured database.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"

import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from app.auth import get_db
from app.database import Base
from app.main import app
from app.models import GymClass, User
from app.security import create_access_token
from test_trainers import _asgi_request, _sqlite_engine


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = _sqlite_engine(str(Path(self.temp_dir.name) / "notify.sqlite"))
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.sessions() as db:
            aru = User(name="Aru", email="aru@example.test", password_hash="x", role="member")
            dana = User(name="Dana", email="dana@example.test", password_hash="x", role="member")
            staff = User(name="Staff", email="staff@example.test", password_hash="x", role="staff")
            yoga = GymClass(
                title="Yoga", description="", trainer="Coach",
                starts_at=datetime(2030, 1, 1, 9, 0, tzinfo=timezone.utc),
                duration_minutes=45, capacity=5, booked_count=0, location="Studio A",
                price=Decimal("3000"),
            )
            db.add_all([aru, dana, staff, yoga])
            db.commit()
            self.yoga_id = yoga.id
            self.tokens = {
                "aru": create_access_token(aru.id)[0],
                "dana": create_access_token(dana.id)[0],
                "staff": create_access_token(staff.id)[0],
            }

        def override_db():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override_db

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        self.temp_dir.cleanup()

    def call(self, method, path, who=None, body=None):
        return _asgi_request(method, path, body, self.tokens.get(who) if who else None)

    def kinds(self, who):
        _, body = self.call("GET", "/api/notifications/me", who)
        return [item["kind"] for item in body]

    def test_booking_cancel_and_payment_create_notifications(self):
        status, booking = self.call("POST", f"/api/classes/{self.yoga_id}/book", "aru")
        self.assertEqual(status, 201)
        self.assertEqual(self.kinds("aru"), ["booking_confirmed"])

        status, _ = self.call("POST", "/api/payments", "aru", {"booking_id": booking["id"], "method": "card"})
        self.assertEqual(status, 201)
        _, body = self.call("GET", "/api/notifications/me", "aru")
        self.assertEqual(body[0]["kind"], "payment_confirmed")
        self.assertEqual(Decimal(str(body[0]["amount"])), Decimal("3000"))
        self.assertEqual(body[0]["class_title"], "Yoga")

        status, _ = self.call("DELETE", f"/api/classes/{self.yoga_id}/booking", "aru")
        self.assertEqual(status, 204)
        self.assertEqual(
            self.kinds("aru"), ["booking_cancelled", "payment_confirmed", "booking_confirmed"]
        )
        # Dana did nothing, so she has no notifications.
        self.assertEqual(self.kinds("dana"), [])

    def test_failed_booking_creates_no_notification(self):
        self.call("POST", f"/api/classes/{self.yoga_id}/book", "aru")
        status, _ = self.call("POST", f"/api/classes/{self.yoga_id}/book", "aru")
        self.assertEqual(status, 409)
        self.assertEqual(self.kinds("aru"), ["booking_confirmed"])

    def test_schedule_change_notifies_only_booked_members(self):
        self.call("POST", f"/api/classes/{self.yoga_id}/book", "aru")
        # Only the description changes: not a schedule change.
        status, _ = self.call("PATCH", f"/api/classes/{self.yoga_id}", "staff", {"description": "New text"})
        self.assertEqual(status, 200)
        self.assertEqual(self.kinds("aru"), ["booking_confirmed"])
        # The time changes: Aru (booked) is notified, Dana (not booked) is not.
        status, _ = self.call(
            "PATCH", f"/api/classes/{self.yoga_id}", "staff", {"starts_at": "2030-01-02T10:00:00Z"}
        )
        self.assertEqual(status, 200)
        _, body = self.call("GET", "/api/notifications/me", "aru")
        self.assertEqual(body[0]["kind"], "class_changed")
        self.assertTrue(body[0]["class_starts_at"].startswith("2030-01-02T10:00"))
        self.assertEqual(self.kinds("dana"), [])

    def test_read_unread_and_privacy(self):
        self.call("POST", f"/api/classes/{self.yoga_id}/book", "aru")
        self.call("DELETE", f"/api/classes/{self.yoga_id}/booking", "aru")
        self.assertEqual(self.call("GET", "/api/notifications/me/unread-count", "aru")[1], {"unread": 2})

        _, body = self.call("GET", "/api/notifications/me", "aru")
        first_id = body[0]["id"]
        # Dana cannot read or mark Aru's notification.
        self.assertEqual(self.call("PATCH", f"/api/notifications/{first_id}/read", "dana")[0], 404)

        status, item = self.call("PATCH", f"/api/notifications/{first_id}/read", "aru")
        self.assertEqual(status, 200)
        self.assertTrue(item["is_read"])
        self.assertEqual(self.call("GET", "/api/notifications/me/unread-count", "aru")[1], {"unread": 1})

        self.assertEqual(self.call("PATCH", "/api/notifications/me/read-all", "aru")[0], 200)
        self.assertEqual(self.call("GET", "/api/notifications/me/unread-count", "aru")[1], {"unread": 0})

    def test_login_is_required(self):
        self.assertEqual(self.call("GET", "/api/notifications/me")[0], 401)
        self.assertEqual(self.call("GET", "/api/notifications/me/unread-count")[0], 401)
        self.assertEqual(self.call("PATCH", "/api/notifications/me/read-all")[0], 401)


if __name__ == "__main__":
    unittest.main()
