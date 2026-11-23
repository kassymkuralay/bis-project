"""Tests for the admin overview and admin booking list (owner: Nazym)."""

import os

# Keep test collection isolated from the developer's configured database.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from app.auth import get_db
from app.database import Base
from app.main import app
from app.models import Booking, GymClass, Trainer, User
from app.security import create_access_token
from test_trainers import _asgi_request, _sqlite_engine


class AdminOverviewTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = _sqlite_engine(str(Path(self.temp_dir.name) / "admin.sqlite"))
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.sessions() as db:
            member = User(name="Aru", email="aru@example.test", password_hash="x", role="member")
            member2 = User(name="Dana", email="dana@example.test", password_hash="x", role="member")
            staff = User(name="Staff", email="staff@example.test", password_hash="x", role="staff")
            admin = User(name="Admin", email="admin@example.test", password_hash="x", role="admin")
            trainer = Trainer(full_name="Coach One", specialization="Yoga", experience=5)
            db.add_all([member, member2, staff, admin, trainer])
            db.flush()
            yoga = GymClass(
                title="Yoga", description="", trainer="Coach One", trainer_id=trainer.id,
                starts_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
                duration_minutes=45, capacity=4, booked_count=2, location="A",
            )
            boxing = GymClass(
                title="Boxing", description="", trainer="Coach One", trainer_id=trainer.id,
                starts_at=datetime(2030, 1, 2, tzinfo=timezone.utc),
                duration_minutes=45, capacity=6, booked_count=0, location="B",
            )
            db.add_all([yoga, boxing])
            db.flush()
            db.add_all([
                Booking(user_id=member.id, gym_class_id=yoga.id, status="booked"),
                Booking(user_id=member2.id, gym_class_id=yoga.id, status="booked"),
                Booking(user_id=member.id, gym_class_id=boxing.id, status="cancelled"),
            ])
            db.commit()
            self.tokens = {
                "member": create_access_token(member.id)[0],
                "staff": create_access_token(staff.id)[0],
                "admin": create_access_token(admin.id)[0],
            }

        def override_db():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override_db

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        self.temp_dir.cleanup()

    def get(self, path, role=None):
        return _asgi_request("GET", path, None, self.tokens.get(role) if role else None)

    def test_overview_returns_correct_kpis(self):
        status, body = self.get("/api/admin/overview", "admin")
        self.assertEqual(status, 200)
        self.assertEqual(body["total_users"], 4)
        self.assertEqual(body["users_by_role"], {"member": 2, "staff": 1, "admin": 1})
        self.assertEqual(body["total_trainers"], 1)
        self.assertEqual(body["total_classes"], 2)
        self.assertEqual(body["active_bookings"], 2)
        self.assertEqual(body["cancelled_bookings"], 1)
        self.assertEqual(body["total_capacity"], 10)
        self.assertEqual(body["occupancy_percent"], 20.0)
        # Most popular class first: Yoga 2 of 4 = 50%.
        self.assertEqual(body["classes"][0]["title"], "Yoga")
        self.assertEqual(body["classes"][0]["occupancy_percent"], 50.0)

    def test_bookings_list_and_status_filter(self):
        status, body = self.get("/api/admin/bookings", "admin")
        self.assertEqual(status, 200)
        self.assertEqual(len(body), 3)
        self.assertTrue({"member_name", "member_email", "class_title", "trainer"} <= set(body[0]))
        status, body = self.get("/api/admin/bookings?status=cancelled", "admin")
        self.assertEqual(status, 200)
        self.assertEqual([item["class_title"] for item in body], ["Boxing"])
        self.assertEqual(self.get("/api/admin/bookings?status=unknown", "admin")[0], 422)

    def test_dates_are_returned_in_utc(self):
        # Without the UTC marker the browser shifts class times by the local offset.
        _, body = self.get("/api/admin/overview", "admin")
        self.assertTrue(body["classes"][0]["starts_at"].endswith(("Z", "+00:00")))
        _, body = self.get("/api/admin/bookings", "admin")
        self.assertTrue(body[0]["class_starts_at"].endswith(("Z", "+00:00")))

    def test_only_admin_has_access(self):
        for path in ("/api/admin/overview", "/api/admin/bookings"):
            self.assertEqual(self.get(path)[0], 401)
            self.assertEqual(self.get(path, "member")[0], 403)
            self.assertEqual(self.get(path, "staff")[0], 403)


if __name__ == "__main__":
    unittest.main()
