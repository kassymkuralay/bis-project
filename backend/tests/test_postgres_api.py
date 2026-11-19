"""PostgreSQL-schema API compatibility tests using an isolated SQLite fixture.

These tests exercise the PostgreSQL table mappings and API adapter without
connecting to the real PostgreSQL database. They do not prove PostgreSQL
locking behavior; that needs a dedicated PostgreSQL test schema.
"""

import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi import FastAPI
from sqlalchemy import create_engine, event, inspect, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch

from app.auth import get_db
from app.postgres_api import _naive_utc, _utc, router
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
    PostgresBase,
)
from app.security import create_access_token, hash_password, verify_password
from migrations.add_revoked_tokens import MigrationError, validate_test_url
from app.main import app as main_app, lifespan
from app.database import Base


def asgi_request(app, method: str, url: str, body=None, token: str | None = None):
    parsed = urlsplit(url)
    raw_body = b"" if body is None else json.dumps(body).encode()
    headers = [(b"host", b"testserver"), (b"content-type", b"application/json")]
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": parsed.path,
        "raw_path": parsed.path.encode(),
        "query_string": parsed.query.encode(),
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }
    received = False
    sent = []

    async def receive():
        nonlocal received
        if not received:
            received = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    start = next(item for item in sent if item["type"] == "http.response.start")
    response_body = b"".join(
        item.get("body", b"") for item in sent if item["type"] == "http.response.body"
    )
    return start["status"], json.loads(response_body) if response_body else None


class PostgresSchemaApiTests(unittest.TestCase):
    def test_revoked_token_migration_rejects_nonlocal_targets(self):
        for host in ("localhost", "127.0.0.1", "[::1]"):
            validate_test_url(make_url(f"postgresql+psycopg://{host}/gym_booking_app_test"))

        for url in (
            "postgresql+psycopg://db.example.test/gym_booking_app_test",
            "postgresql+psycopg://localhost/gym_booking",
            "postgresql://localhost/gym_booking_app_test",
            "postgresql+psycopg:///gym_booking_app_test",
        ):
            with self.subTest(url=url), self.assertRaises(MigrationError):
                validate_test_url(make_url(url))

    def test_postgresql_timestamp_mapping_and_additive_migration_sql(self):
        self.assertFalse(PgClass.__table__.c.start_time.type.timezone)
        self.assertFalse(PgClass.__table__.c.end_time.type.timezone)
        self.assertFalse(PgPayment.__table__.c.payment_date.type.timezone)
        self.assertTrue(PgRevokedToken.__table__.c.expires_at.type.timezone)
        self.assertTrue(PgClass.__table__.c.end_time.nullable)
        self.assertTrue(PgPayment.__table__.c.booking_id.nullable)
        self.assertTrue(PgPayment.__table__.c.payment_method.nullable)
        self.assertTrue(PgNotification.__table__.c.notification_type.nullable)
        self.assertIn(
            "TIMESTAMP WITHOUT TIME ZONE",
            str(PgClass.__table__.c.start_time.type.compile(dialect=postgresql.dialect())),
        )
        self.assertIn(
            "TIMESTAMP WITH TIME ZONE",
            str(PgRevokedToken.__table__.c.expires_at.type.compile(dialect=postgresql.dialect())),
        )
        migration = (
            Path(__file__).parents[1] / "migrations" / "add_revoked_tokens_public.sql"
        ).read_text()
        self.assertIn("CREATE TABLE public.revoked_tokens", migration)
        self.assertIn("jti VARCHAR(64) PRIMARY KEY", migration)
        self.assertIn("expires_at TIMESTAMP WITH TIME ZONE NOT NULL", migration)
        self.assertNotRegex(migration, r"(?i)\b(DROP|TRUNCATE|DELETE|ALTER)\b")

    def test_application_timestamps_round_trip_using_utc_policy(self):
        source = datetime(2026, 1, 2, 3, 4, tzinfo=timezone(timedelta(hours=3)))
        stored = _naive_utc(source)
        self.assertEqual(stored, datetime(2026, 1, 2, 0, 4))
        self.assertIsNone(stored.tzinfo)
        self.assertEqual(_utc(stored), datetime(2026, 1, 2, 0, 4, tzinfo=timezone.utc))

    def test_startup_initializes_only_sqlite_schema(self):
        sqlite_engine = create_engine("sqlite:///:memory:")
        # Engine construction is lazy; this URL is never connected.
        postgres_engine = create_engine("postgresql+psycopg://localhost/gym_booking_app_test")

        async def start_application():
            with patch("app.main.engine", sqlite_engine):
                async with lifespan(main_app):
                    pass
            with patch("app.main.engine", postgres_engine), patch.object(
                Base.metadata, "create_all"
            ) as create_all:
                async with lifespan(main_app):
                    pass
                create_all.assert_not_called()

        try:
            asyncio.run(start_application())
            self.assertIn("users", inspect(sqlite_engine).get_table_names())
        finally:
            sqlite_engine.dispose()
            postgres_engine.dispose()

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        path = str(Path(self.temp_dir.name) / "pg_schema_test.sqlite")
        self.engine = create_engine(f"sqlite:///{path}")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        PostgresBase.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.app = FastAPI()
        self.app.include_router(router)

        def override_db():
            with self.sessions() as db:
                yield db

        self.app.dependency_overrides[get_db] = override_db
        with self.sessions() as db:
            self.member_user = PgUser(
                username="existing.member",
                password_hash=hash_password("memberPass123"),
                role="member",
            )
            self.staff_user = PgUser(
                username="staff.user",
                password_hash=hash_password("staffPass123"),
                role="staff",
            )
            self.admin_user = PgUser(
                username="admin.user",
                password_hash=hash_password("adminPass123"),
                role="admin",
            )
            self.member = PgMember(
                full_name="Test Member",
                email="member@example.test",
                created_at=datetime.now(timezone.utc),
            )
            self.member_user.member_profiles.append(self.member)
            self.trainer = PgTrainer(
                full_name="Coach One",
                email="coach@example.test",
                specialization="Strength",
                experience=6,
                phone="+7-700-000-0000",
                created_at=datetime.now(timezone.utc),
            )
            db.add_all([self.member_user, self.staff_user, self.admin_user, self.trainer])
            db.flush()
            self.gym_class = PgClass(
                title="Strength Basics",
                starts_at=datetime.now(timezone.utc) + timedelta(days=1),
                ends_at=datetime.now(timezone.utc) + timedelta(days=1, minutes=50),
                capacity=2,
                price=Decimal("2500.00"),
                trainer_id=self.trainer.id,
            )
            db.add(self.gym_class)
            db.commit()
            self.ids = {
                "member": self.member_user.id,
                "staff": self.staff_user.id,
                "admin": self.admin_user.id,
                "class": self.gym_class.id,
                "trainer": self.trainer.id,
            }
        self.tokens = {role: create_access_token(user_id)[0] for role, user_id in self.ids.items() if role in {"member", "staff", "admin"}}

    def tearDown(self):
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def call(self, method, path, role=None, body=None):
        token = self.tokens.get(role) if role else None
        return asgi_request(self.app, method, path, body, token)

    def test_registration_login_profile_and_logout(self):
        payload = {"name": "New Member", "email": "new.member@example.test", "password": "strongPass123"}
        code, result = self.call("POST", "/api/auth/register", body=payload)
        self.assertEqual(code, 201)
        self.assertTrue(result["access_token"])
        self.assertTrue(result["user"]["username"].startswith("new.member-"))
        with self.sessions() as db:
            created_member = db.scalar(
                select(PgMember).where(PgMember.email == payload["email"])
            )
            self.assertIsNone(created_member.created_at.tzinfo)
        token = result["access_token"]
        code, logged_in = self.call("POST", "/api/auth/login", body={"email": payload["email"], "password": payload["password"]})
        self.assertEqual(code, 200)
        self.assertEqual(logged_in["user"]["email"], payload["email"])

        code, updated = asgi_request(
            self.app,
            "PATCH",
            "/api/auth/me",
            {"name": "Updated Member", "email": "updated.member@example.test"},
            token,
        )
        self.assertEqual(code, 200)
        self.assertEqual(updated["name"], "Updated Member")
        self.assertEqual(self.call("POST", "/api/auth/login", body={"email": "staff.user", "password": "staffPass123"})[0], 200)
        self.assertEqual(self.call("PATCH", "/api/auth/me", "staff", {"name": "Fake Staff", "email": "fake@example.test"})[0], 403)

        self.assertEqual(asgi_request(self.app, "POST", "/api/auth/logout", token=token)[0], 204)
        self.assertEqual(asgi_request(self.app, "GET", "/api/auth/me", token=token)[0], 401)

    def test_database_field_limits_and_class_price_default(self):
        too_long_member_email = "u" * 145 + "@x.com"
        self.assertEqual(
            self.call(
                "POST",
                "/api/auth/register",
                body={"name": "Long Email", "email": too_long_member_email, "password": "validPass123"},
            )[0],
            422,
        )
        self.assertEqual(
            self.call(
                "PATCH",
                f"/api/trainers/{self.ids['trainer']}",
                "staff",
                {"email": None},
            )[0],
            422,
        )
        self.assertEqual(
            self.call(
                "PATCH",
                f"/api/trainers/{self.ids['trainer']}",
                "staff",
                {"email": "b" * 95 + "@x.com"},
            )[0],
            422,
        )
        self.assertEqual(
            self.call(
                "PATCH",
                "/api/auth/me",
                "member",
                {"name": "Updated Member", "email": too_long_member_email},
            )[0],
            422,
        )

        trainer_payload = {
            "full_name": "Required Email Coach",
            "specialization": "Strength",
            "experience": 1,
        }
        self.assertEqual(self.call("POST", "/api/trainers", "staff", trainer_payload)[0], 422)
        self.assertEqual(
            self.call(
                "POST",
                "/api/trainers",
                "staff",
                {**trainer_payload, "email": "a" * 95 + "@x.com"},
            )[0],
            422,
        )
        self.assertEqual(
            self.call(
                "POST",
                "/api/trainers",
                "staff",
                {**trainer_payload, "email": "valid@example.test", "phone": "1" * 21},
            )[0],
            422,
        )

        starts_at = (datetime.now(timezone.utc) + timedelta(days=4)).isoformat()
        class_payload = {
            "title": "Default Priced Class",
            "trainer_id": self.ids["trainer"],
            "starts_at": starts_at,
            "duration_minutes": 45,
            "capacity": 30,
        }
        self.assertEqual(
            self.call("POST", "/api/classes", "staff", {**class_payload, "capacity": 31})[0],
            422,
        )
        self.assertEqual(
            self.call("POST", "/api/classes", "staff", {**class_payload, "title": "C" * 101})[0],
            422,
        )
        self.assertEqual(
            self.call(
                "PATCH",
                f"/api/classes/{self.ids['class']}",
                "staff",
                {"capacity": 31},
            )[0],
            422,
        )
        self.assertEqual(
            self.call(
                "PATCH",
                f"/api/classes/{self.ids['class']}",
                "staff",
                {"title": "C" * 101},
            )[0],
            422,
        )
        code, created = self.call("POST", "/api/classes", "staff", class_payload)
        self.assertEqual(code, 201)
        self.assertEqual(created["price"], "3000.00")
        with self.sessions() as db:
            stored_class = db.get(PgClass, created["id"])
            self.assertEqual(stored_class.price, Decimal("3000.00"))
            self.assertIsNone(stored_class.starts_at.tzinfo)
            self.assertIsNone(stored_class.ends_at.tzinfo)

    def test_roles_trainers_and_admin_endpoints(self):
        self.assertEqual(self.call("POST", "/api/trainers", "member", {"full_name": "Other Coach", "specialization": "Yoga", "experience": 2})[0], 403)
        with self.sessions() as db:
            existing_trainer_count = db.query(PgTrainer).count()
        code, unsupported = self.call(
            "POST",
            "/api/trainers",
            "staff",
            {"full_name": "Description Coach", "specialization": "Yoga", "experience": 2, "email": "description@example.test", "description": "Should not be discarded"},
        )
        self.assertEqual(code, 422)
        self.assertIn("no description column", unsupported["detail"])
        with self.sessions() as db:
            self.assertEqual(db.query(PgTrainer).count(), existing_trainer_count)

        code, created = self.call(
            "POST",
            "/api/trainers",
            "staff",
            {"full_name": "Other Coach", "specialization": "Yoga", "experience": 2, "email": "other@example.test", "phone": "123"},
        )
        self.assertEqual(code, 201)
        self.assertEqual(created["experience"], 2)
        code, changed = self.call("PATCH", f"/api/trainers/{created['id']}", "admin", {"experience": 3})
        self.assertEqual(code, 200)
        self.assertEqual(changed["experience"], 3)
        self.assertEqual(self.call("DELETE", f"/api/trainers/{created['id']}", "staff")[0], 204)
        self.assertEqual(self.call("DELETE", f"/api/trainers/{self.ids['trainer']}", "admin")[0], 409)
        self.assertEqual(self.call("GET", "/api/admin/overview", "member")[0], 403)
        self.assertEqual(self.call("GET", "/api/admin/overview", "admin")[0], 200)
        self.assertEqual(self.call("GET", "/api/admin/bookings", "staff")[0], 403)

    def test_class_create_update_and_delete(self):
        starts_at = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
        payload = {
            "title": "Mobility Basics",
            "trainer_id": self.ids["trainer"],
            "starts_at": starts_at,
            "duration_minutes": 45,
            "capacity": 8,
            "price": "1750.00",
        }
        self.assertEqual(self.call("POST", "/api/classes", "member", payload)[0], 403)
        code, created = self.call("POST", "/api/classes", "staff", payload)
        self.assertEqual(code, 201)
        self.assertEqual(created["duration_minutes"], 45)
        self.assertEqual(created["price"], "1750.00")
        self.assertEqual(created["trainer"], "Coach One")

        code, updated = self.call(
            "PATCH", f"/api/classes/{created['id']}", "admin", {"price": "2200.00", "capacity": 10}
        )
        self.assertEqual(code, 200)
        self.assertEqual(updated["price"], "2200.00")
        self.assertEqual(updated["capacity"], 10)
        self.assertEqual(self.call("DELETE", f"/api/classes/{created['id']}", "admin")[0], 204)
        classes = self.call("GET", "/api/classes")[1]
        self.assertNotIn(created["id"], {item["id"] for item in classes})

    def test_admin_booking_list_maps_database_confirmed_status_to_frontend_contract(self):
        with self.sessions() as db:
            db.add(PgBooking(member_id=self.member.id, gym_class_id=self.gym_class.id, status="confirmed"))
            db.commit()

        code, bookings = self.call("GET", "/api/admin/bookings", "admin")
        self.assertEqual(code, 200)
        self.assertEqual(bookings[0]["status"], "booked")

    def test_schedule_booking_capacity_and_cancellation(self):
        code, classes = self.call("GET", "/api/classes?search=strength")
        self.assertEqual(code, 200)
        self.assertEqual(classes[0]["trainer"], "Coach One")
        self.assertEqual(classes[0]["duration_minutes"], 50)
        self.assertEqual(classes[0]["remaining_capacity"], 2)

        code, booking = self.call("POST", f"/api/classes/{self.ids['class']}/book", "member")
        self.assertEqual(code, 201)
        self.assertEqual(booking["status"], "booked")
        with self.sessions() as db:
            saved_booking = db.get(PgBooking, booking["id"])
            self.assertEqual(saved_booking.status, "confirmed")
        self.assertIsNone(booking["created_at"])
        self.assertEqual(self.call("POST", f"/api/classes/{self.ids['class']}/book", "member")[0], 409)
        self.assertEqual(self.call("GET", "/api/me/bookings", "member")[1][0]["id"], booking["id"])

        with self.sessions() as db:
            another_user = PgUser(username="second.member", password_hash="hash", role="member")
            other_profile = PgMember(full_name="Second Member", email="second@example.test", created_at=datetime.now(timezone.utc))
            another_user.member_profiles.append(other_profile)
            db.add(another_user)
            db.commit()
            second_token = create_access_token(another_user.id)[0]
        self.assertEqual(asgi_request(self.app, "POST", f"/api/classes/{self.ids['class']}/book", token=second_token)[0], 201)
        with self.sessions() as db:
            second_class = PgClass(title="Full Class", starts_at=datetime.now(timezone.utc), ends_at=datetime.now(timezone.utc) + timedelta(minutes=45), capacity=1, price=Decimal("0"), trainer_id=self.ids["trainer"])
            db.add(second_class)
            db.commit()
            full_id = second_class.id
        self.assertEqual(self.call("POST", f"/api/classes/{full_id}/book", "member")[0], 201)
        self.assertEqual(asgi_request(self.app, "POST", f"/api/classes/{full_id}/book", token=second_token)[0], 409)
        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")[0], 204)
        with self.sessions() as db:
            saved_booking = db.get(PgBooking, booking["id"])
            self.assertEqual(saved_booking.status, "cancelled")
        code, refreshed = self.call("GET", "/api/classes")
        self.assertEqual(code, 200)
        self.assertEqual(next(item for item in refreshed if item["id"] == self.ids["class"])["remaining_capacity"], 1)

    def test_nullable_postgresql_columns_are_serialized_safely(self):
        with self.sessions() as db:
            class_without_end = PgClass(
                title="No End Time",
                starts_at=datetime.now(timezone.utc),
                ends_at=None,
                capacity=4,
                price=Decimal("3000.00"),
            )
            orphan_payment = PgPayment(
                member_id=self.member.id,
                booking_id=None,
                amount=Decimal("1200.00"),
                currency="KZT",
                method=None,
                status="Pending",
                transaction_reference=None,
                paid_at=None,
                created_at=None,
            )
            legacy_notification = PgNotification(
                user_id=self.member_user.id,
                title="Legacy event",
                message="Old notification without a type or timestamp",
                kind=None,
                is_read=False,
                created_at=None,
            )
            db.add_all([class_without_end, orphan_payment, legacy_notification])
            db.commit()
            class_id = class_without_end.id
            payment_id = orphan_payment.id
            notification_id = legacy_notification.id
            # ORM server defaults omit explicitly None values on INSERT, so use
            # isolated fixture UPDATEs to model rows that predate this adapter.
            db.execute(
                update(PgPayment)
                .where(PgPayment.id == payment_id)
                .values(created_at=None, method=None, booking_id=None)
            )
            db.execute(
                update(PgNotification)
                .where(PgNotification.id == notification_id)
                .values(created_at=None, kind=None)
            )
            db.commit()

        classes = self.call("GET", "/api/classes")[1]
        no_end = next(item for item in classes if item["id"] == class_id)
        self.assertEqual(no_end["duration_minutes"], 0)

        payments = self.call("GET", "/api/admin/payments", "admin")
        self.assertEqual(payments[0], 200)
        orphan = next(item for item in payments[1] if item["id"] == payment_id)
        self.assertIsNone(orphan["booking_id"])
        self.assertIsNone(orphan["class_title"])
        self.assertIsNone(orphan["method"])
        self.assertIsNone(orphan["created_at"])

        notifications = self.call("GET", "/api/notifications/me", "member")
        self.assertEqual(notifications[0], 200)
        legacy = next(item for item in notifications[1] if item["id"] == notification_id)
        self.assertEqual(legacy["kind"], "other")
        self.assertIsNone(legacy["created_at"])

    def test_payments_refunds_and_notification_read_state(self):
        code, booking = self.call("POST", f"/api/classes/{self.ids['class']}/book", "member")
        self.assertEqual(code, 201)
        with self.sessions() as db:
            other_user = PgUser(username="payment.owner.check", password_hash="hash", role="member")
            other_member = PgMember(
                full_name="Other Member",
                email="other-payment@example.test",
                created_at=datetime.now(timezone.utc),
            )
            other_user.member_profiles.append(other_member)
            db.add(other_user)
            db.commit()
            other_token = create_access_token(other_user.id)[0]
        self.assertEqual(
            asgi_request(
                self.app,
                "POST",
                "/api/payments",
                {"booking_id": booking["id"], "method": "card"},
                other_token,
            )[0],
            404,
        )
        code, payment = self.call("POST", "/api/payments", "member", {"booking_id": booking["id"], "method": "kaspi"})
        self.assertEqual(code, 201)
        self.assertEqual(payment["status"], "paid")
        self.assertEqual(self.call("POST", "/api/payments", "member", {"booking_id": booking["id"], "method": "card"})[0], 409)
        self.assertEqual(self.call("GET", "/api/me/payments", "member")[1][0]["payment_status"], "paid")
        self.assertEqual(self.call("GET", "/api/admin/payments", "admin")[0], 200)

        code, notifications = self.call("GET", "/api/notifications/me", "member")
        self.assertEqual(code, 200)
        self.assertTrue({"id", "kind", "class_title", "class_starts_at", "amount", "is_read", "created_at"}.issubset(notifications[0]))
        self.assertEqual(notifications[0]["kind"], "payment_confirmed")
        self.assertEqual(self.call("GET", "/api/notifications/me/unread-count", "member")[1]["unread"], 2)
        notification_id = notifications[0]["id"]
        self.assertEqual(self.call("PATCH", f"/api/notifications/{notification_id}/read", "staff")[0], 404)
        self.assertEqual(self.call("PATCH", f"/api/notifications/{notification_id}/read", "member")[0], 200)

        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")[0], 204)
        with self.sessions() as db:
            refreshed_payment = db.get(PgPayment, payment["id"])
            self.assertEqual(refreshed_payment.status, "refunded")
            self.assertTrue(refreshed_payment.transaction_reference)
            self.assertTrue(db.query(PgNotification).filter_by(kind="booking_cancelled").first())

        code, rebooked = self.call("POST", f"/api/classes/{self.ids['class']}/book", "member")
        self.assertEqual(code, 201)
        code, retry = self.call("POST", "/api/payments", "member", {"booking_id": rebooked["id"], "method": "card"})
        self.assertEqual(code, 201)
        self.assertNotEqual(retry["id"], payment["id"])
        with self.sessions() as db:
            prior_attempt = db.get(PgPayment, payment["id"])
            self.assertEqual(prior_attempt.status, "refunded")
            self.assertEqual(db.query(PgPayment).filter_by(booking_id=rebooked["id"]).count(), 2)

    def test_class_detail_search_filters_and_sorting(self):
        code, detail = self.call("GET", f"/api/classes/{self.ids['class']}")
        self.assertEqual(code, 200)
        self.assertEqual(detail["title"], "Strength Basics")
        self.assertEqual(detail["trainer"], "Coach One")
        self.assertIsNotNone(detail["ends_at"])
        self.assertIsNone(detail["class_type"])

        later_start = datetime.now(timezone.utc) + timedelta(days=3)
        with self.sessions() as db:
            later = PgClass(
                title="Mobility Flow",
                starts_at=later_start,
                ends_at=later_start + timedelta(minutes=40),
                capacity=8,
                price=Decimal("3000.00"),
                trainer_id=self.ids["trainer"],
            )
            db.add(later)
            db.commit()
            later_id = later.id

        code, matches = self.call("GET", "/api/classes?search=coach%20one")
        self.assertEqual(code, 200)
        self.assertEqual({item["id"] for item in matches}, {self.ids["class"], later_id})
        code, filtered = self.call(
            "GET",
            f"/api/classes?starts_on={later_start.date().isoformat()}&trainer_id={self.ids['trainer']}&sort=desc",
        )
        self.assertEqual(code, 200)
        self.assertEqual([item["id"] for item in filtered], [later_id])
        code, descending = self.call("GET", "/api/classes?sort=desc")
        self.assertEqual(code, 200)
        self.assertEqual(descending[0]["id"], later_id)

    def test_payment_history_is_private_and_handles_nullable_fields(self):
        with self.sessions() as db:
            other_user = PgUser(
                username="history.other",
                password_hash=hash_password("otherPass123"),
                role="member",
            )
            other_member = PgMember(
                full_name="Other Member",
                email="other.history@example.test",
                created_at=datetime.now(timezone.utc),
            )
            other_user.member_profiles.append(other_member)
            own_payment = PgPayment(
                member_id=self.member.id,
                booking_id=None,
                amount=Decimal("1800.00"),
                currency="KZT",
                method=None,
                status="Refunded",
                paid_at=None,
                created_at=datetime.now(timezone.utc),
            )
            other_payment = PgPayment(
                member=other_member,
                booking_id=None,
                amount=Decimal("990.00"),
                currency="KZT",
                method="card",
                status="Paid",
                paid_at=None,
                created_at=datetime.now(timezone.utc),
            )
            db.add_all([other_user, own_payment, other_payment])
            db.commit()
            other_user_id = other_user.id
            own_payment_id = own_payment.id
            other_payment_id = other_payment.id
        self.tokens["other"] = create_access_token(other_user_id, {"sv": 0})[0]

        own_code, own_rows = self.call("GET", "/api/me/payment-history", "member")
        other_code, other_rows = self.call("GET", "/api/me/payment-history", "other")
        self.assertEqual(own_code, 200)
        self.assertEqual(other_code, 200)
        self.assertEqual([row["id"] for row in own_rows], [own_payment_id])
        self.assertEqual([row["id"] for row in other_rows], [other_payment_id])
        self.assertIsNone(own_rows[0]["booking_id"])
        self.assertIsNone(own_rows[0]["class_title"])
        self.assertIsNone(own_rows[0]["method"])
        self.assertEqual(own_rows[0]["status"], "refunded")
        self.assertIsNotNone(own_rows[0]["payment_date"])

    def test_feedback_is_authenticated_persisted_and_owner_scoped(self):
        draft = {
            "category": "class",
            "subject": "Schedule question",
            "message": "Please clarify the class start time.",
        }
        self.assertEqual(self.call("POST", "/api/feedback", body=draft)[0], 401)
        self.assertEqual(self.call("GET", "/api/feedback/me")[0], 401)
        self.assertEqual(self.call("POST", "/api/feedback", "member", {**draft, "user_id": self.ids["admin"]})[0], 422)
        self.assertEqual(self.call("POST", "/api/feedback", "member", {**draft, "message": "short"})[0], 422)

        code, own_result = self.call("POST", "/api/feedback", "member", draft)
        self.assertEqual(code, 201)
        self.assertEqual(own_result["status"], "new")
        with self.sessions() as db:
            other_user = PgUser(
                username="feedback.other",
                password_hash=hash_password("otherPass123"),
                role="member",
            )
            other_member = PgMember(
                full_name="Feedback Member",
                email="feedback.other@example.test",
                created_at=datetime.now(timezone.utc),
            )
            other_user.member_profiles.append(other_member)
            db.add(other_user)
            db.commit()
            other_user_id = other_user.id
        self.tokens["feedback-other"] = create_access_token(other_user_id, {"sv": 0})[0]
        other_draft = {**draft, "category": "payment", "subject": "Payment question"}
        code, other_result = asgi_request(
            self.app, "POST", "/api/feedback", other_draft, self.tokens["feedback-other"]
        )
        self.assertEqual(code, 201)

        _, member_feedback = self.call("GET", "/api/feedback/me", "member")
        _, other_feedback = asgi_request(
            self.app, "GET", "/api/feedback/me", token=self.tokens["feedback-other"]
        )
        self.assertEqual([item["id"] for item in member_feedback], [own_result["id"]])
        self.assertEqual([item["id"] for item in other_feedback], [other_result["id"]])
        with self.sessions() as db:
            saved = db.get(PgFeedback, own_result["id"])
            self.assertEqual(saved.user_id, self.ids["member"])

    def test_profile_update_rejects_another_users_identifier(self):
        with self.sessions() as db:
            other = PgUser(username="profile.other", password_hash="hash", role="member")
            other_member = PgMember(
                full_name="Private Profile",
                email="private.profile@example.test",
                created_at=datetime.now(timezone.utc),
            )
            other.member_profiles.append(other_member)
            db.add(other)
            db.commit()
            other_id = other.id
        self.assertEqual(self.call("GET", "/api/auth/me", "member")[1]["id"], self.ids["member"])
        response = self.call(
            "PATCH",
            "/api/auth/me",
            "member",
            {"name": "Changed", "email": "changed@example.test", "user_id": other_id},
        )
        self.assertEqual(response[0], 422)
        with self.sessions() as db:
            unchanged = db.get(PgMember, other_member.id)
            self.assertEqual(unchanged.full_name, "Private Profile")
            self.assertEqual(unchanged.email, "private.profile@example.test")

    def test_password_change_verifies_current_password_and_revokes_old_sessions(self):
        wrong = self.call(
            "POST",
            "/api/auth/change-password",
            "member",
            {"current_password": "wrongPass123", "new_password": "newSecurePass234"},
        )
        self.assertEqual(wrong[0], 400)
        self.assertEqual(
            self.call("POST", "/api/auth/change-password", "member", {
                "current_password": "memberPass123",
                "new_password": "newSecurePass234",
            })[0],
            204,
        )
        self.assertEqual(self.call("GET", "/api/auth/me", "member")[0], 401)
        self.assertEqual(self.call("POST", "/api/auth/login", body={"email": "member@example.test", "password": "memberPass123"})[0], 401)
        login_code, login_result = self.call(
            "POST",
            "/api/auth/login",
            body={"email": "member@example.test", "password": "newSecurePass234"},
        )
        self.assertEqual(login_code, 200)
        me_code, me_result = asgi_request(
            self.app, "GET", "/api/auth/me", token=login_result["access_token"]
        )
        self.assertEqual(me_code, 200)
        self.assertEqual(me_result["id"], self.ids["member"])

    def test_password_change_requires_security_migration_without_changing_password(self):
        with self.engine.begin() as connection:
            connection.exec_driver_sql("DROP TABLE user_security")
        code, result = self.call(
            "POST",
            "/api/auth/change-password",
            "member",
            {"current_password": "memberPass123", "new_password": "newSecurePass234"},
        )
        self.assertEqual(code, 503)
        self.assertIn("additive database migration", result["detail"])
        with self.sessions() as db:
            user = db.get(PgUser, self.ids["member"])
            self.assertTrue(verify_password("memberPass123", user.password_hash))
            self.assertFalse(verify_password("newSecurePass234", user.password_hash))

    def test_account_deactivation_preserves_history_and_blocks_future_login(self):
        with self.sessions() as db:
            booking = PgBooking(
                member_id=self.member.id,
                gym_class_id=self.ids["class"],
                status="confirmed",
            )
            db.add(booking)
            db.flush()
            payment = PgPayment(
                member_id=self.member.id,
                booking_id=booking.id,
                amount=Decimal("2500.00"),
                currency="KZT",
                method=None,
                status="Paid",
                created_at=datetime.now(timezone.utc),
            )
            db.add(payment)
            db.commit()
            booking_id, payment_id = booking.id, payment.id
        wrong = self.call(
            "POST", "/api/auth/deactivate", "member", {"current_password": "wrongPass123"}
        )
        self.assertEqual(wrong[0], 400)
        self.assertEqual(self.call("GET", "/api/auth/me", "member")[0], 200)
        self.assertEqual(
            self.call("POST", "/api/auth/deactivate", "member", {"current_password": "memberPass123"})[0],
            204,
        )
        self.assertEqual(self.call("GET", "/api/auth/me", "member")[0], 401)
        self.assertEqual(
            self.call("POST", "/api/auth/login", body={"email": "member@example.test", "password": "memberPass123"})[0],
            401,
        )
        with self.sessions() as db:
            self.assertIsNotNone(db.get(PgBooking, booking_id))
            self.assertIsNotNone(db.get(PgPayment, payment_id))
            self.assertIsNotNone(db.get(PgUserSecurity, self.ids["member"]).deactivated_at)


if __name__ == "__main__":
    unittest.main()
