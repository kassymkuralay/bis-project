"""PostgreSQL-schema API compatibility tests using an isolated SQLite fixture.

These tests exercise the PostgreSQL table mappings and API adapter without
connecting to the real PostgreSQL database. They do not prove PostgreSQL
locking behavior; that needs a dedicated PostgreSQL test schema.
"""

import os

# Tests import the app module at collection time. Force a local SQLite URL
# before any app/config import, even when the developer's .env points to Supabase.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"

import asyncio
import hashlib
import json
import re
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from app.config import APP_ENV, DATABASE_URL
from sqlalchemy import create_engine, event, func, inspect, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch

from app.auth import get_db
from app.postgres_api import (
    _add_months,
    _member_cancellation_is_open,
    _membership_access_for_date,
    _naive_utc,
    _utc,
    router,
)
from app.postgres_models import (
    PgBooking,
    PgBookingEvent,
    PgBranch,
    PgClass,
    PgClassAttendance,
    PgClassCheckinCode,
    PgClassBookingHold,
    PgClassDetails,
    PgClassReview,
    PgFeedback,
    PgGuestPass,
    PgMember,
    PgMemberConsent,
    PgMembership,
    PgMembershipEvent,
    PgMembershipBookingUsage,
    PgMembershipPlanChange,
    PgMembershipPlan,
    PgNotification,
    PgPayment,
    PgPaymentMethod,
    PgPasswordResetToken,
    PgRevokedToken,
    PgTrainer,
    PgTrainerBranch,
    PgUser,
    PgUserSecurity,
    PostgresBase,
)
from app.security import create_access_token, hash_password, verify_password
from app.time_utils import application_date, application_day_utc_bounds, application_today
from migrations.add_revoked_tokens import MigrationError, validate_test_url
from app.main import (
    app as main_app,
    database_operational_error_handler,
    database_readiness_check,
    lifespan,
)
from app.database import Base
from app.payment_stats import router as payment_stats_router


VISA_CARD = {"card_number": "4242 4242 4242 4242", "expiry": "12/99"}


def asgi_request(app, method: str, url: str, body=None, token: str | None = None, extra_headers=None):
    parsed = urlsplit(url)
    raw_body = b"" if body is None else json.dumps(body).encode()
    headers = [(b"host", b"testserver"), (b"content-type", b"application/json")]
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    headers.extend(extra_headers or [])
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
    if not response_body:
        parsed_body = None
    else:
        try:
            parsed_body = json.loads(response_body)
        except json.JSONDecodeError:
            parsed_body = response_body.decode("utf-8", "replace")
    return start["status"], parsed_body


class PostgresSchemaApiTests(unittest.TestCase):
    def test_test_environment_is_forced_to_local_sqlite(self):
        self.assertEqual(APP_ENV, "test")
        self.assertTrue(DATABASE_URL.startswith("sqlite"))

    def test_week18_guest_pass_migration_is_additive_and_matches_orm_links(self):
        migration = (Path(__file__).parents[1] / "migrations" / "week18_guest_pass_booking_links.sql").read_text()
        sql = re.sub(r"--[^\n]*|/\*.*?\*/", "", migration, flags=re.S)
        self.assertEqual(sql.strip().splitlines()[0], "BEGIN;")
        self.assertEqual(sql.count("COMMIT;"), 1)
        self.assertNotRegex(sql, r"(?i)\b(DROP\s+TABLE|TRUNCATE|DELETE\s+FROM|UPDATE\s+public\.)\b")
        self.assertIn("ADD COLUMN redeemed_by_member_id INTEGER", sql)
        self.assertIn("ADD COLUMN booking_id INTEGER", sql)
        for check in (
            "guest_passes_redemption_link_pair_check",
            "guest_passes_not_self_redeemed_check",
            "guest_passes_booking_redeemed_check",
        ):
            self.assertIn(check, sql)
        self.assertIn("pg_constraint", sql)
        self.assertIn("pg_attribute", sql)
        self.assertIn("pg_policies", sql)
        self.assertIn("ENABLE ROW LEVEL SECURITY", sql)
        self.assertIn("FROM PUBLIC, anon, authenticated", sql)
        self.assertIn("TO postgres", sql)
        self.assertTrue(
            {
                "guest_passes_code_hash_key",
                "guest_passes_redemption_link_pair_check",
                "guest_passes_not_self_redeemed_check",
                "guest_passes_booking_redeemed_check",
            }.issubset({constraint.name for constraint in PgGuestPass.__table__.constraints if constraint.name}),
        )
        foreign_key_targets = {
            (foreign_key.parent.name, foreign_key.column.table.name, foreign_key.column.name)
            for foreign_key in PgGuestPass.__table__.foreign_keys
        }
        self.assertIn(("redeemed_by_member_id", "members", "member_id"), foreign_key_targets)
        self.assertIn(("booking_id", "bookings", "booking_id"), foreign_key_targets)
        self.assertIn("guest_passes_recipient_redeemed_idx", {index.name for index in PgGuestPass.__table__.indexes})
        self.assertIn("guest_passes_booking_id_key", {index.name for index in PgGuestPass.__table__.indexes})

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
        self.assertIsNotNone(PgPayment.__table__.c.payment_date.server_default)
        self.assertEqual(PgPayment.__table__.c.transaction_reference.type.length, 100)
        self.assertEqual(
            next(iter(PgNotification.__table__.c.user_id.foreign_keys)).ondelete,
            "CASCADE",
        )
        self.assertIsNotNone(PgFeedback.__table__.c.feedback_id.identity)
        self.assertFalse(PgFeedback.__table__.c.feedback_id.identity.always)
        self.assertTrue(PgUser.__table__.c.user_id.identity.always)
        self.assertTrue(PgMember.__table__.c.member_id.identity.always)
        self.assertTrue(PgClass.__table__.c.class_id.identity.always)
        self.assertTrue(PgBooking.__table__.c.booking_id.identity.always)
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
        week13 = (Path(__file__).parents[1] / "migrations" / "week13_additive.sql").read_text()
        self.assertIn("CREATE TABLE public.class_booking_holds", week13)
        self.assertIn("REFERENCES public.payments(payment_id) ON DELETE RESTRICT", week13)
        self.assertIn("class_booking_holds_member_class_pending_idx", week13)
        self.assertNotIn("Main Branch", week13)
        self.assertNotRegex(week13, r"(?i)CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS")
        self.assertIn("('Gym Central', 'Dostyk Avenue, Almaty, Kazakhstan', 'Almaty')", week13)
        self.assertIn("('Gym East', 'Al-Farabi Avenue, Almaty, Kazakhstan', 'Almaty')", week13)
        self.assertIn("('Gym West', 'Abay Avenue, Almaty, Kazakhstan', 'Almaty')", week13)
        for mapping in (
            "(1,  'Yoga',               1, 'Gym Central')",
            "(2,  'Pilates',            2, 'Gym East')",
            "(3,  'Strength Training',  3, 'Gym West')",
            "(5,  'Yoga',               1, 'Gym Central')",
            "(9,  'Pilates',            3, 'Gym East')",
            "(7,  'Strength Training',  2, 'Gym West')",
            "(11, 'Cardio',             4, 'Gym Central')",
            "(4,  'Yoga',               1, 'Gym East')",
            "(8,  'Pilates',            3, 'Gym West')",
            "(6,  'Strength Training',  2, 'Gym Central')",
            "(10, 'Cardio',             4, 'Gym East')",
        ):
            self.assertIn(mapping, week13)
        mapping_sql = week13.split("INSERT INTO week13_class_branch_map", 1)[1].split(";", 1)[0]
        parsed_mapping = re.findall(
            r"\(\s*(\d+),\s*'([^']+)',\s*(\d+),\s*'([^']+)'\s*\)", mapping_sql
        )
        self.assertEqual(len(parsed_mapping), 11)
        self.assertEqual(
            {(int(trainer_id), branch_name) for _class_id, _name, trainer_id, branch_name in parsed_mapping},
            {
                (1, "Gym Central"), (1, "Gym East"),
                (2, "Gym Central"), (2, "Gym East"), (2, "Gym West"),
                (3, "Gym East"), (3, "Gym West"),
                (4, "Gym Central"), (4, "Gym East"),
            },
        )
        self.assertIn("SELECT DISTINCT mapped.trainer_id, branch.branch_id", week13)
        self.assertIn("ON COMMIT DROP", week13)
        self.assertEqual(week13.count("BEGIN;"), 1)
        self.assertEqual(week13.count("COMMIT;"), 1)
        self.assertIn("timezone('UTC', CURRENT_TIMESTAMP)", week13)
        self.assertIn("CONSTRAINT membership_plans_duration_check", week13)
        self.assertIn("CONSTRAINT membership_plans_scope_check", week13)
        self.assertNotRegex(week13, r"(?im)^\s*(DROP|TRUNCATE|ALTER|DELETE\s+FROM)\b")
        week12 = (Path(__file__).parents[1] / "migrations" / "week12_additive.sql").read_text()
        self.assertIn("feedback_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY", week12)
        self.assertTrue(PgClassBookingHold.__table__.c.expires_at.type.timezone)
        self.assertIn("class_booking_holds_member_class_pending_idx", {index.name for index in PgClassBookingHold.__table__.indexes})
        week14 = (Path(__file__).parents[1] / "migrations" / "week14_member_features.sql").read_text()
        self.assertIn("CREATE TABLE public.guest_passes", week14)
        self.assertIn("CREATE TABLE public.class_reviews", week14)
        self.assertIn("CREATE TABLE public.booking_events", week14)
        self.assertNotRegex(week14, r"(?i)CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS")
        self.assertIn("code_hash VARCHAR(64) NOT NULL UNIQUE", week14)
        self.assertIn("rating BETWEEN 1 AND 5", week14)
        self.assertIn("'initial-' || booking.booking_id::text", week14)
        self.assertIn("       NULL\nFROM public.bookings AS booking", week14)
        week17 = (Path(__file__).parents[1] / "migrations" / "week17_trainer_review_ratings.sql").read_text()
        self.assertIn("ADD COLUMN trainer_id INTEGER NULL", week17)
        self.assertEqual(week17.count("ADD COLUMN trainer_id INTEGER NULL"), 1)
        self.assertIn("ARRAY['class_attendance', 'class_reviews']", week17)
        self.assertIn("REFERENCES public.trainers(trainer_id)", week17)
        self.assertIn("ON DELETE SET NULL", week17)
        self.assertIn("index_name := target_table || '_trainer_id_idx';", week17)
        self.assertIn("BEGIN;", week17)
        self.assertIn("COMMIT;", week17)
        # ON DELETE SET NULL is the FK behavior when a trainer is deleted in
        # the future; it is not a destructive statement executed by migration.
        self.assertNotRegex(
            week17,
            r"(?im)^\s*(UPDATE\b|DELETE\s+FROM\b|TRUNCATE\b|DROP\b)",
        )
        self.assertEqual(week14.count("BEGIN;"), 1)
        self.assertEqual(week14.count("COMMIT;"), 1)
        self.assertIn("status IN ('confirmed', 'cancelled')", {str(c.sqltext) for c in PgBookingEvent.__table__.constraints if c.__class__.__name__ == "CheckConstraint"})
        self.assertNotRegex(week14, r"(?im)^\s*(DROP|TRUNCATE|ALTER|DELETE\s+FROM)\b")
        self.assertEqual(PgGuestPass.__table__.c.code_hash.type.length, 64)
        self.assertEqual(PgClassReview.__table__.c.rating.type.compile(dialect=postgresql.dialect()), "INTEGER")
        week15 = (Path(__file__).parents[1] / "migrations" / "week15_trainer_attendance.sql").read_text()
        self.assertIn("ALTER TABLE public.users ADD COLUMN trainer_id INTEGER", week15)
        self.assertIn("CREATE TABLE public.class_checkin_codes", week15)
        self.assertIn("CREATE TABLE public.class_attendance", week15)
        self.assertIn("CHECK (role IN ('member', 'trainer', 'staff', 'admin'))", week15)
        self.assertIn("ON DELETE SET NULL", week15)
        self.assertNotRegex(week15, r"(?i)\b(DROP\s+TABLE|TRUNCATE|DELETE\s+FROM|CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS)\b")
        self.assertEqual(week15.count("BEGIN;"), 1)
        self.assertEqual(week15.count("COMMIT;"), 1)
        self.assertIn("users_role_check", week15)
        self.assertIn("class_attendance_locked_until_idx", {index.name for index in PgClassAttendance.__table__.indexes})
        self.assertEqual(PgClassCheckinCode.__table__.c.code.type.length, 6)
        self.assertEqual(PgClassAttendance.__table__.c.failed_attempts.server_default.arg.text, "0")
        self.assertEqual(next(iter(PgUser.__table__.c.trainer_id.foreign_keys)).ondelete, "RESTRICT")
        week15_tables = set(re.findall(r"CREATE TABLE public\.([a-z_]+)", week15, re.I))
        week15_indexes = set(re.findall(r"CREATE (?:UNIQUE )?INDEX ([a-z_]+)", week15, re.I))
        self.assertTrue(week15_tables.issubset(PostgresBase.metadata.tables))
        expected_week15_indexes = {
            index.name for table_name in week15_tables for index in PostgresBase.metadata.tables[table_name].indexes
        }
        self.assertEqual(week15_indexes, expected_week15_indexes)
        for sql_text in (week13, week14):
            created_tables = set(re.findall(r"CREATE TABLE public\.([a-z_]+)", sql_text, re.I))
            migration_indexes = set(re.findall(r"CREATE (?:UNIQUE )?INDEX ([a-z_]+)", sql_text, re.I))
            self.assertTrue(created_tables)
            self.assertTrue(created_tables.issubset(PostgresBase.metadata.tables))
            expected_indexes = {
                index.name
                for table_name in created_tables
                for index in PostgresBase.metadata.tables[table_name].indexes
                if index.name != "memberships_one_pending_or_active_member_idx"
                and index.name not in {"guest_passes_recipient_redeemed_idx", "guest_passes_booking_id_key"}
            }
            self.assertEqual(migration_indexes, expected_indexes)

        week16 = (Path(__file__).parents[1] / "migrations" / "week16_membership_lifecycle.sql").read_text()
        self.assertIn("CREATE TABLE public.membership_cancellation_state", week16)
        self.assertIn("CREATE TABLE public.membership_plan_changes", week16)
        self.assertIn("CREATE TABLE public.membership_events", week16)
        self.assertIn("CREATE TABLE public.membership_booking_event_links", week16)
        self.assertIn("plan_name VARCHAR(120)", week16)
        self.assertIn("payment_id INTEGER UNIQUE", week16)
        self.assertIn("memberships_one_pending_or_active_member_idx", week16)
        self.assertIn("pg_constraint", week16)
        self.assertIn("pg_attribute", week16)
        self.assertIn("actual.is_nullable = required_column.is_nullable", week16)
        self.assertIn("constraint_row.confdeltype::text = required_fk.delete_action", week16)
        self.assertIn("('memberships', 'branch_id', 'branches', 'branch_id', 'r')", week16)
        self.assertIn("membership_plans_duration_check", week16)
        week16_sql = re.sub(r"--[^\n]*|/\*.*?\*/", "", week16, flags=re.S)
        self.assertNotRegex(
            week16_sql,
            r"(?i)\b(DROP\s+TABLE|TRUNCATE(?:\s+TABLE)?\s+(?:[a-z_][\w$]*\.)?\"?[a-z_][\w$]*|DELETE\s+FROM|CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS)\b",
        )
        self.assertEqual(week16.count("BEGIN;"), 1)
        self.assertEqual(week16.count("COMMIT;"), 1)
        week16_tables = set(re.findall(r"CREATE TABLE public\.([a-z_]+)", week16, re.I))
        week16_indexes = set(re.findall(r"CREATE (?:UNIQUE )?INDEX ([a-z_]+)", week16, re.I))
        self.assertTrue(week16_tables.issubset(PostgresBase.metadata.tables))
        week16_expected_indexes = {
            index.name for table_name in week16_tables for index in PostgresBase.metadata.tables[table_name].indexes
        } | {"memberships_one_pending_or_active_member_idx"}
        self.assertEqual(week16_indexes, week16_expected_indexes)

    def test_application_timestamps_round_trip_using_utc_policy(self):
        source = datetime(2026, 1, 2, 3, 4, tzinfo=timezone(timedelta(hours=3)))
        stored = _naive_utc(source)
        self.assertEqual(stored, datetime(2026, 1, 2, 0, 4))
        self.assertIsNone(stored.tzinfo)
        self.assertEqual(_utc(stored), datetime(2026, 1, 2, 0, 4, tzinfo=timezone.utc))

    def test_membership_dates_are_inclusive_and_scheduled_months_clamp_like_backend_policy(self):
        start = date(2026, 12, 3)
        current_end = _add_months(start, 1)
        self.assertEqual(current_end, date(2027, 1, 3))
        self.assertEqual(_add_months(date(2027, 1, 31), 1), date(2027, 2, 28))
        with self.sessions() as db:
            current_plan = PgMembershipPlan(
                name="Inclusive Current Test Plan", price=Decimal("1000.00"), duration_months=1,
                access_scope="all_branches", is_active=True,
            )
            scheduled_plan = PgMembershipPlan(
                name="Inclusive Scheduled Test Plan", price=Decimal("1500.00"), duration_months=1,
                access_scope="single_branch", is_active=True,
            )
            db.add_all([current_plan, scheduled_plan])
            db.flush()
            membership = PgMembership(
                member_id=self.member.id, plan_id=current_plan.id, access_scope="all_branches",
                branch_id=None, start_date=start, end_date=current_end, status="active",
            )
            db.add(membership)
            db.flush()
            change = PgMembershipPlanChange(
                membership_id=membership.id, target_plan_id=scheduled_plan.id,
                target_access_scope="single_branch", target_branch_id=self.branch.id,
                effective_on=date(2027, 1, 4), status="scheduled",
                operation_key="inclusive-boundary-plan-change",
            )
            db.add(change)
            db.flush()

            self.assertEqual(_membership_access_for_date(db, membership, date(2027, 1, 3))[0].id, current_plan.id)
            self.assertEqual(_membership_access_for_date(db, membership, date(2027, 1, 4))[0].id, scheduled_plan.id)
            self.assertEqual(_membership_access_for_date(db, membership, date(2027, 2, 4))[0].id, scheduled_plan.id)
            self.assertIsNone(_membership_access_for_date(db, membership, date(2027, 2, 5)))

    def test_admin_class_create_and_edit_are_visible_to_member_and_assigned_trainer(self):
        starts_at = (datetime.now(timezone.utc) + timedelta(days=4)).replace(microsecond=0)
        payload = {
            "title": "Cross-role Created Class", "trainer_id": self.ids["trainer"],
            "starts_at": starts_at.isoformat(), "duration_minutes": 45, "capacity": 8,
            "price": "0.00", "branch_id": self.ids["branch"], "class_type": "Strength",
        }
        self.assertEqual(self.call("POST", "/api/classes", "member", payload)[0], 403)
        create_status, created = self.call("POST", "/api/classes", "admin", payload)
        self.assertEqual(create_status, 201, created)
        class_id = created["id"]
        self.assertEqual((created["trainer_id"], created["branch_id"], created["remaining_capacity"]), (self.ids["trainer"], self.ids["branch"], 8))

        update_status, updated = self.call("PATCH", f"/api/classes/{class_id}", "admin", {
            "title": "Cross-role Edited Class", "capacity": 7,
        })
        self.assertEqual(update_status, 200, updated)
        member_status, schedule = self.call("GET", "/api/classes?search=Cross-role Edited", "member")
        self.assertEqual(member_status, 200)
        visible = next(item for item in schedule if item["id"] == class_id)
        self.assertEqual((visible["title"], visible["capacity"], visible["trainer_id"]), ("Cross-role Edited Class", 7, self.ids["trainer"]))
        trainer_status, dashboard = self.call("GET", "/api/trainer/dashboard", "trainer")
        self.assertEqual(trainer_status, 200)
        trainer_class = next(item for item in dashboard["upcoming_classes"] if item["class_id"] == class_id)
        self.assertEqual((trainer_class["class_name"], trainer_class["capacity"], trainer_class["booked_count"]), ("Cross-role Edited Class", 7, 0))

    def test_paid_booking_cancellation_refund_capacity_history_and_admin_statistics_refresh(self):
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.starts_at = _naive_utc(datetime.now(timezone.utc) + timedelta(days=2))
            gym_class.ends_at = gym_class.starts_at + timedelta(minutes=50)
            gym_class.capacity = 1
            gym_class.price = Decimal("2500.00")
            db.commit()
        method_status, method = self.call("POST", "/api/me/payment-methods", "member", VISA_CARD)
        self.assertEqual(method_status, 201)
        path = f"/api/classes/{self.ids['class']}"
        payment_status, receipt_data = self.call(
            "POST", path + "/checkout", "member", {"payment_method_id": method["id"]}
        )
        self.assertEqual(payment_status, 201, receipt_data)
        self.assertEqual((receipt_data["status"], receipt_data["amount"], receipt_data["class_title"]), ("paid", "2500.00", "Strength Basics"))
        self.assertGreater(receipt_data["id"], 0)
        self.assertIsNotNone(receipt_data["paid_at"])
        booking_id = receipt_data["booking_id"]
        payment_id = receipt_data["id"]

        # Every subsequent API call uses a fresh request/session, as after UI navigation or refresh.
        member_payments = self.call("GET", "/api/me/payments", "member")[1]
        self.assertEqual((member_payments[0]["booking_id"], member_payments[0]["payment_status"], member_payments[0]["price"]), (booking_id, "paid", "2500.00"))
        payment_history = self.call("GET", "/api/me/payment-history", "member")[1]
        self.assertEqual((payment_history[0]["id"], payment_history[0]["status"], payment_history[0]["amount"]), (payment_id, "paid", "2500.00"))
        self.assertEqual(payment_history[0]["payment_date"], receipt_data["paid_at"])
        self.assertEqual(self.call("GET", "/api/me/payment-history", "staff")[0], 403)
        self.assertEqual(self.call("GET", "/api/admin/payment-stats", "member")[0], 403)
        stats_status, paid_stats = self.call("GET", "/api/admin/payment-stats?days=30&tz_offset_minutes=300", "admin")
        self.assertEqual(stats_status, 200)
        self.assertEqual((paid_stats["totals"]["paid_count"], paid_stats["totals"]["revenue"]), (1, "2500.00"))
        self.assertEqual(self.call("POST", path + "/checkout", "member", {"payment_method_id": method["id"]})[0], 409)
        self.assertEqual(self.call("GET", path, "member")[1]["remaining_capacity"], 0)
        trainer_view = self.call("GET", "/api/trainer/dashboard", "trainer")[1]
        trainer_session = next(item for item in trainer_view["upcoming_classes"] if item["class_id"] == self.ids["class"])
        self.assertEqual((trainer_session["booked_count"], trainer_session["participants"][0]["booking_id"]), (1, booking_id))
        admin_bookings = self.call("GET", "/api/admin/bookings?status=booked", "admin")[1]
        self.assertIn(booking_id, {item["id"] for item in admin_bookings})

        cancel_status, _ = self.call("DELETE", path + "/booking", "member")
        self.assertEqual(cancel_status, 204)
        self.assertEqual(self.call("GET", path, "member")[1]["remaining_capacity"], 1)
        self.assertEqual(self.call("GET", "/api/me/bookings/history", "member")[1][0]["status"], "cancelled")
        refreshed_history = self.call("GET", "/api/me/payment-history", "member")[1]
        self.assertEqual((refreshed_history[0]["id"], refreshed_history[0]["status"]), (payment_id, "refunded"))
        self.assertEqual(self.call("GET", "/api/me/payments", "member")[1], [])
        trainer_after_cancel = self.call("GET", "/api/trainer/dashboard", "trainer")[1]
        removed = next(item for item in trainer_after_cancel["upcoming_classes"] if item["class_id"] == self.ids["class"])
        self.assertEqual((removed["booked_count"], removed["participants"]), (0, []))
        cancelled_admin_rows = self.call("GET", "/api/admin/bookings?status=cancelled", "admin")[1]
        self.assertIn(booking_id, {item["id"] for item in cancelled_admin_rows})
        refunded_stats = self.call("GET", "/api/admin/payment-stats?days=30&tz_offset_minutes=300", "admin")[1]
        self.assertEqual((refunded_stats["totals"]["paid_count"], refunded_stats["totals"]["refunded_count"], refunded_stats["totals"]["refunded_amount"]), (0, 1, "2500.00"))
        with self.sessions() as db:
            self.assertEqual(db.get(PgBooking, booking_id).status, "cancelled")
            self.assertEqual(db.get(PgPayment, payment_id).status, "refunded")
            self.assertEqual(db.query(PgPayment).filter_by(booking_id=booking_id).count(), 1)

    def test_membership_purchase_upgrade_booking_history_and_admin_view_stay_consistent(self):
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.starts_at = _naive_utc(datetime.now(timezone.utc) + timedelta(days=2))
            gym_class.ends_at = gym_class.starts_at + timedelta(minutes=50)
            gym_class.price = Decimal("2500.00")
            db.commit()
        _, base_plan = self.call("POST", "/api/membership-plans", "admin", {
            "plan_name": "Cross-role Membership Base", "price": "1000.00", "duration_months": 1,
            "access_scope": "all_branches", "is_active": True,
        })
        purchase_status, purchase = self.call(
            "POST", f"/api/membership-plans/{base_plan['id']}/checkout", "member",
            {"payment_method": "apple_pay", "operation_key": "cross-role-purchase-0001"},
        )
        self.assertEqual(purchase_status, 201, purchase)
        membership_id = purchase["membership_id"]
        self.assertGreater(purchase["payment_id"], 0)
        active_memberships = self.call("GET", "/api/me/memberships", "member")[1]
        current = next(item for item in active_memberships if item["id"] == membership_id)
        self.assertEqual(current["status"], "active")
        self.assertLessEqual(current["start_date"], current["end_date"])
        membership_payment = next(item for item in self.call("GET", "/api/me/payment-history", "member")[1] if item["id"] == purchase["payment_id"])
        self.assertEqual((membership_payment["membership_name"], membership_payment["status"]), (base_plan["plan_name"], "paid"))
        self.assertEqual(membership_payment["amount"], "1000.00")
        self.assertIsNotNone(membership_payment["payment_date"])

        book_status, booking = self.call(
            "POST", f"/api/classes/{self.ids['class']}/book", "member", {"membership_id": membership_id}
        )
        self.assertEqual(book_status, 201, booking)
        self.assertEqual(booking["booking_type"], "membership")
        active_payment_rows = self.call("GET", "/api/me/payments", "member")[1]
        included = next(item for item in active_payment_rows if item["booking_id"] == booking["id"])
        self.assertEqual((included["payment_status"], included["price"]), ("included", "0"))
        self.assertEqual(self.call("GET", "/api/me/membership-history", "member")[1][0]["event_type"], "purchased")
        admin_memberships = self.call("GET", "/api/admin/memberships", "admin")[1]
        self.assertEqual(next(item for item in admin_memberships if item["id"] == membership_id)["plan_id"], base_plan["id"])

        _, upgrade_plan = self.call("POST", "/api/membership-plans", "staff", {
            "plan_name": "Cross-role Membership Plus", "price": "3000.00", "duration_months": 1,
            "access_scope": "all_branches", "is_active": True,
        })
        upgrade_status, upgrade = self.call(
            "POST", f"/api/me/memberships/{membership_id}/change", "member",
            {"target_plan_id": upgrade_plan["id"], "operation_key": "cross-role-upgrade-0001", "payment_method": "apple_pay"},
        )
        self.assertEqual(upgrade_status, 200, upgrade)
        self.assertEqual(upgrade["action"], "upgraded")
        refreshed_history = self.call("GET", "/api/me/membership-history", "member")[1]
        self.assertIn("upgraded", {item["event_type"] for item in refreshed_history})
        admin_current = next(item for item in self.call("GET", "/api/admin/memberships", "admin")[1] if item["id"] == membership_id)
        self.assertEqual(admin_current["plan_id"], upgrade_plan["id"])
        with self.sessions() as db:
            saved_membership = db.get(PgMembership, membership_id)
            self.assertEqual(saved_membership.plan_id, upgrade_plan["id"])
            self.assertEqual(db.get(PgPayment, upgrade["payment_id"]).status, "paid")
            self.assertEqual(db.query(PgPayment).filter_by(booking_id=booking["id"]).count(), 0)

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

    def test_database_readiness_check_is_generic_and_does_not_expose_connection_errors(self):
        liveness_status, liveness_body = asgi_request(main_app, "GET", "/api/health")
        self.assertEqual(liveness_status, 200)
        self.assertEqual(liveness_body, {"status": "ok"})

        class ReadySession:
            def __init__(self):
                self.statements = []

            def execute(self, statement):
                self.statements.append(str(statement))

        ready_session = ReadySession()
        with patch("app.main.engine") as postgres_engine:
            postgres_engine.dialect.name = "postgresql"
            self.assertEqual(
                database_readiness_check(ready_session),
                {"status": "ready", "database": "ready"},
            )
        self.assertEqual(
            ready_session.statements,
            ["SELECT set_config('statement_timeout', '1000ms', true)"],
        )

    def test_dropped_database_connection_returns_safe_retryable_status(self):
        from sqlalchemy.exc import OperationalError

        request = Request({
            "type": "http",
            "method": "GET",
            "path": "/api/classes",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 1234),
            "http_version": "1.1",
        })
        error = OperationalError(
            "SELECT ...",
            {},
            RuntimeError("server closed connection unexpectedly"),
            connection_invalidated=True,
        )
        response = database_operational_error_handler(request, error)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            json.loads(response.body),
            {"detail": "The database connection is temporarily unavailable. Please retry."},
        )

        # SQLAlchemy connection failures are the only errors translated to a
        # safe readiness response; a test below checks the exact public detail.
        from sqlalchemy.exc import OperationalError

        class UnavailableSession:
            def __init__(self):
                self.rolled_back = False

            def execute(self, _statement):
                raise OperationalError("SELECT 1", {}, RuntimeError("private connection detail"))

            def rollback(self):
                self.rolled_back = True

        unavailable = UnavailableSession()
        with self.assertRaises(HTTPException) as caught:
            database_readiness_check(unavailable)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail, "Database is unavailable.")
        self.assertTrue(unavailable.rolled_back)

    def test_cors_preflight_allows_frontend_put_requests(self):
        origin = next(iter(main_app.user_middleware)).kwargs["allow_origins"][0]
        status_code, _ = asgi_request(
            main_app,
            "OPTIONS",
            "/api/me/bookings/1/review",
            extra_headers=[
                (b"origin", origin.encode()),
                (b"access-control-request-method", b"PUT"),
                (b"access-control-request-headers", b"authorization,content-type"),
            ],
        )
        self.assertEqual(status_code, 200)

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        path = str(Path(self.temp_dir.name) / "pg_schema_test.sqlite")
        self.engine = create_engine(f"sqlite:///{path}")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
            # Emulate PostgreSQL's timezone('UTC', CURRENT_TIMESTAMP) default
            # for these schema-adapter tests; SQLite has no timezone() builtin.
            connection.create_function("timezone", 2, lambda _zone, value: value)

        PostgresBase.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.include_router(payment_stats_router)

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
            self.branch = PgBranch(name="Main Test Branch", is_active=True, facilities=[])
            db.add_all([self.member_user, self.staff_user, self.admin_user, self.trainer, self.branch])
            db.flush()
            self.trainer_user = PgUser(
                username="coach.one",
                password_hash=hash_password("coachPass123"),
                role="trainer",
                trainer_id=self.trainer.id,
            )
            db.add(self.trainer_user)
            self.gym_class = PgClass(
                title="Strength Basics",
                starts_at=datetime.now(timezone.utc) + timedelta(days=1),
                ends_at=datetime.now(timezone.utc) + timedelta(days=1, minutes=50),
                capacity=2,
                price=Decimal("2500.00"),
                trainer_id=self.trainer.id,
            )
            db.add(self.gym_class)
            db.flush()
            db.add(PgClassDetails(class_id=self.gym_class.id, branch_id=self.branch.id, class_type="Strength"))
            db.add(PgTrainerBranch(trainer_id=self.trainer.id, branch_id=self.branch.id))
            db.commit()
            self.ids = {
                "member": self.member_user.id,
                "staff": self.staff_user.id,
                "admin": self.admin_user.id,
                "class": self.gym_class.id,
                "trainer": self.trainer.id,
                "trainer_user": self.trainer_user.id,
                "branch": self.branch.id,
            }
        self.tokens = {role: create_access_token(self.ids[role])[0] for role in ("member", "staff", "admin")}
        self.tokens["trainer"] = create_access_token(self.ids["trainer_user"])[0]

    def tearDown(self):
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def call(self, method, path, role=None, body=None):
        token = self.tokens.get(role) if role else None
        return asgi_request(self.app, method, path, body, token)

    def give_active_membership(self, member_id: int, label: str = "Guest Pass Test") -> int:
        today = application_today()
        with self.sessions() as db:
            plan = PgMembershipPlan(
                name=f"{label} Plan",
                price=Decimal("1000.00"),
                duration_months=1,
                access_scope="all_branches",
                is_active=True,
            )
            db.add(plan)
            db.flush()
            membership = PgMembership(
                member_id=member_id,
                plan_id=plan.id,
                access_scope="all_branches",
                branch_id=None,
                start_date=today,
                end_date=today + timedelta(days=30),
                status="active",
            )
            db.add(membership)
            db.commit()
            return membership.id

    def test_class_schedule_uses_one_data_query_for_related_details(self):
        with self.sessions() as db:
            for index in range(2):
                trainer = PgTrainer(
                    full_name=f"Coach {index + 2}",
                    email=f"coach{index + 2}@example.test",
                    specialization="Mobility",
                    experience=3,
                )
                db.add(trainer)
                db.flush()
                db.add(PgClass(
                    title=f"Mobility {index + 1}",
                    starts_at=self.gym_class.starts_at + timedelta(hours=index + 1),
                    ends_at=self.gym_class.ends_at + timedelta(hours=index + 1),
                    capacity=8,
                    price=Decimal("2500.00"),
                    trainer_id=trainer.id,
                ))
            db.commit()

        statements = []

        def record_select(_connection, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", record_select)
        try:
            status_code, classes = self.call("GET", "/api/classes")
        finally:
            event.remove(self.engine, "before_cursor_execute", record_select)

        self.assertEqual(status_code, 200)
        self.assertEqual(len(classes), 3)
        class_queries = [statement for statement in statements if "FROM classes" in statement]
        self.assertEqual(len(class_queries), 1)
        self.assertIn("JOIN trainers", class_queries[0])
        self.assertIn("bookings", class_queries[0])
        self.assertIn("class_reviews", class_queries[0])
        self.assertIn("class_details", class_queries[0])
        self.assertLessEqual(len(statements), 2)  # one catalog check plus one joined schedule query

    def test_membership_and_payment_history_lists_use_batched_relationship_queries(self):
        with self.sessions() as db:
            plan = PgMembershipPlan(
                name="Query Count Test Plan", price=Decimal("1000.00"),
                duration_months=1, access_scope="all_branches", is_active=True,
            )
            db.add(plan)
            db.flush()
            now = datetime.now(timezone.utc)
            for index in range(6):
                payment = PgPayment(
                    member_id=self.member.id, amount=Decimal("1000.00"), currency="KZT",
                    method="Visa", status="Paid", transaction_reference=f"query-test-{index}",
                    paid_at=now, created_at=now,
                )
                db.add(payment)
                db.flush()
                db.add(PgMembership(
                    member_id=self.member.id, plan_id=plan.id, access_scope="all_branches",
                    status="cancelled", start_date=date.today(), end_date=date.today(),
                    payment_id=payment.id,
                ))
            db.commit()

        statements = []

        def record_select(_connection, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", record_select)
        try:
            membership_status, memberships = self.call("GET", "/api/me/memberships", "member")
            self.assertEqual(membership_status, 200)
            self.assertEqual(len(memberships), 6)
            membership_queries = [sql for sql in statements if "FROM memberships" in sql]
            self.assertEqual(len(membership_queries), 2)
            combined_membership_query = next(sql for sql in membership_queries if "membership_plans" in sql and "branches" in sql)
            self.assertIn("branches", combined_membership_query)

            statements.clear()
            history_status, history = self.call("GET", "/api/me/payment-history", "member")
            self.assertEqual(history_status, 200)
            self.assertEqual(len(history), 6)
            self.assertTrue(all(item["membership_name"] == "Query Count Test Plan" for item in history))
            membership_queries = [sql for sql in statements if "FROM memberships" in sql]
            self.assertEqual(len(membership_queries), 1)
            self.assertIn("membership_plans", membership_queries[0])
        finally:
            event.remove(self.engine, "before_cursor_execute", record_select)

    def test_registration_login_profile_and_logout(self):
        payload = {
            "name": "New Member", "email": "new.member@example.test", "password": "strongPass123",
            "date_of_birth": "1999-03-04", "terms_accepted": True, "privacy_accepted": True,
            "role": "trainer", "trainer_id": 1,
        }
        code, result = self.call("POST", "/api/auth/register", body=payload)
        self.assertEqual(code, 201)
        self.assertTrue(result["access_token"])
        self.assertTrue(result["user"]["username"].startswith("new.member-"))
        self.assertEqual(result["user"]["role"], "member")
        self.assertIsNone(result["user"]["trainer_id"])
        with self.sessions() as db:
            created_member = db.scalar(
                select(PgMember).where(PgMember.email == payload["email"])
            )
            self.assertIsNone(created_member.created_at.tzinfo)
            consent = db.get(PgMemberConsent, created_member.id)
            self.assertIsNotNone(consent.terms_accepted_at)
            self.assertIsNotNone(consent.privacy_accepted_at)
            self.assertFalse(consent.marketing_opt_in)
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

    def test_admin_must_explicitly_link_a_trainer_account_and_only_admin_can_assign_it(self):
        with self.sessions() as db:
            candidate = PgTrainer(
                full_name="Coach Two", email="coach.two@example.test", specialization="Pilates", experience=3
            )
            db.add(candidate)
            db.commit()
            candidate_id = candidate.id
        payload = {
            "name": "Ignored display name", "email": "not-a-trainer@example.test",
            "password": "strongPass123", "role": "trainer", "trainer_id": candidate_id,
        }
        self.assertEqual(self.call("POST", "/api/admin/users", "staff", payload)[0], 403)
        status_code, result = self.call("POST", "/api/admin/users", "admin", payload)
        self.assertEqual(status_code, 201)
        self.assertEqual(result["role"], "trainer")
        self.assertEqual(result["trainer_id"], candidate_id)
        self.assertEqual(result["name"], "Coach Two")
        self.assertEqual(result["email"], "coach.two@example.test")
        trainer_email_login, trainer_email_result = self.call(
            "POST", "/api/auth/login",
            body={"email": "coach.two@example.test", "password": payload["password"]},
        )
        self.assertEqual(trainer_email_login, 200)
        self.assertEqual(trainer_email_result["user"]["role"], "trainer")
        self.assertEqual(trainer_email_result["user"]["trainer_id"], candidate_id)
        trainer_username_login, trainer_username_result = self.call(
            "POST", "/api/auth/login",
            body={"email": result["username"], "password": payload["password"]},
        )
        self.assertEqual(trainer_username_login, 200)
        self.assertEqual(trainer_username_result["user"]["id"], result["id"])
        self.assertEqual(self.call("POST", "/api/admin/users", "admin", payload)[0], 409)
        trainer_user_id = result["id"]
        self.assertEqual(self.call("PATCH", f"/api/admin/users/{trainer_user_id}", "admin", {"role": "staff"})[0], 200)
        with self.sessions() as db:
            self.assertIsNone(db.get(PgUser, trainer_user_id).trainer_id)
        status_code, linked_member = self.call(
            "PATCH", f"/api/admin/users/{self.ids['member']}", "admin",
            {"role": "trainer", "trainer_id": candidate_id},
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(linked_member["name"], "Coach Two")
        self.assertEqual(self.call("GET", "/api/me/bookings", "member")[0], 401)
        login_status, signed_in = self.call("POST", "/api/auth/login", body={"email": "existing.member", "password": "memberPass123"})
        self.assertEqual(login_status, 200)
        member_token = signed_in["access_token"]
        self.assertEqual(asgi_request(self.app, "GET", "/api/me/bookings", token=member_token)[0], 403)

    def test_admin_created_member_trainer_staff_and_admin_accounts_complete_auth_lifecycle(self):
        accounts = [
            {
                "name": "Created Member",
                "email": "created.member@example.test",
                "password": "MemberPass123",
                "role": "member",
            },
            {
                "name": "Created Trainer",
                "email": "created.trainer@example.test",
                "password": "TrainerPass123",
                "role": "trainer",
            },
            {
                "name": "Created Staff",
                "email": "created.staff@example.test",
                "password": "StaffPass123",
                "role": "staff",
            },
            {
                "name": "Created Admin",
                "email": "created.admin@example.test",
                "password": "AdminPass123",
                "role": "admin",
            },
        ]
        with self.sessions() as db:
            trainer_record = PgTrainer(
                full_name="Created Trainer",
                email="created.trainer@example.test",
                specialization="Yoga",
                experience=4,
            )
            db.add(trainer_record)
            db.flush()
            trainer_id = trainer_record.id
            assigned_class = PgClass(
                title="Created Trainer Class",
                starts_at=datetime.now(timezone.utc) + timedelta(days=7),
                ends_at=datetime.now(timezone.utc) + timedelta(days=7, minutes=45),
                capacity=8,
                price=Decimal("0.00"),
                trainer_id=trainer_id,
            )
            db.add(assigned_class)
            db.flush()
            db.add(PgClassDetails(
                class_id=assigned_class.id,
                branch_id=self.branch.id,
                class_type="Yoga",
            ))
            db.add(PgTrainerBranch(trainer_id=trainer_id, branch_id=self.branch.id))
            db.commit()
            assigned_class_id = assigned_class.id
        next(account for account in accounts if account["role"] == "trainer")["trainer_id"] = trainer_id

        for account in accounts:
            with self.subTest(role=account["role"]):
                status_code, created = self.call("POST", "/api/admin/users", "admin", account)
                self.assertEqual(status_code, 201)
                self.assertEqual(created["role"], account["role"])
                self.assertNotIn("password_hash", created)
                if account["role"] == "trainer":
                    self.assertEqual(created["trainer_id"], trainer_id)

                with self.sessions() as db:
                    persisted = db.get(PgUser, created["id"])
                    self.assertIsNotNone(persisted)
                    self.assertNotEqual(persisted.password_hash, account["password"])
                    self.assertTrue(verify_password(account["password"], persisted.password_hash))
                    if account["role"] == "member":
                        profile = db.scalar(select(PgMember).where(PgMember.user_id == persisted.id))
                        self.assertIsNotNone(profile)
                        self.assertEqual(profile.full_name, account["name"])
                        self.assertEqual(profile.email, account["email"])
                    elif account["role"] == "trainer":
                        self.assertEqual(persisted.trainer_id, trainer_id)
                        self.assertEqual(persisted.trainer_record.email, account["email"])
                    elif account["role"] == "staff":
                        self.assertEqual(persisted.role, "staff")
                        self.assertIsNone(persisted.trainer_id)
                        self.assertEqual(persisted.member_profiles, [])
                    else:
                        self.assertEqual(persisted.role, "admin")

                self.assertEqual(
                    self.call("POST", "/api/auth/login", body={
                        "email": account["email"], "password": "WrongPass123",
                    })[0],
                    401,
                )
                identifier = (
                    account["email"] if account["role"] in {"member", "trainer"}
                    else created["username"]
                )
                login_status, signed_in = self.call(
                    "POST", "/api/auth/login", body={
                        "email": identifier, "password": account["password"],
                    },
                )
                self.assertEqual(login_status, 200)
                self.assertEqual(signed_in["user"]["role"], account["role"])
                token = signed_in["access_token"]

                if account["role"] in {"staff", "admin"}:
                    # Admin-created Staff/Admin identity emails are used only
                    # to derive the generated username; the existing users
                    # table has no email column for these account types.
                    self.assertEqual(
                        self.call("POST", "/api/auth/login", body={
                            "email": account["email"], "password": account["password"],
                        })[0],
                        401,
                    )
                self.assertEqual(asgi_request(self.app, "POST", "/api/auth/logout", token=token)[0], 204)
                relogin_status, relogged = self.call(
                    "POST", "/api/auth/login", body={
                        "email": identifier, "password": account["password"],
                    },
                )
                self.assertEqual(relogin_status, 200)
                token = relogged["access_token"]

                # A second authenticated request simulates a fresh page load
                # after signing in; the account and role must still resolve.
                me_status, me = asgi_request(self.app, "GET", "/api/auth/me", token=token)
                self.assertEqual(me_status, 200)
                self.assertEqual(me["role"], account["role"])
                if account["role"] == "member":
                    self.assertEqual(me["email"], account["email"])
                    self.assertEqual(asgi_request(self.app, "GET", "/api/me/bookings", token=token)[0], 200)
                    self.assertEqual(asgi_request(self.app, "GET", "/api/admin/users", token=token)[0], 403)
                elif account["role"] == "trainer":
                    self.assertEqual(me["trainer_id"], trainer_id)
                    dashboard_status, dashboard = asgi_request(
                        self.app, "GET", "/api/trainer/dashboard", token=token
                    )
                    self.assertEqual(dashboard_status, 200)
                    trainer_classes = dashboard["upcoming_classes"] + dashboard["past_classes"]
                    self.assertIn(assigned_class_id, {item["class_id"] for item in trainer_classes})
                    self.assertEqual(asgi_request(self.app, "GET", "/api/admin/users", token=token)[0], 403)
                elif account["role"] == "staff":
                    self.assertEqual(asgi_request(self.app, "GET", "/api/manage/branches", token=token)[0], 200)
                    self.assertEqual(asgi_request(self.app, "GET", "/api/admin/users", token=token)[0], 403)
                    self.assertEqual(asgi_request(self.app, "GET", "/api/admin/overview", token=token)[0], 403)
                else:
                    self.assertEqual(asgi_request(self.app, "GET", "/api/admin/users", token=token)[0], 200)
                    self.assertEqual(asgi_request(self.app, "GET", "/api/admin/overview", token=token)[0], 200)

    def test_admin_account_creation_rejects_passwords_without_letters_and_digits(self):
        payload = {
            "name": "Weak Password User",
            "email": "weak.password@example.test",
            "password": "onlylettersAA",
            "role": "admin",
        }
        self.assertEqual(self.call("POST", "/api/admin/users", "admin", payload)[0], 422)
        payload["email"] = "weak.password2@example.test"
        payload["password"] = "123456789012"
        self.assertEqual(self.call("POST", "/api/admin/users", "admin", payload)[0], 422)
        payload["name"] = "   "
        payload["email"] = "weak.password3@example.test"
        payload["password"] = "StrongPass123"
        self.assertEqual(self.call("POST", "/api/admin/users", "admin", payload)[0], 422)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(PgUser).where(PgUser.username.like("weak.password%"))))

    def test_trainer_dashboard_is_scoped_and_shows_participant_attendance(self):
        with self.sessions() as db:
            active_booking = PgBooking(member_id=self.member.id, gym_class_id=self.gym_class.id, status="confirmed")
            other_trainer = PgTrainer(
                full_name="Coach Elsewhere", email="elsewhere@example.test", specialization="Yoga", experience=2
            )
            db.add_all([active_booking, other_trainer])
            db.flush()
            other_class = PgClass(
                title="Private Other Class", starts_at=datetime.now(timezone.utc) + timedelta(days=2),
                ends_at=datetime.now(timezone.utc) + timedelta(days=2, minutes=40), capacity=5,
                price=Decimal("3000.00"), trainer_id=other_trainer.id,
            )
            db.add(other_class)
            db.flush()
            db.add(PgClassDetails(class_id=other_class.id, branch_id=self.branch.id, class_type="Yoga"))
            past_class = PgClass(
                title="Completed Session", starts_at=datetime.now(timezone.utc) - timedelta(days=2),
                ends_at=datetime.now(timezone.utc) - timedelta(days=2) + timedelta(minutes=40),
                capacity=5, price=Decimal("3000.00"), trainer_id=self.trainer.id,
            )
            db.add(past_class)
            db.flush()
            db.add_all([
                PgClassDetails(class_id=past_class.id, branch_id=self.branch.id, class_type="Strength"),
                PgBooking(member_id=self.member.id, gym_class_id=past_class.id, status="confirmed"),
            ])
            db.commit()
            booking_id = active_booking.id
            other_class_id = other_class.id
            past_class_id = past_class.id
        status_code, result = self.call("GET", "/api/trainer/dashboard", "trainer")
        self.assertEqual(status_code, 200)
        sessions = result["upcoming_classes"] + result["past_classes"]
        self.assertEqual({item["class_id"] for item in sessions}, {self.ids["class"], past_class_id})
        row = sessions[0]
        self.assertEqual(row["booked_count"], 1)
        self.assertEqual(row["available_seats"], 1)
        self.assertEqual(row["participants"][0]["member_name"], "Test Member")
        self.assertEqual(row["participants"][0]["booking_id"], booking_id)
        self.assertEqual(row["participants"][0]["status"], "not_checked_in")
        past_row = next(item for item in result["past_classes"] if item["class_id"] == past_class_id)
        self.assertEqual(past_row["participants"][0]["status"], "no_show")
        with self.sessions() as db:
            self.assertIsNone(db.get(PgClassAttendance, past_row["participants"][0]["booking_id"]))
        self.assertEqual(self.call("GET", "/api/trainer/dashboard", "member")[0], 403)
        staff_status, staff_dashboard = self.call("GET", "/api/trainer/dashboard", "staff")
        self.assertEqual(staff_status, 200)
        staff_sessions = staff_dashboard["upcoming_classes"] + staff_dashboard["past_classes"]
        staff_row = next(item for item in staff_sessions if item["class_id"] == self.ids["class"])
        self.assertEqual(staff_row["participants"][0]["member_name"], "Test Member")
        self.assertFalse(staff_row["can_view_check_in_code"])
        self.assertFalse(staff_row["can_mark_attendance"])
        admin_status, admin_dashboard = self.call("GET", "/api/trainer/dashboard", "admin")
        self.assertEqual(admin_status, 200)
        self.assertGreaterEqual(len(admin_dashboard["upcoming_classes"]), 2)
        self.assertEqual(self.call("POST", f"/api/trainer/classes/{other_class_id}/check-in-code", "trainer")[0], 404)
        self.assertEqual(
            self.call("POST", f"/api/trainer/classes/{self.ids['class']}/check-in-code", "staff")[0],
            403,
        )
        self.assertEqual(
            self.call("POST", f"/api/trainer/classes/{self.ids['class']}/check-in-code", "admin")[0],
            403,
        )

    def test_manual_attendance_is_limited_to_the_class_trainer_and_admin(self):
        with self.sessions() as db:
            now = datetime.now(timezone.utc)
            started = PgClass(
                title="Running Session", starts_at=now - timedelta(minutes=5),
                ends_at=now + timedelta(minutes=40), capacity=5,
                price=Decimal("3000.00"), trainer_id=self.trainer.id,
            )
            db.add(started)
            db.flush()
            booking = PgBooking(member_id=self.member.id, gym_class_id=started.id, status="confirmed")
            future = PgBooking(member_id=self.member.id, gym_class_id=self.gym_class.id, status="confirmed")
            db.add_all([PgClassDetails(class_id=started.id, branch_id=self.branch.id, class_type="Strength"), booking, future])
            db.commit()
            path = f"/api/trainer/classes/{started.id}/attendance/{booking.id}"
            future_path = f"/api/trainer/classes/{self.gym_class.id}/attendance/{future.id}"
        for role in ("member", "staff", "trainer"):
            self.assertEqual(self.call("PUT", path, role, {"status": "attended"})[0], 403)
        for status in ("attended", "not_checked_in"):
            code, row = self.call("PUT", path, "admin", {"status": status})
            self.assertEqual((code, row["status"]), (200, status))
        with self.sessions() as db:
            snapshot = db.get(PgClassAttendance, booking.id)
            self.assertEqual(snapshot.trainer_id, self.trainer.id)
        self.assertEqual(self.call("PUT", future_path, "trainer", {"status": "attended"})[0], 403)

    def test_repeating_attended_does_not_infer_legacy_trainer_snapshot(self):
        """A current trainer assignment cannot be retroactively applied to old attendance."""
        with self.sessions() as db:
            now = datetime.now(timezone.utc)
            replacement = PgTrainer(
                full_name="Replacement Attendance Trainer",
                email="replacement-attendance@example.test",
                specialization="Strength",
                experience=5,
            )
            db.add(replacement)
            db.flush()
            gym_class = PgClass(
                title="Legacy Attendance Session",
                starts_at=now - timedelta(minutes=5),
                ends_at=now + timedelta(minutes=40),
                capacity=5,
                price=Decimal("3000.00"),
                trainer_id=replacement.id,
            )
            db.add(gym_class)
            db.flush()
            booking = PgBooking(member_id=self.member.id, gym_class_id=gym_class.id, status="confirmed")
            db.add(booking)
            db.flush()
            db.add(PgClassAttendance(
                booking_id=booking.id,
                status="attended",
                checked_in_at=now - timedelta(minutes=2),
                trainer_id=None,
            ))
            db.commit()
            class_id, booking_id = gym_class.id, booking.id

        code, response = self.call(
            "PUT",
            f"/api/trainer/classes/{class_id}/attendance/{booking_id}",
            "admin",
            {"status": "attended"},
        )
        self.assertEqual((code, response["status"]), (200, "attended"))
        with self.sessions() as db:
            attendance = db.get(PgClassAttendance, booking_id)
            self.assertIsNone(attendance.trainer_id)

    def test_trainer_dashboard_query_count_does_not_grow_per_class(self):
        with self.sessions() as db:
            now = datetime.now(timezone.utc)
            extra_classes = [
                PgClass(
                    title=f"Trainer Dashboard Session {index}",
                    starts_at=now + timedelta(days=index + 2),
                    ends_at=now + timedelta(days=index + 2, minutes=45),
                    capacity=12,
                    price=Decimal("3000.00"),
                    trainer_id=self.trainer.id,
                )
                for index in range(15)
            ]
            db.add_all(extra_classes)
            db.flush()
            db.add_all([
                PgClassDetails(class_id=item.id, branch_id=self.branch.id, class_type="Strength")
                for item in extra_classes
            ])
            db.commit()

        select_count = 0

        def count_selects(_connection, _cursor, statement, _parameters, _context, _executemany):
            nonlocal select_count
            if statement.lstrip().upper().startswith("SELECT"):
                select_count += 1

        event.listen(self.engine, "before_cursor_execute", count_selects)
        try:
            status_code, result = self.call("GET", "/api/trainer/dashboard", "trainer")
        finally:
            event.remove(self.engine, "before_cursor_execute", count_selects)

        self.assertEqual(status_code, 200)
        self.assertEqual(len(result["upcoming_classes"]), 16)
        # Authentication, classes, batched class details/branches, bookings,
        # and attendance should remain bounded as the trainer adds sessions.
        self.assertLess(select_count, 20, f"Dashboard used {select_count} SELECT statements")

    def test_trainer_code_window_and_member_checkin_success_duplicate_and_ownership(self):
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            now = datetime.now(timezone.utc)
            gym_class.starts_at = now + timedelta(minutes=5)
            gym_class.ends_at = now + timedelta(minutes=55)
            booking = PgBooking(member_id=self.member.id, gym_class_id=gym_class.id, status="confirmed")
            db.add(booking)
            db.commit()
            booking_id = booking.id
        code_status, code_result = self.call(
            "POST", f"/api/trainer/classes/{self.ids['class']}/check-in-code", "trainer"
        )
        self.assertEqual(code_status, 200)
        self.assertRegex(code_result["code"], r"^[0-9]{6}$")
        self.assertEqual(self.call("POST", f"/api/trainer/classes/{self.ids['class']}/check-in-code", "member")[0], 403)
        checkin_status, checkin_result = self.call(
            "POST", f"/api/me/bookings/{booking_id}/check-in", "member", {"code": code_result["code"]}
        )
        self.assertEqual(checkin_status, 200)
        self.assertEqual(checkin_result["status"], "attended")
        with self.sessions() as db:
            attendance_record = db.get(PgClassAttendance, booking_id)
            self.assertEqual(attendance_record.trainer_id, self.ids["trainer"])
        self.assertEqual(self.call("POST", f"/api/me/bookings/{booking_id}/check-in", "member", {"code": code_result["code"]})[0], 409)
        status_code, attendance = self.call("GET", "/api/me/attendance", "member")
        self.assertEqual(status_code, 200)
        self.assertEqual(next(item for item in attendance if item["booking_id"] == booking_id)["status"], "attended")
        with self.sessions() as db:
            other = PgUser(username="attendance.other", password_hash=hash_password("otherPass123"), role="member")
            other_profile = PgMember(full_name="Other Member", email="attendance.other@example.test")
            other.member_profiles.append(other_profile)
            db.add(other)
            db.commit()
            other_token = create_access_token(other.id)[0]
        self.assertEqual(asgi_request(
            self.app, "POST", f"/api/me/bookings/{booking_id}/check-in", {"code": code_result["code"]}, other_token
        )[0], 404)

    def test_member_trainer_staff_admin_booking_attendance_and_review_journey(self):
        now = datetime.now(timezone.utc)
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.title = "Cross-role Workflow Class"
            gym_class.price = Decimal("0.00")
            gym_class.capacity = 2
            gym_class.starts_at = _naive_utc(now + timedelta(minutes=5))
            gym_class.ends_at = _naive_utc(now + timedelta(minutes=55))
            other_user = PgUser(username="workflow.member", password_hash="hash", role="member")
            other_member = PgMember(full_name="Workflow Member", email="workflow-member@example.test")
            other_user.member_profiles.append(other_member)
            db.add(other_user)
            db.commit()
            class_id = gym_class.id
            other_user_id = other_user.id
        self.tokens["workflow_member"] = create_access_token(other_user_id)[0]

        # Member booking appears in the real schedule and the Trainer's roster.
        schedule_status, schedule = self.call("GET", "/api/classes?search=Cross-role", "member")
        self.assertEqual(schedule_status, 200)
        self.assertEqual(schedule[0]["title"], "Cross-role Workflow Class")
        first_code, first_booking = self.call("POST", f"/api/classes/{class_id}/book", "member")
        second_code, second_booking = asgi_request(
            self.app, "POST", f"/api/classes/{class_id}/book", token=self.tokens["workflow_member"]
        )
        self.assertEqual((first_code, second_code), (201, 201))
        trainer_status, trainer_view = self.call("GET", "/api/trainer/dashboard", "trainer")
        self.assertEqual(trainer_status, 200)
        trainer_session = next(item for item in trainer_view["upcoming_classes"] if item["class_id"] == class_id)
        self.assertEqual((trainer_session["booked_count"], trainer_session["available_seats"]), (2, 0))
        self.assertEqual({item["member_name"] for item in trainer_session["participants"]}, {"Test Member", "Workflow Member"})
        staff_status, staff_view = self.call("GET", "/api/trainer/dashboard", "staff")
        self.assertEqual(staff_status, 200)
        staff_session = next(item for item in staff_view["upcoming_classes"] if item["class_id"] == class_id)
        self.assertFalse(staff_session["can_mark_attendance"])

        admin_code_status, _ = self.call("POST", f"/api/trainer/classes/{class_id}/check-in-code", "admin")
        self.assertEqual(admin_code_status, 403)
        trainer_code_status, trainer_code = self.call("POST", f"/api/trainer/classes/{class_id}/check-in-code", "trainer")
        self.assertEqual(trainer_code_status, 200)
        self.assertRegex(trainer_code["code"], r"^[0-9]{6}$")
        checkin_status, checkin = self.call(
            "POST", f"/api/me/bookings/{first_booking['id']}/check-in", "member", {"code": trainer_code["code"]}
        )
        self.assertEqual((checkin_status, checkin["status"]), (200, "attended"))
        self.assertEqual(self.call("POST", f"/api/me/bookings/{first_booking['id']}/check-in", "member", {"code": trainer_code["code"]})[0], 409)
        member_attendance_status, member_attendance = self.call("GET", "/api/me/attendance", "member")
        self.assertEqual(member_attendance_status, 200)
        self.assertEqual(next(item for item in member_attendance if item["booking_id"] == first_booking["id"])["status"], "attended")
        booking_history = self.call("GET", "/api/me/bookings/history", "member")[1]
        self.assertIn(first_booking["id"], {item["booking_id"] for item in booking_history})
        self.assertEqual(
            self.call("PUT", f"/api/trainer/classes/{class_id}/attendance/{first_booking['id']}", "staff", {"status": "attended"})[0],
            403,
        )

        # Once the session ends, the second participant is a derived no-show;
        # no attendance row is fabricated. Only Admin may correct attendance.
        with self.sessions() as db:
            gym_class = db.get(PgClass, class_id)
            gym_class.starts_at = _naive_utc(now - timedelta(minutes=50))
            gym_class.ends_at = _naive_utc(now - timedelta(minutes=5))
            db.commit()
        self.assertEqual(self.call("DELETE", f"/api/classes/{class_id}/booking", "member")[0], 409)
        trainer_status, trainer_view = self.call("GET", "/api/trainer/dashboard", "trainer")
        self.assertEqual(trainer_status, 200)
        past_session = next(item for item in trainer_view["past_classes"] if item["class_id"] == class_id)
        statuses = {item["booking_id"]: item["status"] for item in past_session["participants"]}
        self.assertEqual(statuses[first_booking["id"]], "attended")
        self.assertEqual(statuses[second_booking["id"]], "no_show")
        with self.sessions() as db:
            self.assertIsNone(db.get(PgClassAttendance, second_booking["id"]))
            self.assertEqual(db.get(PgBooking, first_booking["id"]).status, "confirmed")
        staff_status, staff_view = self.call("GET", "/api/trainer/dashboard", "staff")
        self.assertEqual(staff_status, 200)
        staff_past = next(item for item in staff_view["past_classes"] if item["class_id"] == class_id)
        self.assertEqual({item["status"] for item in staff_past["participants"]}, {"attended", "no_show"})
        admin_status, admin_view = self.call("GET", "/api/trainer/dashboard", "admin")
        self.assertEqual(admin_status, 200)
        admin_past = next(item for item in admin_view["past_classes"] if item["class_id"] == class_id)
        self.assertEqual(admin_past["attended_count"], 1)

        trainer_correction_status, _ = self.call(
            "PUT", f"/api/trainer/classes/{class_id}/attendance/{first_booking['id']}", "trainer",
            {"status": "not_checked_in"},
        )
        self.assertEqual(trainer_correction_status, 403)
        correction_status, corrected = self.call(
            "PUT", f"/api/trainer/classes/{class_id}/attendance/{first_booking['id']}", "admin",
            {"status": "not_checked_in"},
        )
        self.assertEqual((correction_status, corrected["status"]), (200, "no_show"))
        restore_status, restored = self.call(
            "PUT", f"/api/trainer/classes/{class_id}/attendance/{first_booking['id']}", "admin",
            {"status": "attended"},
        )
        self.assertEqual((restore_status, restored["status"]), (200, "attended"))

        reviewable_status, reviewable = self.call("GET", "/api/me/reviewable-classes", "member")
        self.assertEqual(reviewable_status, 200)
        self.assertIn(first_booking["id"], {row["booking_id"] for row in reviewable})
        self.assertNotIn(second_booking["id"], {row["booking_id"] for row in reviewable})
        review_status, review = self.call(
            "PUT", f"/api/me/bookings/{first_booking['id']}/review", "member",
            {"rating": 5, "comment": "Cross-role flow check"},
        )
        self.assertEqual((review_status, review["rating"]), (200, 5))
        detail_reviews_status, detail_reviews = self.call("GET", f"/api/classes/{class_id}/reviews")
        self.assertEqual(detail_reviews_status, 200)
        self.assertEqual(next(item for item in detail_reviews if item["id"] == review["id"])["rating"], 5)
        self.assertEqual(self.call(
            "PUT", f"/api/me/bookings/{first_booking['id']}/review", "workflow_member",
            {"rating": 4, "comment": "Not the owner"},
        )[0], 404)

    def test_checkin_rejects_expired_codes_and_locks_after_five_wrong_attempts(self):
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            now = datetime.now(timezone.utc)
            gym_class.starts_at = now - timedelta(minutes=16)
            gym_class.ends_at = now + timedelta(minutes=34)
            booking = PgBooking(member_id=self.member.id, gym_class_id=gym_class.id, status="confirmed")
            db.add(booking)
            db.commit()
            booking_id = booking.id
        self.assertEqual(self.call("POST", f"/api/trainer/classes/{self.ids['class']}/check-in-code", "trainer")[0], 409)
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            now = datetime.now(timezone.utc)
            gym_class.starts_at = now + timedelta(minutes=5)
            gym_class.ends_at = now + timedelta(minutes=55)
            db.add(PgClassCheckinCode(class_id=gym_class.id, code="123456", generated_by_user_id=self.ids["trainer_user"], generated_at=now))
            db.commit()
        attempts = [self.call("POST", f"/api/me/bookings/{booking_id}/check-in", "member", {"code": "000000"})[0] for _ in range(5)]
        self.assertEqual(attempts, [422, 422, 422, 422, 429])
        with self.sessions() as db:
            record = db.get(PgClassAttendance, booking_id)
            self.assertEqual(record.failed_attempts, 5)
            self.assertIsNotNone(record.locked_until)
        self.assertEqual(self.call("POST", f"/api/me/bookings/{booking_id}/check-in", "member", {"code": "123456"})[0], 429)

    def test_database_field_limits_and_class_price_default(self):
        too_long_member_email = "u" * 145 + "@x.com"
        registration = {"name": "Member Name", "email": "good@example.test", "password": "validPass123", "date_of_birth": "1998-01-01", "terms_accepted": True, "privacy_accepted": True}
        self.assertEqual(self.call("POST", "/api/auth/register", body={**registration, "terms_accepted": False})[0], 422)
        self.assertEqual(self.call("POST", "/api/auth/register", body={**registration, "date_of_birth": "2999-01-01"})[0], 422)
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
            "branch_id": self.ids["branch"],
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
            "branch_id": self.ids["branch"],
        }
        self.assertEqual(self.call("POST", "/api/classes", "member", payload)[0], 403)
        missing_branch_payload = {key: value for key, value in payload.items() if key != "branch_id"}
        self.assertEqual(self.call("POST", "/api/classes", "staff", missing_branch_payload)[0], 422)
        code, created = self.call("POST", "/api/classes", "staff", payload)
        self.assertEqual(code, 201)
        self.assertEqual(created["duration_minutes"], 45)
        self.assertEqual(created["price"], "1750.00")
        self.assertEqual(created["trainer"], "Coach One")

        other_branch = PgBranch(name="Other Test Branch", is_active=True, facilities=[])
        with self.sessions() as db:
            db.add(other_branch)
            db.commit()
            other_branch_id = other_branch.id
        unassigned_payload = {**payload, "title": "Unassigned Trainer Class", "branch_id": other_branch_id}
        unassigned_code, unassigned_error = self.call("POST", "/api/classes", "staff", unassigned_payload)
        self.assertEqual(unassigned_code, 422)
        self.assertIn("Assign this trainer", unassigned_error["detail"])
        self.assertEqual(
            self.call("PATCH", f"/api/classes/{created['id']}", "staff", {"branch_id": other_branch_id})[0],
            422,
        )
        assign_code, assignments = self.call(
            "PATCH", f"/api/trainers/{self.ids['trainer']}/branches", "staff",
            {"branch_ids": [self.ids["branch"], other_branch_id]},
        )
        self.assertEqual(assign_code, 200)
        self.assertEqual({item["id"] for item in assignments}, {self.ids["branch"], other_branch_id})
        moved_code, moved = self.call(
            "PATCH", f"/api/classes/{created['id']}", "staff", {"branch_id": other_branch_id},
        )
        self.assertEqual(moved_code, 200)
        self.assertEqual(moved["branch_id"], other_branch_id)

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
        # Exercise the no-charge booking path here. Priced classes require a
        # checkout hold and a verified provider webhook instead.
        with self.sessions() as db:
            db.get(PgClass, self.ids["class"]).price = Decimal("0")
            db.commit()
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
            second_class = PgClass(title="Full Class", starts_at=datetime.now(timezone.utc) + timedelta(days=1), ends_at=datetime.now(timezone.utc) + timedelta(days=1, minutes=45), capacity=1, price=Decimal("0"), trainer_id=self.ids["trainer"])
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

    def test_member_cancellation_closes_at_class_start_without_mutating_booking_or_payment(self):
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.price = Decimal("2500.00")
            now = datetime.now(timezone.utc)
            gym_class.starts_at = _naive_utc(now - timedelta(seconds=1))
            gym_class.ends_at = _naive_utc(now + timedelta(minutes=49))
            booking = PgBooking(member_id=self.member.id, gym_class_id=gym_class.id, status="confirmed")
            db.add(booking)
            db.flush()
            payment = PgPayment(
                member_id=self.member.id, booking_id=booking.id, amount=Decimal("2500.00"),
                currency="KZT", method="Visa", status="paid",
                transaction_reference="cutoff-test-payment", created_at=now,
            )
            db.add(payment)
            db.commit()
            booking_id, payment_id = booking.id, payment.id
            event_count = db.query(PgBookingEvent).filter_by(booking_id=booking_id).count()

        scheduled_start = datetime(2030, 1, 2, 10, 0, tzinfo=timezone.utc)
        self.assertTrue(_member_cancellation_is_open(scheduled_start, scheduled_start - timedelta(microseconds=1)))
        self.assertFalse(_member_cancellation_is_open(scheduled_start, scheduled_start))
        self.assertFalse(_member_cancellation_is_open(scheduled_start, scheduled_start + timedelta(microseconds=1)))

        member_result = self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")
        self.assertEqual(member_result[0], 409)
        self.assertIn("before the class starts", member_result[1]["detail"])
        # The member route remains separate from staff/admin management access.
        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "staff")[0], 403)
        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "admin")[0], 403)
        with self.sessions() as db:
            self.assertEqual(db.get(PgBooking, booking_id).status, "confirmed")
            self.assertEqual(db.get(PgPayment, payment_id).status, "paid")
            self.assertEqual(db.query(PgBookingEvent).filter_by(booking_id=booking_id).count(), event_count)
        class_status, class_data = self.call("GET", f"/api/classes/{self.ids['class']}")
        self.assertEqual(class_status, 200)
        self.assertEqual(class_data["remaining_capacity"], 1)

    def test_booking_history_includes_cancellations_and_is_owner_scoped(self):
        with self.sessions() as db:
            cancelled = PgBooking(
                member_id=self.member.id,
                gym_class_id=self.gym_class.id,
                status="cancelled",
            )
            next_class = PgClass(
                title="Member History Class",
                starts_at=datetime.now(timezone.utc) + timedelta(days=2),
                ends_at=datetime.now(timezone.utc) + timedelta(days=2, minutes=45),
                capacity=4,
                price=Decimal("0"),
            )
            other_user = PgUser(username="history.other", password_hash="hash", role="member")
            other_member = PgMember(full_name="Other History", email="history-other@example.test")
            other_user.member_profiles.append(other_member)
            db.add_all([cancelled, next_class, other_user])
            db.flush()
            active = PgBooking(member_id=self.member.id, gym_class_id=next_class.id, status="confirmed")
            other_booking = PgBooking(member_id=other_member.id, gym_class_id=next_class.id, status="confirmed")
            db.add_all([active, other_booking])
            db.commit()

        code, history = self.call("GET", "/api/me/bookings/history", "member")
        self.assertEqual(code, 200)
        self.assertEqual({item["status"] for item in history}, {"booked", "cancelled"})
        self.assertEqual(len(history), 2)
        active_rows = self.call("GET", "/api/me/bookings", "member")
        self.assertEqual(active_rows[0], 200)
        self.assertEqual(len(active_rows[1]), 1)
        self.assertEqual(active_rows[1][0]["status"], "booked")
        self.assertEqual(self.call("GET", "/api/me/bookings/history")[0], 401)

    def test_rebooking_preserves_each_booking_state_change(self):
        with self.sessions() as db:
            db.get(PgClass, self.ids["class"]).price = Decimal("0")
            db.commit()
        first_code, first = self.call("POST", f"/api/classes/{self.ids['class']}/book", "member")
        self.assertEqual(first_code, 201)
        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")[0], 204)
        second_code, second = self.call("POST", f"/api/classes/{self.ids['class']}/book", "member")
        self.assertEqual(second_code, 201)
        self.assertEqual(second["id"], first["id"])
        code, events = self.call("GET", "/api/me/bookings/history", "member")
        self.assertEqual(code, 200)
        self.assertEqual([item["status"] for item in events], ["booked", "cancelled", "booked"])
        self.assertEqual({item["booking_id"] for item in events}, {first["id"]})
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(PgBookingEvent.id))), 3)

    def test_admin_can_deactivate_and_reactivate_without_erasing_member_history(self):
        with self.sessions() as db:
            user = PgUser(
                username="managed.member",
                password_hash=hash_password("memberPass123"),
                role="member",
            )
            member = PgMember(full_name="Managed Member", email="managed@example.test")
            user.member_profiles.append(member)
            db.add(user)
            db.flush()
            booking = PgBooking(member_id=member.id, gym_class_id=self.gym_class.id, status="cancelled")
            db.add(booking)
            db.flush()
            payment = PgPayment(
                member_id=member.id,
                booking_id=booking.id,
                amount=Decimal("2500.00"),
                currency="KZT",
                method="card",
                status="refunded",
            )
            db.add(payment)
            db.commit()
            user_id = user.id
            old_token = create_access_token(user_id)[0]

        self.assertEqual(
            self.call("PATCH", f"/api/admin/users/{user_id}/status", "staff", {"is_active": False})[0],
            403,
        )
        code, deactivated = self.call(
            "PATCH", f"/api/admin/users/{user_id}/status", "admin", {"is_active": False}
        )
        self.assertEqual(code, 200)
        self.assertFalse(deactivated["is_active"])
        self.assertEqual(asgi_request(self.app, "GET", "/api/auth/me", token=old_token)[0], 401)
        self.assertEqual(
            self.call("POST", "/api/auth/login", body={"email": "managed@example.test", "password": "memberPass123"})[0],
            401,
        )
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(PgBooking.id)).where(PgBooking.member_id == member.id)), 1)
            self.assertEqual(db.scalar(select(func.count(PgPayment.id)).where(PgPayment.member_id == member.id)), 1)

        code, active = self.call(
            "PATCH", f"/api/admin/users/{user_id}/status", "admin", {"is_active": True}
        )
        self.assertEqual(code, 200)
        self.assertTrue(active["is_active"])
        login_code, login = self.call(
            "POST", "/api/auth/login", body={"email": "managed@example.test", "password": "memberPass123"}
        )
        self.assertEqual(login_code, 200)
        self.assertTrue(login["access_token"])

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
                .values(created_at=None, method=None, booking_id=None, paid_at=None)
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

    def test_demo_payment_methods_payment_refund_and_history(self):
        method_code, method = self.call("POST", "/api/me/payment-methods", "member", VISA_CARD)
        self.assertEqual(method_code, 201)
        self.assertEqual(method["provider"], "demo")
        self.assertEqual(method["brand"], "Visa")
        self.assertEqual(method["last4"], "4242")
        self.assertNotIn("card_number", method)
        self.assertNotIn("expiry", method)
        self.assertNotIn("cvv", method)
        self.assertEqual(self.call("GET", "/api/me/payment-methods", "member")[1][0]["id"], method["id"])
        self.assertEqual(self.call("GET", "/api/me/payment-methods", "staff")[0], 403)

        with self.sessions() as db:
            other_user = PgUser(username="payment.owner.check", password_hash=hash_password("otherPass123"), role="member")
            other_member = PgMember(full_name="Other Member", email="other-payment@example.test")
            other_user.member_profiles.append(other_member)
            db.add(other_user)
            db.commit()
            other_token = create_access_token(other_user.id)[0]
        self.assertEqual(asgi_request(self.app, "GET", "/api/me/payment-methods", token=other_token)[1], [])
        self.assertEqual(asgi_request(self.app, "DELETE", f"/api/me/payment-methods/{method['id']}", token=other_token)[0], 404)

        with self.sessions() as db:
            booking = PgBooking(member_id=self.ids["member"], gym_class_id=self.ids["class"], status="confirmed")
            db.add(booking)
            db.commit()
            booking_id = booking.id
        payload = {"booking_id": booking_id, "payment_method_id": method["id"]}
        paid_code, paid = self.call("POST", "/api/payments/checkout", "member", payload)
        self.assertEqual(paid_code, 201)
        self.assertEqual(paid["status"], "paid")
        self.assertEqual(paid["method"], "Visa")
        self.assertEqual(paid["booking_id"], booking_id)
        self.assertEqual(self.call("POST", "/api/payments/checkout", "member", payload)[0], 409)
        self.assertEqual(asgi_request(self.app, "GET", "/api/me/payment-history", token=other_token)[1], [])

        code, history = self.call("GET", "/api/me/payment-history", "member")
        self.assertEqual(code, 200)
        self.assertEqual(history[0]["status"], "paid")
        self.assertEqual(history[0]["method"], "Visa")
        self.assertEqual(self.call("GET", "/api/admin/payments", "admin")[0], 200)
        self.assertEqual(self.call("GET", "/api/notifications/me", "member")[0], 200)
        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")[0], 204)
        with self.sessions() as db:
            refreshed_payment = db.get(PgPayment, paid["id"])
            self.assertEqual(refreshed_payment.status, "refunded")
            self.assertTrue(refreshed_payment.transaction_reference.startswith("demo-payment-"))
            self.assertTrue(db.query(PgNotification).filter_by(kind="payment_refunded").first())
            self.assertEqual(db.get(PgBooking, booking_id).status, "cancelled")
        self.assertEqual(self.call("GET", f"/api/classes/{self.ids['class']}")[1]["remaining_capacity"], 2)

        # The same unique booking row can be reactivated; each successful demo
        # retry gets its own immutable payment-history row.
        new_paid_code, new_paid = self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {"payment_method_id": method["id"]})
        self.assertEqual(new_paid_code, 201)
        self.assertEqual(new_paid["status"], "paid")
        self.assertNotEqual(new_paid["id"], paid["id"])
        self.assertEqual(self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {"payment_method_id": method["id"]})[0], 409)
        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")[0], 204)
        self.assertEqual(self.call("DELETE", f"/api/me/payment-methods/{method['id']}", "member")[0], 204)
        self.assertEqual(self.call("GET", "/api/me/payment-methods", "member")[1], [])
        retained_history = self.call("GET", "/api/me/payment-history", "member")[1]
        self.assertEqual({item["id"] for item in retained_history}, {paid["id"], new_paid["id"]})
        with self.sessions() as db:
            self.assertFalse(db.get(PgPaymentMethod, method["id"]).is_active)
            self.assertEqual(db.query(PgPayment).filter_by(member_id=self.ids["member"]).count(), 2)

    def test_visa_validation_saves_only_last_four_and_never_echoes_card_input(self):
        code, method = self.call("POST", "/api/me/payment-methods", "member", VISA_CARD)
        self.assertEqual(code, 201)
        with self.sessions() as db:
            stored = db.get(PgPaymentMethod, method["id"])
            self.assertEqual(stored.brand, "Visa")
            self.assertEqual(stored.last4, "4242")
            self.assertNotIn("4242424242424242", stored.provider_method_reference)
            self.assertFalse({"card_number", "expiry", "cvv"} & set(PgPaymentMethod.__table__.columns.keys()))
            self.assertEqual(db.query(PgPaymentMethod).count(), 1)

        invalid_payloads = [
            {"card_number": "4000000000000002", "expiry": "12/99"},
            {"card_number": "4242 4242 4242 4242", "expiry": "01/20"},
            {**VISA_CARD, "cvv": "123"},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload_keys=sorted(payload)):
                status, body = self.call("POST", "/api/me/payment-methods", "member", payload)
                self.assertEqual(status, 422)
                self.assertNotIn("4242424242424242", json.dumps(body))
                self.assertNotIn("4000000000000002", json.dumps(body))
                self.assertNotIn("123", json.dumps(body))
        with self.sessions() as db:
            self.assertEqual(db.query(PgPaymentMethod).count(), 1)

    def test_apple_pay_confirms_class_booking_and_refunds_on_cancellation(self):
        code, payment = self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {"payment_method": "apple_pay"})
        self.assertEqual(code, 201)
        self.assertEqual(payment["status"], "paid")
        self.assertEqual(payment["method"], "Apple Pay")
        # The persisted state is confirmed; the existing API contract exposes
        # active bookings as "booked" for frontend compatibility.
        self.assertEqual(self.call("GET", "/api/me/bookings", "member")[1][0]["status"], "booked")
        with self.sessions() as db:
            self.assertEqual(db.get(PgBooking, payment["booking_id"]).status, "confirmed")
        self.assertEqual(self.call("GET", f"/api/classes/{self.ids['class']}")[1]["remaining_capacity"], 1)
        self.assertEqual(self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {"payment_method": "apple_pay"})[0], 409)
        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")[0], 204)
        with self.sessions() as db:
            self.assertEqual(db.get(PgPayment, payment["id"]).status, "refunded")
            self.assertEqual(db.query(PgPaymentMethod).filter_by(member_id=self.ids["member"]).count(), 0)
            self.assertEqual(db.get(PgBooking, payment["booking_id"]).status, "cancelled")
        self.assertEqual(self.call("GET", f"/api/classes/{self.ids['class']}")[1]["remaining_capacity"], 2)

    def test_apple_pay_pays_existing_booking_and_paid_membership_without_saved_card(self):
        with self.sessions() as db:
            booking = PgBooking(member_id=self.ids["member"], gym_class_id=self.ids["class"], status="confirmed")
            db.add(booking)
            db.commit()
            booking_id = booking.id
        code, payment = self.call("POST", "/api/payments/checkout", "member", {
            "booking_id": booking_id,
            "payment_method": "apple_pay",
        })
        self.assertEqual(code, 201)
        self.assertEqual(payment["method"], "Apple Pay")
        self.assertEqual(payment["status"], "paid")
        self.assertEqual(self.call("POST", "/api/payments/checkout", "member", {
            "booking_id": booking_id,
            "payment_method": "apple_pay",
        })[0], 409)

        plan_code, plan = self.call("POST", "/api/membership-plans", "staff", {
            "plan_name": "Apple Pay Membership Test",
            "price": "4000",
            "duration_months": 1,
            "access_scope": "all_branches",
            "is_active": True,
        })
        self.assertEqual(plan_code, 201)
        checkout_code, membership = self.call(
            "POST", f"/api/membership-plans/{plan['id']}/checkout", "member", {"payment_method": "apple_pay"}
        )
        self.assertEqual(checkout_code, 201)
        self.assertTrue(membership["activated"])
        history = self.call("GET", "/api/me/payment-history", "member")[1]
        membership_payment = next(item for item in history if item["membership_name"] == plan["plan_name"])
        self.assertEqual(membership_payment["method"], "Apple Pay")
        self.assertEqual(membership_payment["status"], "paid")
        with self.sessions() as db:
            self.assertEqual(db.query(PgPaymentMethod).filter_by(member_id=self.ids["member"]).count(), 0)
            self.assertEqual(db.get(PgMembership, membership["membership_id"]).status, "active")

    def test_legacy_mastercard_and_kaspi_methods_remain_readable_but_cannot_be_used(self):
        with self.sessions() as db:
            legacy_methods = [
                PgPaymentMethod(
                    member_id=self.ids["member"], provider="demo",
                    provider_method_reference=f"legacy-{brand.lower().replace(' ', '-')}",
                    brand=brand, last4=None, is_active=True,
                )
                for brand in ("Mastercard (Demo)", "Kaspi (Demo)")
            ]
            db.add_all(legacy_methods)
            db.commit()
            legacy_ids = [item.id for item in legacy_methods]
        listed = self.call("GET", "/api/me/payment-methods", "member")[1]
        self.assertEqual({item["id"] for item in listed}, set(legacy_ids))
        for method_id in legacy_ids:
            self.assertEqual(
                self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {"payment_method_id": method_id})[0],
                409,
            )
        with self.sessions() as db:
            self.assertEqual(db.query(PgPaymentMethod).count(), 2)
            self.assertEqual(db.query(PgPayment).count(), 0)

    def test_demo_paid_class_confirms_atomically_and_enforces_capacity_and_ownership(self):
        with self.sessions() as db:
            legacy_pending = PgPayment(
                member_id=self.ids["member"], booking_id=None, amount=Decimal("2500.00"),
                currency="KZT", method="card", status="pending",
                transaction_reference="legacy-provider-pending", created_at=datetime.now(timezone.utc),
            )
            db.add(legacy_pending)
            db.flush()
            legacy_hold = PgClassBookingHold(
                member_id=self.ids["member"], class_id=self.ids["class"],
                payment_id=legacy_pending.id, status="pending",
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=20),
            )
            db.add(legacy_hold)
            db.commit()
            legacy_payment_id = legacy_pending.id
            legacy_hold_id = legacy_hold.id
        _, method_one = self.call("POST", "/api/me/payment-methods", "member", VISA_CARD)
        code, payment = self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {"payment_method_id": method_one["id"]})
        self.assertEqual(code, 201)
        self.assertEqual(payment["status"], "paid")
        self.assertEqual(payment["method"], "Visa")
        self.assertEqual(self.call("GET", f"/api/classes/{self.ids['class']}")[1]["remaining_capacity"], 1)
        self.assertEqual(len(self.call("GET", "/api/me/bookings", "member")[1]), 1)
        self.assertEqual(self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {"payment_method_id": method_one["id"]})[0], 409)

        with self.sessions() as db:
            second_user = PgUser(username="demo.second", password_hash=hash_password("SecondPass123"), role="member")
            second_member = PgMember(full_name="Second Member", email="demo.second@example.test")
            second_user.member_profiles.append(second_member)
            third_user = PgUser(username="demo.third", password_hash=hash_password("ThirdPass123"), role="member")
            third_member = PgMember(full_name="Third Member", email="demo.third@example.test")
            third_user.member_profiles.append(third_member)
            db.add_all([second_user, third_user])
            db.commit()
            second_token = create_access_token(second_user.id)[0]
            third_token = create_access_token(third_user.id)[0]
        second_method_code, second_method = asgi_request(self.app, "POST", "/api/me/payment-methods", VISA_CARD, second_token)
        self.assertEqual(second_method_code, 201)
        self.assertEqual(asgi_request(self.app, "POST", f"/api/classes/{self.ids['class']}/checkout", {"payment_method_id": method_one["id"]}, second_token)[0], 404)
        second_code, second_payment = asgi_request(self.app, "POST", f"/api/classes/{self.ids['class']}/checkout", {"payment_method_id": second_method["id"]}, second_token)
        self.assertEqual(second_code, 201)
        self.assertEqual(self.call("GET", f"/api/classes/{self.ids['class']}")[1]["remaining_capacity"], 0)

        third_method_code, third_method = asgi_request(self.app, "POST", "/api/me/payment-methods", VISA_CARD, third_token)
        self.assertEqual(third_method_code, 201)
        self.assertEqual(asgi_request(self.app, "POST", f"/api/classes/{self.ids['class']}/checkout", {"payment_method_id": third_method["id"]}, third_token)[0], 409)
        self.assertEqual(asgi_request(self.app, "GET", "/api/me/bookings", token=third_token)[1], [])
        with self.sessions() as db:
            self.assertEqual(db.query(PgPayment).filter_by(member_id=third_member.id).count(), 0)
            self.assertEqual(db.get(PgPayment, legacy_payment_id).status, "failed")
            self.assertEqual(db.get(PgClassBookingHold, legacy_hold_id).status, "cancelled")
            self.assertFalse(db.query(PgClassBookingHold).filter_by(status="pending").count())
            self.assertEqual(db.get(PgBooking, payment["booking_id"]).status, "confirmed")

        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")[0], 204)
        self.assertEqual(self.call("GET", f"/api/classes/{self.ids['class']}")[1]["remaining_capacity"], 1)
        self.assertEqual(asgi_request(self.app, "GET", "/api/me/payment-history", token=second_token)[1][0]["status"], "paid")
        self.assertEqual(second_payment["status"], "paid")

    def test_external_payment_webhook_is_disabled_without_mutating_data(self):
        with self.sessions() as db:
            before_payments = db.query(PgPayment).count()
            before_bookings = db.query(PgBooking).count()
        code, body = asgi_request(self.app, "POST", "/api/payments/stripe/webhook", {"type": "checkout.session.completed"})
        self.assertEqual(code, 410)
        self.assertIn("Demo/Test only", body["detail"])
        with self.sessions() as db:
            self.assertEqual(db.query(PgPayment).count(), before_payments)
            self.assertEqual(db.query(PgBooking).count(), before_bookings)
        self.assertEqual(self.call("POST", "/api/me/payment-methods/setup", "member")[0], 410)

    def test_promo_quote_and_checkout_store_the_server_discount(self):
        path = f"/api/classes/{self.ids['class']}"
        with patch.dict(os.environ, {"PROMO_CODES_JSON": '{"WELCOME10":10}'}):
            status_code, quote = self.call("POST", path + "/promo-quote", "member", {"code": " welcome10 "})
            self.assertEqual(status_code, 200)
            self.assertEqual(quote["total"], "2250.00")
            self.assertEqual(quote["discount"], "250.00")
            code, paid = self.call("POST", path + "/checkout", "member", {
                "payment_method": "apple_pay", "promo_code": quote["code"],
                "promo_expected_total": quote["total"], "amount": "1.00",
            })
            self.assertEqual(code, 201, paid)
            self.assertEqual(Decimal(str(paid["amount"])), Decimal("2250.00"))
        with self.sessions() as db:
            payment = db.scalar(select(PgPayment).where(PgPayment.id == paid["id"]))
            self.assertEqual(payment.amount, Decimal("2250.00"))
            self.assertEqual(db.get(PgBooking, payment.booking_id).status, "confirmed")
        code, payments = self.call("GET", "/api/me/payments", "member")
        self.assertEqual(code, 200)
        self.assertEqual(Decimal(payments[0]["price"]), Decimal("2250.00"))
        with self.sessions() as db:
            # Updating the catalogue must not change an already-paid receipt.
            db.get(PgClass, self.ids["class"]).price = Decimal("3000.00")
            db.commit()
        _, payments = self.call("GET", "/api/me/payments", "member")
        self.assertEqual(Decimal(payments[0]["price"]), Decimal("2250.00"))

    def test_promo_rejects_unknown_changed_and_removed_codes_without_writes(self):
        path = f"/api/classes/{self.ids['class']}"
        for codes, code, expected, status_code in [
            ('{}', "UNKNOWN", "2250.00", 400),
            ('{"WELCOME10":20}', "WELCOME10", "2250.00", 409),
            ('{"WELCOME10":10}', "WELCOME10", None, 409),
            ('{"WELCOME10":100}', "WELCOME10", "0.01", 503),
        ]:
            with patch.dict(os.environ, {"PROMO_CODES_JSON": codes}):
                result = self.call("POST", path + "/checkout", "member", {
                    "payment_method": "apple_pay", "promo_code": code, "promo_expected_total": expected,
                })
                self.assertEqual(result[0], status_code, result)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(PgPayment)), 0)
            self.assertEqual(db.scalar(select(func.count()).select_from(PgBooking)), 0)

    def test_promo_quote_requires_member_and_current_class_price(self):
        path = f"/api/classes/{self.ids['class']}"
        with patch.dict(os.environ, {"PROMO_CODES_JSON": '{"WELCOME10":10}'}):
            self.assertEqual(self.call("POST", path + "/promo-quote", body={"code": "WELCOME10"})[0], 401)
            self.assertEqual(self.call("POST", path + "/promo-quote", "staff", {"code": "WELCOME10"})[0], 403)
            with self.sessions() as db:
                db.get(PgClass, self.ids['class']).price = Decimal("3000.00")
                db.commit()
            self.assertEqual(self.call("POST", path + "/checkout", "member", {
                "payment_method": "apple_pay", "promo_code": "WELCOME10", "promo_expected_total": "2250.00",
            })[0], 409)

    def test_demo_payment_rejects_missing_or_foreign_methods_without_creating_records(self):
        with self.sessions() as db:
            before = db.query(PgPayment).count()
            before_bookings = db.query(PgBooking).count()
        self.assertEqual(self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {"payment_method_id": 999999})[0], 404)
        self.assertEqual(self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {})[0], 422)
        self.assertEqual(self.call("POST", "/api/me/payment-methods", "member", {"card_number": "4000000000000002", "expiry": "12/99"})[0], 422)
        self.assertEqual(self.call("POST", "/api/me/payment-methods", "staff", VISA_CARD)[0], 403)
        with self.sessions() as db:
            self.assertEqual(db.query(PgPayment).count(), before)
            self.assertEqual(db.query(PgBooking).count(), before_bookings)

    def test_legacy_pending_booking_payment_can_be_cancelled_and_retried_as_demo(self):
        _, method = self.call("POST", "/api/me/payment-methods", "member", VISA_CARD)
        with self.sessions() as db:
            booking = PgBooking(member_id=self.ids["member"], gym_class_id=self.ids["class"], status="confirmed")
            db.add(booking)
            db.flush()
            pending = PgPayment(
                member_id=self.ids["member"], booking_id=booking.id, amount=Decimal("2500.00"),
                currency="KZT", method="card", status="pending",
                transaction_reference="legacy-booking-session", created_at=datetime.now(timezone.utc),
            )
            db.add(pending)
            db.commit()
            booking_id = booking.id
            pending_payment_id = pending.id
        booking_payment = self.call("GET", "/api/me/payments", "member")[1][0]
        self.assertEqual(booking_payment["payment_status"], "pending")
        self.assertEqual(booking_payment["payment_id"], pending_payment_id)
        self.assertEqual(self.call("POST", f"/api/payments/{pending_payment_id}/cancel", "staff")[0], 403)
        self.assertEqual(self.call("POST", f"/api/payments/{pending_payment_id}/cancel", "member")[0], 204)
        with self.sessions() as db:
            self.assertEqual(db.get(PgPayment, pending_payment_id).status, "failed")
        pay_code, paid = self.call("POST", "/api/payments/checkout", "member", {
            "booking_id": booking_id, "payment_method_id": method["id"],
        })
        self.assertEqual(pay_code, 201)
        self.assertEqual(paid["status"], "paid")

    def test_class_detail_search_filters_and_sorting(self):
        code, detail = self.call("GET", f"/api/classes/{self.ids['class']}")
        self.assertEqual(code, 200)
        self.assertEqual(detail["title"], "Strength Basics")
        self.assertEqual(detail["trainer"], "Coach One")
        self.assertIsNotNone(detail["ends_at"])
        self.assertEqual(detail["class_type"], "Strength")
        self.assertEqual(detail["branch_name"], "Main Test Branch")
        self.assertEqual(detail["booked_count"], 0)
        self.assertEqual(detail["remaining_capacity"], 2)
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
            db.add(PgClassDetails(class_id=later_id, branch_id=self.ids["branch"], class_type="Mobility"))
            db.commit()

        code, matches = self.call("GET", "/api/classes?search=coach%20one")
        self.assertEqual(code, 200)
        self.assertEqual({item["id"] for item in matches}, {self.ids["class"], later_id})
        code, filtered = self.call(
            "GET",
            f"/api/classes?starts_on={later_start.date().isoformat()}&trainer_id={self.ids['trainer']}&sort=desc",
        )
        self.assertEqual(code, 200)
        self.assertEqual([item["id"] for item in filtered], [later_id])
        code, typed = self.call("GET", f"/api/classes?class_type=mobility&branch_id={self.ids['branch']}")
        self.assertEqual(code, 200)
        self.assertEqual([item["id"] for item in typed], [later_id])
        code, descending = self.call("GET", "/api/classes?sort=desc")
        self.assertEqual(code, 200)
        self.assertEqual(descending[0]["id"], later_id)

    def test_public_catalog_search_returns_classes_trainers_and_branches_without_private_data(self):
        # No bearer token: catalog search is intentionally available to guests.
        status, results = self.call("GET", "/api/search?q=COA")
        self.assertEqual(status, 200, results)
        self.assertEqual(set(results), {"classes", "trainers", "branches"})
        self.assertTrue(any(item["title"] == "Strength Basics" for item in results["classes"]))
        self.assertTrue(any(item["full_name"] == "Coach One" for item in results["trainers"]))
        self.assertNotIn("members", results)
        self.assertTrue(all("email" not in item and "phone" not in item for item in results["trainers"]))
        self.assertTrue(all("email" not in item and "password_hash" not in item for item in results["classes"]))
        self.assertTrue(all("email" not in item and "phone" not in item for item in results["branches"]))

    def test_public_catalog_search_uses_bounded_queries_for_all_categories(self):
        select_count = 0

        def count_selects(_connection, _cursor, statement, _parameters, _context, _executemany):
            nonlocal select_count
            if statement.lstrip().upper().startswith("SELECT"):
                select_count += 1

        event.listen(self.engine, "before_cursor_execute", count_selects)
        try:
            status, results = self.call("GET", "/api/search?q=coa")
        finally:
            event.remove(self.engine, "before_cursor_execute", count_selects)

        self.assertEqual(status, 200)
        self.assertTrue(results["trainers"])
        self.assertLessEqual(select_count, 3, f"Catalog search used {select_count} SELECT statements")

    def test_public_catalog_search_supports_partial_case_insensitive_branch_and_class_matches(self):
        status, classes = self.call("GET", "/api/search?q=stREn")
        self.assertEqual(status, 200)
        self.assertTrue(any(item["title"] == "Strength Basics" for item in classes["classes"]))

        status, branch_matches = self.call("GET", "/api/search?q=maIN%20tes")
        self.assertEqual(status, 200)
        self.assertTrue(any(item["branch_name"] == "Main Test Branch" for item in branch_matches["branches"]))
        self.assertTrue(any(item["title"] == "Strength Basics" for item in branch_matches["classes"]))
        self.assertTrue(all("email" not in item and "phone" not in item for item in branch_matches["branches"]))

    def test_public_catalog_search_empty_and_no_result_queries_are_empty(self):
        for path in ("/api/search", "/api/search?q=%20%20", "/api/search?q=no-such-catalog-item"):
            with self.subTest(path=path):
                status, result = self.call("GET", path)
                self.assertEqual(status, 200, result)
                self.assertEqual(result, {"classes": [], "trainers": [], "branches": []})

    def test_almaty_calendar_day_controls_class_filter_and_membership_eligibility(self):
        local_day = date(2030, 1, 2)
        # 01:00 in Almaty is 20:00 UTC on the previous calendar day.
        starts_at_utc = datetime(2030, 1, 1, 20, 0)
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.starts_at = starts_at_utc
            gym_class.ends_at = starts_at_utc + timedelta(minutes=50)
            plan = PgMembershipPlan(
                name="Almaty Boundary Plan", price=Decimal("5000.00"),
                duration_months=1, access_scope="all_branches", is_active=True,
            )
            db.add(plan)
            db.flush()
            membership = PgMembership(
                member_id=self.ids["member"], plan_id=plan.id,
                access_scope="all_branches", status="active",
                start_date=local_day, end_date=local_day,
            )
            db.add(membership)
            db.commit()
            membership_id = membership.id

        # Class search and membership checks must use the same local date that
        # the member sees, not the UTC date embedded in the stored timestamp.
        list_status, classes = self.call("GET", "/api/classes?starts_on=2030-01-02")
        self.assertEqual(list_status, 200)
        self.assertIn(self.ids["class"], {item["id"] for item in classes})
        checkout_status, checkout_error = self.call(
            "POST", f"/api/classes/{self.ids['class']}/checkout", "member",
            {"payment_method": "apple_pay"},
        )
        self.assertEqual(checkout_status, 409)
        self.assertIn("included in your membership", checkout_error["detail"])
        booking_status, booking = self.call(
            "POST", f"/api/classes/{self.ids['class']}/book", "member",
            {"membership_id": membership_id},
        )
        self.assertEqual(booking_status, 201, booking)
        with self.sessions() as db:
            self.assertEqual(db.query(PgPayment).count(), 0)

    def test_application_calendar_helpers_use_almaty_day_boundaries(self):
        utc_moment = datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc)
        self.assertEqual(application_today(utc_moment), date(2026, 12, 3))
        self.assertEqual(application_date(datetime(2030, 1, 1, 20, 0)), date(2030, 1, 2))
        start, end = application_day_utc_bounds(date(2030, 1, 2))
        self.assertEqual(start, datetime(2030, 1, 1, 19, 0))
        self.assertEqual(end, datetime(2030, 1, 2, 19, 0))

        from app.schemas import ProfileUpdate, UserCreate

        with patch("app.schemas.application_today", return_value=date(2030, 1, 2)):
            UserCreate(
                name="Almaty Member", email="almaty@example.test", password="memberPass123",
                date_of_birth=date(2030, 1, 2), terms_accepted=True, privacy_accepted=True,
            )
            ProfileUpdate(date_of_birth=date(2030, 1, 2))

    def test_admin_overview_aggregates_active_bookings_and_capacity(self):
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.price = Decimal("0.00")
            db.commit()
        code, before = self.call("GET", "/api/admin/overview", "admin")
        self.assertEqual(code, 200)
        self.assertEqual(before["total_classes"], 1)
        self.assertEqual(before["active_bookings"], 0)
        self.assertEqual(before["occupancy_percent"], 0.0)

        self.assertEqual(self.call("POST", f"/api/classes/{self.ids['class']}/book", "member")[0], 201)
        code, after = self.call("GET", "/api/admin/overview", "admin")
        self.assertEqual(code, 200)
        self.assertEqual(after["active_bookings"], 1)
        self.assertEqual(after["classes"][0]["booked_count"], 1)
        self.assertEqual(after["classes"][0]["occupancy_percent"], 50.0)

    def test_admin_overview_uses_one_summary_query_and_one_class_query(self):
        select_count = 0

        def count_selects(_connection, _cursor, statement, _parameters, _context, _executemany):
            nonlocal select_count
            if statement.lstrip().upper().startswith("SELECT"):
                select_count += 1

        event.listen(self.engine, "before_cursor_execute", count_selects)
        try:
            status, result = self.call("GET", "/api/admin/overview", "admin")
        finally:
            event.remove(self.engine, "before_cursor_execute", count_selects)

        self.assertEqual(status, 200)
        self.assertEqual(result["total_users"], 4)
        self.assertEqual(result["total_trainers"], 1)
        # Authentication and schema-presence checks account for five reads;
        # the endpoint itself should need only its summary and class queries.
        self.assertLessEqual(select_count, 7, f"Admin overview used {select_count} SELECT statements")

    def test_my_bookings_keeps_class_enrichment_batched_and_capacity_fresh(self):
        with self.sessions() as db:
            db.add(PgBooking(
                member_id=self.member.id,
                gym_class_id=self.ids["class"],
                status="confirmed",
            ))
            db.commit()

        # Warm the optional-table presence cache before comparing one booking
        # with several. Query count must not grow with the number of classes.
        self.assertEqual(self.call("GET", "/api/me/bookings", "member")[0], 200)

        def read_with_select_count():
            select_count = 0

            def count_selects(_connection, _cursor, statement, _parameters, _context, _executemany):
                nonlocal select_count
                if statement.lstrip().upper().startswith("SELECT"):
                    select_count += 1

            event.listen(self.engine, "before_cursor_execute", count_selects)
            try:
                status, result = self.call("GET", "/api/me/bookings", "member")
            finally:
                event.remove(self.engine, "before_cursor_execute", count_selects)
            self.assertEqual(status, 200)
            return select_count, result

        one_booking_queries, _ = read_with_select_count()
        with self.sessions() as db:
            now = datetime.now(timezone.utc)
            extra_classes = [
                PgClass(
                    title=f"My Booking Session {index}",
                    starts_at=now + timedelta(days=index + 3),
                    ends_at=now + timedelta(days=index + 3, minutes=45),
                    capacity=12,
                    price=Decimal("3000.00"),
                    trainer_id=self.ids["trainer"],
                )
                for index in range(5)
            ]
            db.add_all(extra_classes)
            db.flush()
            db.add_all([
                PgClassDetails(class_id=item.id, branch_id=self.ids["branch"], class_type="Strength")
                for item in extra_classes
            ])
            db.add_all([
                PgBooking(member_id=self.member.id, gym_class_id=item.id, status="confirmed")
                for item in extra_classes
            ])
            db.commit()

        many_booking_queries, bookings = read_with_select_count()
        self.assertEqual(len(bookings), 6)
        self.assertEqual(many_booking_queries, one_booking_queries)
        self.assertTrue(all(item["gym_class"]["booked_count"] >= 1 for item in bookings))

    def test_branch_management_and_membership_access_scope(self):
        branch_payload = {"branch_name": "North Branch", "city": "Almaty", "facilities": ["Weights"]}
        self.assertEqual(self.call("POST", "/api/branches", "member", branch_payload)[0], 403)
        branch_code, branch = self.call("POST", "/api/branches", "staff", branch_payload)
        self.assertEqual(branch_code, 201)
        self.assertEqual(branch["branch_name"], "North Branch")
        self.assertEqual(self.call("GET", "/api/branches")[0], 200)
        remove_required_branch_code, remove_required_branch_error = self.call(
            "PATCH", f"/api/trainers/{self.ids['trainer']}/branches", "admin", {"branch_ids": [branch["id"]]}
        )
        self.assertEqual(remove_required_branch_code, 409)
        self.assertIn("remain assigned", remove_required_branch_error["detail"])
        assigned_code, assignments = self.call("PATCH", f"/api/trainers/{self.ids['trainer']}/branches", "admin", {"branch_ids": [self.ids["branch"], branch["id"]]})
        self.assertEqual(assigned_code, 200)
        self.assertEqual({item["id"] for item in assignments}, {self.ids["branch"], branch["id"]})
        self.assertEqual(self.call("PATCH", f"/api/trainers/{self.ids['trainer']}/branches", "member", {"branch_ids": []})[0], 403)

        plan_code, plan = self.call("POST", "/api/membership-plans", "staff", {
            "plan_name": "One Branch Access", "price": "0", "duration_months": 1,
            "access_scope": "single_branch", "is_active": True,
        })
        self.assertEqual(plan_code, 201)
        purchase_code, purchase = self.call("POST", f"/api/membership-plans/{plan['id']}/checkout", "member", {"branch_id": self.ids["branch"]})
        self.assertEqual(purchase_code, 201)
        self.assertTrue(purchase["activated"])
        self.assertEqual(self.call("POST", f"/api/membership-plans/{plan['id']}/checkout", "member", {"branch_id": self.ids["branch"]})[0], 409)

        class_code, other_class = self.call("POST", "/api/classes", "staff", {
            "title": "North Mobility", "trainer_id": self.ids["trainer"],
            "starts_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "duration_minutes": 45, "capacity": 8, "branch_id": branch["id"],
        })
        self.assertEqual(class_code, 201)
        self.assertEqual(self.call("POST", f"/api/classes/{other_class['id']}/book", "member", {"membership_id": purchase["membership_id"]})[0], 403)
        own_code, own_booking = self.call("POST", f"/api/classes/{self.ids['class']}/book", "member", {"membership_id": purchase["membership_id"]})
        self.assertEqual(own_code, 201)
        with self.sessions() as db:
            self.assertIsNotNone(db.get(PgMembershipBookingUsage, own_booking["id"]))
            self.assertEqual(db.query(PgPayment).filter_by(booking_id=own_booking["id"]).count(), 0)
            db.query(PgMembership).filter_by(id=purchase["membership_id"]).update({"status": "expired"})
            db.commit()
        all_code, all_plan = self.call("POST", "/api/membership-plans", "admin", {
            "plan_name": "All Branch Access", "price": "0", "duration_months": 1,
            "access_scope": "all_branches", "is_active": True,
        })
        self.assertEqual(all_code, 201)
        all_purchase_code, all_purchase = self.call("POST", f"/api/membership-plans/{all_plan['id']}/checkout", "member", {})
        self.assertEqual(all_purchase_code, 201)
        cross_branch_code, _ = self.call("POST", f"/api/classes/{other_class['id']}/book", "member", {"membership_id": all_purchase["membership_id"]})
        self.assertEqual(cross_branch_code, 201)
        payments_code, member_payments = self.call("GET", "/api/me/payments", "member")
        self.assertEqual(payments_code, 200)
        own_payment_view = next(item for item in member_payments if item["booking_id"] == own_booking["id"])
        self.assertEqual(own_payment_view["payment_status"], "included")
        self.assertEqual(self.call("GET", "/api/admin/memberships", "member")[0], 403)

        # An active row whose end date has passed must not authorize a booking.
        with self.sessions() as db:
            expired_membership = PgMembership(
                member_id=self.ids["member"], plan_id=plan["id"],
                branch_id=branch["id"], access_scope="single_branch",
                start_date=date.today() - timedelta(days=35),
                end_date=date.today() - timedelta(days=1), status="expired",
            )
            db.add(expired_membership)
            db.commit()
            expired_membership_id = expired_membership.id
        self.assertEqual(
            self.call("POST", f"/api/classes/{other_class['id']}/book", "member", {"membership_id": expired_membership_id})[0],
            409,
        )

    def test_paid_membership_uses_demo_method_and_activates_atomically(self):
        plan_code, plan = self.call("POST", "/api/membership-plans", "staff", {
            "plan_name": "Paid All Branch Access Demo", "price": "5000", "duration_months": 2,
            "access_scope": "all_branches", "is_active": True,
        })
        self.assertEqual(plan_code, 201)
        self.assertEqual(self.call("POST", f"/api/membership-plans/{plan['id']}/checkout", "member", {})[0], 422)
        with self.sessions() as db:
            self.assertEqual(db.query(PgMembership).filter_by(plan_id=plan["id"]).count(), 0)
        _, method = self.call("POST", "/api/me/payment-methods", "member", VISA_CARD)
        purchase_payload = {"payment_method_id": method["id"], "operation_key": "purchase-key-member-0001"}
        checkout_code, result = self.call("POST", f"/api/membership-plans/{plan['id']}/checkout", "member", purchase_payload)
        self.assertEqual(checkout_code, 201)
        self.assertTrue(result["activated"])
        self.assertIsNone(result["checkout_url"])
        memberships = self.call("GET", "/api/me/memberships", "member")
        active = next(item for item in memberships[1] if item["id"] == result["membership_id"])
        self.assertEqual(active["status"], "active")
        self.assertIsNotNone(active["start_date"])
        self.assertIsNotNone(active["end_date"])
        duplicate_checkout_code, duplicate_result = self.call("POST", f"/api/membership-plans/{plan['id']}/checkout", "member", purchase_payload)
        self.assertEqual(duplicate_checkout_code, 201)
        self.assertEqual(duplicate_result["payment_id"], result["payment_id"])
        self.assertEqual(self.call("POST", f"/api/membership-plans/{plan['id']}/checkout", "member", {"payment_method_id": method["id"], "operation_key": "purchase-key-member-0002"})[0], 409)
        history = self.call("GET", "/api/me/payment-history", "member")[1]
        membership_payment = next(item for item in history if item["membership_name"] == plan["plan_name"])
        self.assertEqual(membership_payment["status"], "paid")
        self.assertEqual(membership_payment["method"], "Visa")
        with self.sessions() as db:
            payment = db.get(PgPayment, result["payment_id"])
            membership = db.get(PgMembership, result["membership_id"])
            self.assertEqual(payment.status, "paid")
            self.assertEqual(payment.member_id, self.ids["member"])
            self.assertEqual(membership.payment_id, payment.id)
            self.assertEqual(db.query(PgPayment).filter_by(member_id=self.member.id).count(), 1)
        event_status, events = self.call("GET", "/api/me/membership-history", "member")
        self.assertEqual(event_status, 200)
        self.assertEqual([item["event_type"] for item in events], ["purchased"])

    def test_membership_lifecycle_actions_and_membership_booking_are_transactional(self):
        _, method = self.call("POST", "/api/me/payment-methods", "member", VISA_CARD)
        _, current_plan = self.call("POST", "/api/membership-plans", "staff", {
            "plan_name": "Lifecycle Base Plan", "price": "5000", "duration_months": 1,
            "access_scope": "all_branches", "is_active": True,
        })
        purchase_key = "lifecycle-purchase-key-0001"
        purchase_code, purchase = self.call("POST", f"/api/membership-plans/{current_plan['id']}/checkout", "member", {
            "payment_method_id": method["id"], "operation_key": purchase_key,
        })
        self.assertEqual(purchase_code, 201)
        membership_id = purchase["membership_id"]

        cancel_code, cancelled = self.call("POST", f"/api/me/memberships/{membership_id}/cancel", "member", {})
        self.assertEqual(cancel_code, 200)
        self.assertTrue(cancelled["cancel_at_period_end"])
        self.assertEqual(cancelled["status"], "active")
        # Cancellation prevents future renewal while preserving current paid access.
        booking_code, booking = self.call("POST", f"/api/classes/{self.ids['class']}/book", "member", {})
        self.assertEqual(booking_code, 201)
        self.assertEqual(booking["booking_type"], "membership")
        self.assertEqual(self.call("POST", f"/api/classes/{self.ids['class']}/checkout", "member", {"payment_method": "apple_pay"})[0], 409)
        active_payment_code, active_bookings = self.call("GET", "/api/me/payments", "member")
        self.assertEqual(active_payment_code, 200)
        included = next(item for item in active_bookings if item["booking_id"] == booking["id"])
        self.assertEqual(included["payment_status"], "included")
        self.assertEqual(included["price"], "0")
        self.assertIsNone(included["payment_id"])
        with self.sessions() as db:
            self.assertEqual(db.query(PgPayment).filter_by(booking_id=booking["id"]).count(), 0)
        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")[0], 204)
        with self.sessions() as db:
            self.assertEqual(db.query(PgPayment).filter_by(member_id=self.member.id).count(), 1)
            self.assertEqual(db.get(PgMembershipBookingUsage, booking["id"]).membership_id, membership_id)
        self.assertEqual(self.call("POST", f"/api/me/memberships/{membership_id}/reactivate", "member", {})[0], 200)
        self.assertEqual(self.call("POST", f"/api/me/memberships/{membership_id}/reactivate", "member", {})[1]["cancel_at_period_end"], False)

        with self.sessions() as db:
            original_end = db.get(PgMembership, membership_id).end_date
        renew_code, renewal = self.call("POST", f"/api/me/memberships/{membership_id}/renew", "member", {
            "payment_method_id": method["id"], "operation_key": "lifecycle-renew-key-0001",
        })
        self.assertEqual(renew_code, 200)
        self.assertEqual(renewal["action"], "renewed")
        repeat_code, repeat_renewal = self.call("POST", f"/api/me/memberships/{membership_id}/renew", "member", {
            "payment_method_id": method["id"], "operation_key": "lifecycle-renew-key-0001",
        })
        self.assertEqual(repeat_code, 200)
        self.assertEqual(repeat_renewal["payment_id"], renewal["payment_id"])
        with self.sessions() as db:
            self.assertGreater(db.get(PgMembership, membership_id).end_date, original_end)
            self.assertEqual(db.query(PgPayment).filter_by(member_id=self.member.id).count(), 2)

        _, upgrade_plan = self.call("POST", "/api/membership-plans", "staff", {
            "plan_name": "Lifecycle Premium Plan", "price": "12000", "duration_months": 1,
            "access_scope": "all_branches", "is_active": True,
        })
        preview_code, preview = self.call("GET", f"/api/me/memberships/{membership_id}/change-preview?plan_id={upgrade_plan['id']}", "member")
        self.assertEqual(preview_code, 200)
        self.assertEqual(preview["change_type"], "upgrade")
        # The early renewal is a second already-paid monthly term; proration
        # must cover both remaining periods, not only the original term.
        self.assertEqual(Decimal(preview["amount"]), Decimal("14000.00"))
        upgrade_code, upgrade = self.call("POST", f"/api/me/memberships/{membership_id}/change", "member", {
            "target_plan_id": upgrade_plan["id"], "operation_key": "lifecycle-upgrade-key-01",
            "payment_method": "apple_pay",
        })
        self.assertEqual(upgrade_code, 200)
        self.assertEqual(upgrade["action"], "upgraded")
        self.assertEqual(self.call("POST", f"/api/me/memberships/{membership_id}/change", "member", {
            "target_plan_id": upgrade_plan["id"], "operation_key": "lifecycle-upgrade-key-01",
            "payment_method": "apple_pay",
        })[1]["payment_id"], upgrade["payment_id"])

        _, lower_plan = self.call("POST", "/api/membership-plans", "staff", {
            "plan_name": "Lifecycle Single Branch Plan", "price": "1000", "duration_months": 1,
            "access_scope": "single_branch", "is_active": True,
        })
        downgrade_preview_code, downgrade_preview = self.call(
            "GET", f"/api/me/memberships/{membership_id}/change-preview?plan_id={lower_plan['id']}&branch_id={self.ids['branch']}", "member",
        )
        self.assertEqual(downgrade_preview_code, 200)
        self.assertEqual(downgrade_preview["change_type"], "downgrade")
        self.assertGreaterEqual(downgrade_preview["effective_on"], datetime.now(timezone.utc).date().isoformat())
        downgrade_code, downgrade = self.call("POST", f"/api/me/memberships/{membership_id}/change", "member", {
            "target_plan_id": lower_plan["id"], "branch_id": self.ids["branch"],
            "operation_key": "lifecycle-downgrade-key-1", "payment_method_id": method["id"],
        })
        self.assertEqual(downgrade_code, 200)
        self.assertEqual(downgrade["action"], "downgrade_scheduled")
        visible_membership = self.call("GET", "/api/me/memberships", "member")[1]
        current = next(item for item in visible_membership if item["id"] == membership_id)
        self.assertEqual(current["plan_id"], upgrade_plan["id"])
        self.assertEqual(current["scheduled_plan_id"], lower_plan["id"])
        cancel_schedule_code, _ = self.call("DELETE", f"/api/me/memberships/{membership_id}/scheduled-change", "member")
        self.assertEqual(cancel_schedule_code, 204)
        with self.sessions() as db:
            scheduled_payment = db.get(PgPayment, downgrade["payment_id"])
            self.assertEqual(scheduled_payment.status, "refunded")
            plan_events = db.query(PgMembershipEvent).filter(
                PgMembershipEvent.event_type.in_(("downgrade_scheduled", "plan_change_cancelled")),
                PgMembershipEvent.plan_id == lower_plan["id"],
            ).all()
            self.assertEqual(len(plan_events), 2)
            self.assertTrue(all(event.access_scope == "single_branch" for event in plan_events))
            self.assertTrue(all(event.branch_id == self.ids["branch"] for event in plan_events))
        history_code, history = self.call("GET", "/api/me/membership-history", "member")
        self.assertEqual(history_code, 200)
        event_types = {item["event_type"] for item in history}
        self.assertTrue({"purchased", "cancelled", "reactivated", "renewed", "upgraded", "downgrade_scheduled", "plan_change_cancelled"}.issubset(event_types))
        self.assertEqual(self.call("GET", "/api/me/membership-history", "staff")[0], 403)

    def test_membership_covered_booking_history_is_labeled_without_payment(self):
        _, plan = self.call("POST", "/api/membership-plans", "admin", {
            "plan_name": "Historical Coverage Plan", "price": "0", "duration_months": 1,
            "access_scope": "all_branches", "is_active": True,
        })
        _, purchase = self.call("POST", f"/api/membership-plans/{plan['id']}/checkout", "member", {})
        code, booking = self.call("POST", f"/api/classes/{self.ids['class']}/book", "member", {"membership_id": purchase["membership_id"]})
        self.assertEqual(code, 201)
        self.assertEqual(booking["booking_type"], "membership")
        _, upgraded_plan = self.call("POST", "/api/membership-plans", "staff", {
            "plan_name": "Historical Upgrade Plan", "price": "5000", "duration_months": 1,
            "access_scope": "all_branches", "is_active": True,
        })
        upgrade_code, _ = self.call("POST", f"/api/me/memberships/{purchase['membership_id']}/change", "member", {
            "target_plan_id": upgraded_plan["id"], "operation_key": "historical-upgrade-key-01",
            "payment_method": "apple_pay",
        })
        self.assertEqual(upgrade_code, 200)
        active_bookings = self.call("GET", "/api/me/bookings", "member")[1]
        self.assertEqual(active_bookings[0]["membership_name"], plan["plan_name"])
        self.assertEqual(self.call("DELETE", f"/api/classes/{self.ids['class']}/booking", "member")[0], 204)
        _, history = self.call("GET", "/api/me/bookings/history", "member")
        booking_events = [item for item in history if item["booking_id"] == booking["id"]]
        self.assertTrue(booking_events)
        self.assertTrue(all(item["booking_type"] == "membership" for item in booking_events))
        self.assertTrue(all(item["membership_name"] == plan["plan_name"] for item in booking_events))
        with self.sessions() as db:
            self.assertEqual(db.query(PgPayment).filter_by(booking_id=booking["id"]).count(), 0)

    def test_security_recovery_lock_expires_and_counts_new_failures(self):
        from app.postgres_models import PgUserRecovery
        self.assertEqual(self.call("PUT", "/api/auth/security-question", "member", {
            "current_password": "memberPass123", "question_key": "first_school", "answer": "Central School",
        })[0], 204)
        payload = {"email": "member@example.test", "question_key": "first_school", "answer": "wrong answer"}
        with patch("app.postgres_api._allow_recovery_request", return_value=True):
            for _ in range(5):
                self.assertEqual(self.call("POST", "/api/auth/password-recovery/security/verify", body=payload)[0], 400)
            self.assertEqual(self.call("POST", "/api/auth/password-recovery/security/verify", body={**payload, "answer": "Central School"})[0], 400)
            with self.sessions() as db:
                db.get(PgUserRecovery, self.ids["member"]).locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
                db.commit()
            for _ in range(2):
                self.assertEqual(self.call("POST", "/api/auth/password-recovery/security/verify", body=payload)[0], 400)
            with self.sessions() as db:
                recovery = db.get(PgUserRecovery, self.ids["member"])
                self.assertEqual(recovery.failed_attempts, 2)
                self.assertIsNone(recovery.locked_until)
            self.assertEqual(self.call("POST", "/api/auth/password-recovery/security/verify", body={**payload, "answer": "Central School"})[0], 200)

    def test_security_question_recovery_is_hashed_single_use_and_revokes_sessions(self):
        self.assertEqual(self.call("PUT", "/api/auth/security-question", "member", {
            "current_password": "memberPass123", "question_key": "first_school", "answer": "  Central   School  ",
        })[0], 204)
        with self.sessions() as db:
            from app.postgres_models import PgUserRecovery
            stored = db.get(PgUserRecovery, self.ids["member"])
            self.assertNotEqual(stored.answer_hash, "central school")
            self.assertTrue(verify_password("central school", stored.answer_hash))
        self.assertEqual(self.call("POST", "/api/auth/password-recovery/security/verify", body={"email": "member@example.test", "question_key": "first_school", "answer": "incorrect"})[0], 400)
        verify_code, recovery = self.call("POST", "/api/auth/password-recovery/security/verify", body={"email": "member@example.test", "question_key": "first_school", "answer": "CENTRAL school"})
        self.assertEqual(verify_code, 200)
        reset_payload = {"token": recovery["reset_token"], "new_password": "NewMemberPass456"}
        self.assertEqual(self.call("POST", "/api/auth/password-recovery/reset", body=reset_payload)[0], 204)
        self.assertEqual(self.call("POST", "/api/auth/password-recovery/reset", body=reset_payload)[0], 400)
        self.assertEqual(self.call("GET", "/api/auth/me", "member")[0], 401)
        self.assertEqual(self.call("POST", "/api/auth/login", body={"email": "member@example.test", "password": "NewMemberPass456"})[0], 200)
        self.assertEqual(self.call("POST", "/api/auth/login", body={"email": "member@example.test", "password": "memberPass123"})[0], 401)

    def test_email_recovery_uses_hashed_short_lived_token_and_generic_response(self):
        generic_response = {"message": "If the account can receive recovery email, instructions will be sent shortly."}
        with patch("app.postgres_api._send_password_reset_email") as send_email:
            code, response = self.call("POST", "/api/auth/password-recovery/email", body={"email": "member@example.test"})
        self.assertEqual(code, 200)
        self.assertEqual(response, generic_response)
        self.assertTrue(send_email.called)
        raw_token = send_email.call_args.args[1]
        with self.sessions() as db:
            saved = db.get(PgPasswordResetToken, hashlib.sha256(raw_token.encode()).hexdigest())
            self.assertIsNotNone(saved)
            self.assertNotEqual(saved.token_hash, raw_token)
        self.assertEqual(self.call("POST", "/api/auth/password-recovery/email", body={"email": "unknown@example.test"}), (200, generic_response))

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
        self.assertEqual(self.call("POST", "/api/feedback", "staff", draft)[0], 403)
        self.assertEqual(self.call("GET", "/api/feedback/me", "staff")[0], 403)
        self.assertEqual(self.call("POST", "/api/feedback", "admin", draft)[0], 403)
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
        self.assertEqual(self.call("GET", "/api/admin/feedback", "member")[0], 403)
        self.assertEqual(self.call("GET", "/api/admin/feedback", "staff")[0], 403)
        self.assertEqual(self.call("PATCH", f"/api/admin/feedback/{own_result['id']}", "staff", {"status": "reviewed"})[0], 403)
        admin_code, inbox = self.call("GET", "/api/admin/feedback", "admin")
        self.assertEqual(admin_code, 200)
        self.assertEqual({item["id"] for item in inbox}, {own_result["id"], other_result["id"]})
        self.assertIn("user_email", inbox[0])
        self.assertEqual(
            self.call("PATCH", f"/api/admin/feedback/{own_result['id']}", "member", {"status": "resolved"})[0],
            403,
        )
        status_code, updated = self.call(
            "PATCH", f"/api/admin/feedback/{own_result['id']}", "admin", {"status": "reviewed"}
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(updated["status"], "reviewed")
        _, refreshed_feedback = self.call("GET", "/api/feedback/me", "member")
        self.assertEqual(refreshed_feedback[0]["status"], "reviewed")

    def test_guest_pass_creation_is_private_hashed_single_use_and_role_checked(self):
        self.assertEqual(self.call("GET", "/api/me/guest-passes")[0], 401)
        self.assertEqual(self.call("POST", "/api/me/guest-passes", "member")[0], 403)
        self.give_active_membership(self.member.id)
        code, created = self.call("POST", "/api/me/guest-passes", "member")
        self.assertEqual(code, 201)
        self.assertTrue(created["code"])
        self.assertEqual(created["status"], "active")
        with self.sessions() as db:
            saved = db.get(PgGuestPass, created["id"])
            self.assertNotEqual(saved.code_hash, created["code"])
            self.assertEqual(len(saved.code_hash), 64)
        _, listed = self.call("GET", "/api/me/guest-passes", "member")
        self.assertIsNone(listed[0]["code"])
        self.assertEqual(
            self.call("POST", "/api/guest-passes/redeem", "member", {"code": created["code"]})[0],
            410,
        )
        self.assertEqual(
            self.call("POST", "/api/guest-passes/redeem", "staff", {"code": created["code"]})[0],
            410,
        )
        for _ in range(2):
            self.assertEqual(self.call("POST", "/api/me/guest-passes", "member")[0], 201)
        self.assertEqual(self.call("POST", "/api/me/guest-passes", "member")[0], 409)
        with self.sessions() as db:
            latest = db.scalar(
                select(PgGuestPass).where(PgGuestPass.member_id == self.member.id, PgGuestPass.redeemed_at.is_(None)).order_by(PgGuestPass.id.desc())
            )
            latest.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()
        _, listed = self.call("GET", "/api/me/guest-passes", "member")
        self.assertIn("expired", {item["status"] for item in listed})

    def test_guest_pass_redeems_atomically_for_another_member_without_payment_and_survives_cancellation(self):
        self.give_active_membership(self.member.id, "Guest Pass Issuer")
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.starts_at = _naive_utc(datetime.now(timezone.utc) + timedelta(hours=2))
            gym_class.ends_at = gym_class.starts_at + timedelta(minutes=50)
            gym_class.capacity = 1
            gym_class.price = Decimal("3500.00")
            recipient = PgUser(username="guest.recipient", password_hash=hash_password("guestPass123"), role="member")
            recipient_profile = PgMember(full_name="Guest Recipient", email="guest.recipient@example.test")
            recipient.member_profiles.append(recipient_profile)
            db.add(recipient)
            db.commit()
            recipient_user_id = recipient.id
            recipient_member_id = recipient_profile.id
            self.assertEqual(db.query(PgPayment).count(), 0)
        self.tokens["guest_recipient"] = create_access_token(recipient_user_id)[0]

        pass_status, issued = self.call("POST", "/api/me/guest-passes", "member")
        self.assertEqual(pass_status, 201, issued)
        class_path = f"/api/classes/{self.ids['class']}"
        self.assertEqual(
            self.call("POST", class_path + "/guest-pass/validate", "member", {"code": issued["code"]})[0],
            409,
            "the issuer cannot redeem their own pass",
        )
        validate_status, preview = self.call(
            "POST", class_path + "/guest-pass/validate", "guest_recipient", {"code": issued["code"]}
        )
        self.assertEqual(validate_status, 200, preview)
        self.assertEqual((preview["original_price"], preview["final_price"], preview["currency"]), ("3500.00", "0.00", "KZT"))
        booking_status, booking = self.call(
            "POST", class_path + "/book", "guest_recipient", {"guest_pass_code": issued["code"]}
        )
        self.assertEqual(booking_status, 201, booking)
        self.assertEqual((booking["status"], booking["booking_type"]), ("booked", "guest_pass"))
        self.assertEqual(self.call("GET", class_path, "guest_recipient")[1]["remaining_capacity"], 0)
        my_bookings = self.call("GET", "/api/me/bookings", "guest_recipient")[1]
        self.assertEqual((my_bookings[0]["id"], my_bookings[0]["booking_type"]), (booking["id"], "guest_pass"))
        payment_rows = self.call("GET", "/api/me/payments", "guest_recipient")[1]
        guest_payment = next(row for row in payment_rows if row["booking_id"] == booking["id"])
        self.assertEqual((guest_payment["payment_status"], guest_payment["booking_type"], guest_payment["price"]), ("free", "guest_pass", "0"))
        with self.sessions() as db:
            pass_row = db.get(PgGuestPass, issued["id"])
            self.assertEqual((pass_row.redeemed_by_member_id, pass_row.booking_id), (recipient_member_id, booking["id"]))
            self.assertIsNotNone(pass_row.redeemed_at)
            self.assertEqual(db.query(PgPayment).count(), 0)

        admin_status, admin_rows = self.call("GET", "/api/admin/guest-passes", "admin")
        self.assertEqual(admin_status, 200, admin_rows)
        admin_row = next(row for row in admin_rows if row["id"] == issued["id"])
        self.assertEqual((admin_row["issuer_name"], admin_row["recipient_name"], admin_row["booking_id"]),
                         ("Test Member", "Guest Recipient", booking["id"]))
        self.assertNotIn("code", admin_row)
        self.assertNotIn("code_hash", admin_row)
        self.assertEqual(self.call("GET", "/api/admin/guest-passes", "staff")[0], 403)
        self.assertEqual(self.call("GET", "/api/admin/guest-passes", "member")[0], 403)

        duplicate_status, _ = self.call(
            "POST", class_path + "/book", "guest_recipient", {"guest_pass_code": issued["code"]}
        )
        self.assertEqual(duplicate_status, 409)
        issuer_notices = self.call("GET", "/api/notifications/me", "member")[1]
        self.assertIn("guest_pass_redeemed", {row["kind"] for row in issuer_notices})
        recipient_notices = self.call("GET", "/api/notifications/me", "guest_recipient")[1]
        self.assertIn("booking_confirmed", {row["kind"] for row in recipient_notices})
        cancel_status, _ = self.call("DELETE", class_path + "/booking", "guest_recipient")
        self.assertEqual(cancel_status, 204)
        self.assertEqual(self.call("GET", class_path, "guest_recipient")[1]["remaining_capacity"], 1)
        history = self.call("GET", "/api/me/bookings/history", "guest_recipient")[1]
        cancelled = next(row for row in history if row["booking_id"] == booking["id"])
        self.assertEqual((cancelled["status"], cancelled["booking_type"]), ("cancelled", "guest_pass"))
        with self.sessions() as db:
            pass_row = db.get(PgGuestPass, issued["id"])
            self.assertEqual(pass_row.booking_id, booking["id"], "cancellation must not restore the one-time pass")
        self.assertEqual(
            self.call("POST", class_path + "/book", "guest_recipient", {"guest_pass_code": issued["code"]})[0],
            409,
        )

    def test_guest_pass_booking_can_check_in_and_review_like_a_regular_booking(self):
        self.give_active_membership(self.member.id, "Guest Pass Attendance")
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.starts_at = _naive_utc(datetime.now(timezone.utc) + timedelta(hours=1))
            gym_class.ends_at = gym_class.starts_at + timedelta(minutes=50)
            gym_class.price = Decimal("3000.00")
            recipient = PgUser(username="guest.attendee", password_hash=hash_password("guestPass123"), role="member")
            profile = PgMember(full_name="Guest Attendee", email="guest.attendee@example.test")
            recipient.member_profiles.append(profile)
            db.add(recipient)
            db.commit()
            recipient_user_id = recipient.id
            recipient_member_id = profile.id
        self.tokens["guest_attendee"] = create_access_token(recipient_user_id)[0]
        issued = self.call("POST", "/api/me/guest-passes", "member")[1]
        class_path = f"/api/classes/{self.ids['class']}"
        booking_status, booking = self.call(
            "POST", class_path + "/book", "guest_attendee", {"guest_pass_code": issued["code"]}
        )
        self.assertEqual((booking_status, booking["booking_type"]), (201, "guest_pass"))

        # Move only this isolated test class into the check-in window and then
        # beyond its end; the booking and consumed pass remain unchanged.
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.starts_at = _naive_utc(datetime.now(timezone.utc) - timedelta(minutes=2))
            gym_class.ends_at = _naive_utc(datetime.now(timezone.utc) + timedelta(minutes=48))
            db.commit()
        code_status, checkin_code = self.call(
            "POST", f"/api/trainer/classes/{self.ids['class']}/check-in-code", "trainer"
        )
        self.assertEqual(code_status, 200, checkin_code)
        checkin_status, checkin = self.call(
            "POST", f"/api/me/bookings/{booking['id']}/check-in", "guest_attendee",
            {"code": checkin_code["code"]},
        )
        self.assertEqual((checkin_status, checkin["status"]), (200, "attended"))
        attendance = self.call("GET", "/api/me/attendance", "guest_attendee")[1]
        self.assertEqual(next(row for row in attendance if row["booking_id"] == booking["id"])["status"], "attended")
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.ends_at = _naive_utc(datetime.now(timezone.utc) - timedelta(minutes=1))
            db.commit()
        eligible_status, eligible = self.call("GET", "/api/me/reviewable-classes", "guest_attendee")
        self.assertEqual(eligible_status, 200)
        self.assertIn(booking["id"], {row["booking_id"] for row in eligible})
        review_status, review = self.call(
            "PUT", f"/api/me/bookings/{booking['id']}/review", "guest_attendee",
            {"rating": 5, "comment": "Guest pass visit"},
        )
        self.assertEqual((review_status, review["rating"]), (200, 5))
        with self.sessions() as db:
            saved_pass = db.get(PgGuestPass, issued["id"])
            self.assertEqual(saved_pass.redeemed_by_member_id, recipient_member_id)
            self.assertEqual(saved_pass.booking_id, booking["id"])
            self.assertIsNotNone(db.get(PgClassAttendance, booking["id"]))

    def test_trainer_check_in_codes_are_six_digits_collision_free_and_class_specific(self):
        now = datetime.now(timezone.utc)
        with self.sessions() as db:
            first_class = db.get(PgClass, self.ids["class"])
            first_class.starts_at = _naive_utc(now + timedelta(minutes=5))
            first_class.ends_at = _naive_utc(now + timedelta(minutes=55))
            second_class = PgClass(
                title="Parallel Code Session",
                starts_at=_naive_utc(now + timedelta(minutes=8)),
                ends_at=_naive_utc(now + timedelta(minutes=58)),
                capacity=5,
                price=Decimal("0.00"),
                trainer_id=self.trainer.id,
            )
            db.add(second_class)
            db.flush()
            second_booking = PgBooking(member_id=self.member.id, gym_class_id=second_class.id, status="confirmed")
            db.add_all([
                PgClassDetails(class_id=second_class.id, branch_id=self.branch.id, class_type="Yoga"),
                second_booking,
                PgClassCheckinCode(
                    class_id=second_class.id,
                    code="111111",
                    generated_by_user_id=self.ids["trainer_user"],
                    generated_at=now,
                ),
            ])
            db.commit()
            second_class_id = second_class.id
            second_booking_id = second_booking.id
        with patch("app.postgres_api.secrets.randbelow", side_effect=[111111, 222222]):
            first_status, first_code = self.call(
                "POST", f"/api/trainer/classes/{self.ids['class']}/check-in-code", "trainer"
            )
        self.assertEqual(first_status, 200)
        self.assertRegex(first_code["code"], r"^[0-9]{6}$")
        self.assertNotEqual(first_code["code"], "111111")
        with self.sessions() as db:
            self.assertEqual(db.get(PgClassCheckinCode, second_class_id).code, "111111")
        self.assertEqual(
            self.call(
                "POST", f"/api/me/bookings/{second_booking_id}/check-in", "member",
                {"code": first_code["code"]},
            )[0],
            422,
            "a valid code from one class cannot be used for another class",
        )

    def test_guest_pass_capacity_expiration_duplicate_attempt_and_rollback(self):
        self.give_active_membership(self.member.id, "Guest Pass Limits")
        with self.sessions() as db:
            gym_class = db.get(PgClass, self.ids["class"])
            gym_class.starts_at = _naive_utc(datetime.now(timezone.utc) + timedelta(hours=3))
            gym_class.ends_at = gym_class.starts_at + timedelta(minutes=50)
            gym_class.capacity = 1
            recipient_a = PgUser(username="guest.capacity.a", password_hash=hash_password("guestPass123"), role="member")
            member_a = PgMember(full_name="Guest Capacity A", email="guest.capacity.a@example.test")
            recipient_a.member_profiles.append(member_a)
            recipient_b = PgUser(username="guest.capacity.b", password_hash=hash_password("guestPass123"), role="member")
            member_b = PgMember(full_name="Guest Capacity B", email="guest.capacity.b@example.test")
            recipient_b.member_profiles.append(member_b)
            db.add_all([recipient_a, recipient_b])
            db.commit()
            recipient_a_id, recipient_b_id = recipient_a.id, recipient_b.id
            member_b_id = member_b.id
        self.tokens["guest_capacity_a"] = create_access_token(recipient_a_id)[0]
        self.tokens["guest_capacity_b"] = create_access_token(recipient_b_id)[0]
        first = self.call("POST", "/api/me/guest-passes", "member")[1]
        second = self.call("POST", "/api/me/guest-passes", "member")[1]
        expired = self.call("POST", "/api/me/guest-passes", "member")[1]
        with self.sessions() as db:
            expired_row = db.get(PgGuestPass, expired["id"])
            expired_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        class_path = f"/api/classes/{self.ids['class']}"
        self.assertEqual(self.call("POST", class_path + "/guest-pass/validate", "guest_capacity_a", {"code": expired["code"]})[0], 409)
        first_booking_status, first_booking = self.call("POST", class_path + "/book", "guest_capacity_a", {"guest_pass_code": first["code"]})
        self.assertEqual(first_booking_status, 201, first_booking)
        self.assertEqual(self.call("POST", class_path + "/book", "guest_capacity_a", {"guest_pass_code": second["code"]})[0], 409, "duplicate class booking rejected")
        self.assertEqual(self.call("POST", class_path + "/book", "guest_capacity_b", {"guest_pass_code": second["code"]})[0], 409, "capacity is enforced")

        # Force a post-flush exception and prove both booking and redemption stay uncommitted.
        self.assertEqual(self.call("DELETE", class_path + "/booking", "guest_capacity_a")[0], 204)
        rollback_pass = self.call("POST", "/api/me/guest-passes", "member")[1]
        with patch("app.postgres_api._record_booking_event", side_effect=RuntimeError("test rollback")):
            with self.assertRaises(RuntimeError):
                asgi_request(
                    self.app, "POST", class_path + "/book",
                    {"guest_pass_code": rollback_pass["code"]}, self.tokens["guest_capacity_b"],
                )
        with self.sessions() as db:
            saved_pass = db.get(PgGuestPass, rollback_pass["id"])
            self.assertIsNone(saved_pass.redeemed_at)
            self.assertIsNone(saved_pass.booking_id)
            self.assertIsNone(saved_pass.redeemed_by_member_id)
            self.assertIsNone(db.scalar(select(PgBooking.id).where(
                PgBooking.member_id == member_b_id,
                PgBooking.gym_class_id == self.ids["class"],
                PgBooking.status == "confirmed",
            )))

    def test_class_reviews_require_owner_attendance_and_preserve_historical_reviews(self):
        with self.sessions() as db:
            completed = PgClass(
                title="Completed Review Class",
                starts_at=datetime.now(timezone.utc) - timedelta(days=2),
                ends_at=datetime.now(timezone.utc) - timedelta(days=2) + timedelta(minutes=45),
                capacity=5,
                price=Decimal("0"),
                trainer_id=self.ids["trainer"],
            )
            upcoming = PgClass(
                title="Upcoming Review Class",
                starts_at=datetime.now(timezone.utc) + timedelta(days=2),
                ends_at=datetime.now(timezone.utc) + timedelta(days=2, minutes=45),
                capacity=5,
                price=Decimal("0"),
            )
            in_progress = PgClass(
                title="In Progress Review Class",
                starts_at=datetime.now(timezone.utc) - timedelta(minutes=10),
                ends_at=datetime.now(timezone.utc) + timedelta(minutes=35),
                capacity=5,
                price=Decimal("0"),
            )
            unknown_end = PgClass(
                title="Unknown End Review Class",
                starts_at=datetime.now(timezone.utc) - timedelta(days=1),
                ends_at=None,
                capacity=5,
                price=Decimal("0"),
            )
            legacy_completed = PgClass(
                title="Legacy Review Class",
                starts_at=datetime.now(timezone.utc) - timedelta(days=3),
                ends_at=datetime.now(timezone.utc) - timedelta(days=3) + timedelta(minutes=45),
                capacity=5,
                price=Decimal("0"),
                # Existing class assignments do not prove which trainer was
                # assigned when a historical review was originally created.
                trainer_id=self.ids["trainer"],
            )
            db.add_all([completed, upcoming, in_progress, unknown_end, legacy_completed])
            db.flush()
            own_completed = PgBooking(member_id=self.member.id, gym_class_id=completed.id, status="confirmed")
            own_upcoming = PgBooking(member_id=self.member.id, gym_class_id=upcoming.id, status="confirmed")
            own_in_progress = PgBooking(member_id=self.member.id, gym_class_id=in_progress.id, status="confirmed")
            own_unknown_end = PgBooking(member_id=self.member.id, gym_class_id=unknown_end.id, status="confirmed")
            own_legacy_completed = PgBooking(member_id=self.member.id, gym_class_id=legacy_completed.id, status="confirmed")
            other_user = PgUser(username="review.other", password_hash="hash", role="member")
            other_member = PgMember(full_name="Review Other", email="review-other@example.test")
            other_user.member_profiles.append(other_member)
            db.add_all([own_completed, own_upcoming, own_in_progress, own_unknown_end, own_legacy_completed, other_user])
            db.flush()
            other_completed = PgBooking(
                member_id=other_member.id,
                gym_class_id=completed.id,
                status="confirmed",
            )
            db.add(other_completed)
            db.flush()
            db.add(PgClassAttendance(
                booking_id=own_completed.id,
                trainer_id=self.ids["trainer"],
                status="attended",
                checked_in_at=datetime.now(timezone.utc) - timedelta(days=2),
            ))
            db.add(PgClassAttendance(
                booking_id=other_completed.id,
                trainer_id=self.ids["trainer"],
                status="attended",
                checked_in_at=datetime.now(timezone.utc) - timedelta(days=2),
            ))
            # A legacy review remains readable even though no attendance row
            # exists; do not invent attendance to make it newly reviewable.
            db.add(PgClassReview(
                booking_id=own_legacy_completed.id,
                member_id=self.member.id,
                class_id=legacy_completed.id,
                rating=4,
                comment="Historical review without attendance data",
            ))
            db.commit()
            completed_id, upcoming_id = completed.id, upcoming.id
            completed_booking_id, upcoming_booking_id = own_completed.id, own_upcoming.id
            other_completed_booking_id = other_completed.id
            in_progress_booking_id, unknown_end_booking_id = own_in_progress.id, own_unknown_end.id
            legacy_completed_id, legacy_booking_id = legacy_completed.id, own_legacy_completed.id
            other_user_id = other_user.id
        self.tokens["other"] = create_access_token(other_user_id)[0]

        empty_summary_code, empty_summary = self.call("GET", f"/api/classes/{completed_id}")
        self.assertEqual(empty_summary_code, 200)
        self.assertEqual((empty_summary["average_rating"], empty_summary["review_count"]), (None, 0))
        self.assertEqual(self.call("GET", "/api/me/reviewable-classes")[0], 401)
        code, reviewable = self.call("GET", "/api/me/reviewable-classes", "member")
        self.assertEqual(code, 200)
        self.assertEqual([row["booking_id"] for row in reviewable], [completed_booking_id])
        self.assertIsNone(reviewable[0]["review"])
        self.assertEqual(self.call("GET", "/api/me/reviewable-classes", "staff")[0], 403)
        self.assertEqual(
            self.call("PUT", f"/api/me/bookings/{in_progress_booking_id}/review", "member", {"rating": 5, "comment": "Still in class"})[0],
            409,
        )
        self.assertEqual(
            self.call("PUT", f"/api/me/bookings/{unknown_end_booking_id}/review", "member", {"rating": 5, "comment": "Unknown end"})[0],
            409,
        )
        self.assertEqual(
            self.call("PUT", f"/api/me/bookings/{upcoming_booking_id}/review", "member", {"rating": 5, "comment": "Too early"})[0],
            409,
        )
        self.assertEqual(
            self.call("PUT", f"/api/me/bookings/{legacy_booking_id}/review", "member", {"rating": 5, "comment": "No attendance"})[0],
            403,
        )
        # Assignment changed after session attendance but before review. The
        # trainer rating must use the session snapshot, not today's assignment.
        with self.sessions() as db:
            replacement_before_review = PgTrainer(
                full_name="Review Coach Changed Before Review",
                email="review-coach-before@example.test",
                specialization="Mobility",
                experience=4,
            )
            db.add(replacement_before_review)
            db.flush()
            db.get(PgClass, completed_id).trainer_id = replacement_before_review.id
            replacement_before_review_id = replacement_before_review.id
            db.commit()
        code, saved = self.call(
            "PUT", f"/api/me/bookings/{completed_booking_id}/review", "member", {"rating": 4, "comment": "Good session"}
        )
        self.assertEqual(code, 200)
        self.assertEqual(saved["rating"], 4)
        self.assertIsNone(saved["member_name"])
        with self.sessions() as db:
            saved_review = db.scalar(select(PgClassReview).where(PgClassReview.booking_id == completed_booking_id))
            self.assertEqual(saved_review.trainer_id, self.ids["trainer"])
            historical_review = db.scalar(select(PgClassReview).where(PgClassReview.booking_id == legacy_booking_id))
            self.assertIsNone(historical_review.trainer_id)
        trainer_code_before_change, trainer_rows_before_change = self.call("GET", "/api/trainers")
        self.assertEqual(trainer_code_before_change, 200)
        trainers_before_change = {item["id"]: item for item in trainer_rows_before_change}
        self.assertEqual(trainers_before_change[self.ids["trainer"]]["review_count"], 1)
        self.assertEqual(trainers_before_change[replacement_before_review_id]["review_count"], 0)
        summary_code, summary = self.call("GET", f"/api/classes/{completed_id}")
        self.assertEqual(summary_code, 200)
        self.assertEqual((summary["average_rating"], summary["review_count"]), (4.0, 1))
        updated_code, updated = self.call(
            "PUT", f"/api/me/bookings/{completed_booking_id}/review", "member", {"rating": 5, "comment": "Excellent"}
        )
        self.assertEqual(updated_code, 200)
        self.assertEqual(updated["id"], saved["id"])
        self.assertEqual(updated["rating"], 5)
        _, updated_summary = self.call("GET", f"/api/classes/{completed_id}")
        self.assertEqual((updated_summary["average_rating"], updated_summary["review_count"]), (5.0, 1))
        other_review_code, other_review = self.call(
            "PUT", f"/api/me/bookings/{other_completed_booking_id}/review", "other", {"rating": 3, "comment": "Good"}
        )
        self.assertEqual(other_review_code, 200)
        _, combined_summary = self.call("GET", f"/api/classes/{completed_id}")
        self.assertEqual((combined_summary["average_rating"], combined_summary["review_count"]), (4.0, 2))
        own_second_edit_code, own_second_edit = self.call(
            "PUT", f"/api/me/bookings/{completed_booking_id}/review", "member", {"rating": 1, "comment": "Updated"}
        )
        self.assertEqual(own_second_edit_code, 200)
        _, edited_summary = self.call("GET", f"/api/classes/{completed_id}")
        self.assertEqual((edited_summary["average_rating"], edited_summary["review_count"]), (2.0, 2))
        _, schedule = self.call("GET", f"/api/classes?search=Completed%20Review%20Class")
        schedule_class = next(item for item in schedule if item["id"] == completed_id)
        self.assertEqual((schedule_class["average_rating"], schedule_class["review_count"]), (2.0, 2))
        self.assertEqual(
            self.call("PUT", f"/api/me/bookings/{completed_booking_id}/review", "other", {"rating": 4, "comment": "Not owner"})[0],
            404,
        )
        public_code, public_reviews = self.call("GET", f"/api/classes/{completed_id}/reviews")
        self.assertEqual(public_code, 200)
        self.assertEqual(len(public_reviews), 2)
        self.assertNotIn("member_email", public_reviews[0])
        legacy_code, legacy_reviews = self.call("GET", f"/api/classes/{legacy_completed_id}/reviews")
        self.assertEqual(legacy_code, 200)
        self.assertEqual(len(legacy_reviews), 1)
        self.assertEqual(legacy_reviews[0]["comment"], "Historical review without attendance data")
        legacy_detail = self.call("GET", f"/api/classes/{legacy_completed_id}")[1]
        self.assertEqual((legacy_detail["average_rating"], legacy_detail["review_count"]), (4.0, 1))
        with self.sessions() as db:
            reassigned_trainer = PgTrainer(
                full_name="Reassigned Review Coach",
                email="reassigned-review-coach@example.test",
                specialization="Mobility",
                experience=4,
            )
            db.add(reassigned_trainer)
            db.flush()
            reassigned_trainer_id = reassigned_trainer.id
            completed_class = db.get(PgClass, completed_id)
            completed_class.trainer_id = reassigned_trainer_id
            db.commit()
        trainer_code, trainer_rows = self.call("GET", "/api/trainers")
        self.assertEqual(trainer_code, 200)
        trainer_by_id = {item["id"]: item for item in trainer_rows}
        self.assertEqual(trainer_by_id[self.ids["trainer"]]["review_count"], 2)
        self.assertEqual(trainer_by_id[self.ids["trainer"]]["average_rating"], 2.0)
        self.assertEqual(trainer_by_id[replacement_before_review_id]["review_count"], 0)
        self.assertEqual(trainer_by_id[reassigned_trainer_id]["review_count"], 0)
        self.assertIsNone(trainer_by_id[reassigned_trainer_id]["average_rating"])
        _, reassigned_class_detail = self.call("GET", f"/api/classes/{completed_id}")
        self.assertEqual((reassigned_class_detail["average_rating"], reassigned_class_detail["review_count"]), (2.0, 2))
        self.assertEqual(
            self.call("PUT", f"/api/me/bookings/{upcoming_booking_id}/review", "other", {"rating": 4, "comment": "Not owner"})[0],
            404,
        )

    def test_new_review_does_not_infer_trainer_for_historical_attendance(self):
        with self.sessions() as db:
            completed = PgClass(
                title="Historical Attendance Snapshot Missing",
                starts_at=datetime.now(timezone.utc) - timedelta(days=2),
                ends_at=datetime.now(timezone.utc) - timedelta(days=2) + timedelta(minutes=45),
                capacity=5,
                price=Decimal("0"),
                trainer_id=self.ids["trainer"],
            )
            db.add(completed)
            db.flush()
            booking = PgBooking(member_id=self.member.id, gym_class_id=completed.id, status="confirmed")
            db.add(booking)
            db.flush()
            db.add(PgClassAttendance(
                booking_id=booking.id,
                status="attended",
                checked_in_at=datetime.now(timezone.utc) - timedelta(days=2),
                trainer_id=None,
            ))
            db.commit()
            booking_id = booking.id
        code, _result = self.call(
            "PUT", f"/api/me/bookings/{booking_id}/review", "member", {"rating": 5, "comment": "Good"}
        )
        self.assertEqual(code, 200)
        with self.sessions() as db:
            review = db.scalar(select(PgClassReview).where(PgClassReview.booking_id == booking_id))
            self.assertIsNone(review.trainer_id)

    def test_review_submit_stays_compatible_before_trainer_snapshot_migration(self):
        with self.sessions() as db:
            completed = PgClass(
                title="Review Before Snapshot Migration",
                starts_at=datetime.now(timezone.utc) - timedelta(days=2),
                ends_at=datetime.now(timezone.utc) - timedelta(days=2) + timedelta(minutes=45),
                capacity=5,
                price=Decimal("0"),
                trainer_id=self.ids["trainer"],
            )
            db.add(completed)
            db.flush()
            booking = PgBooking(member_id=self.member.id, gym_class_id=completed.id, status="confirmed")
            db.add(booking)
            db.flush()
            db.add(PgClassAttendance(
                booking_id=booking.id,
                status="attended",
                checked_in_at=datetime.now(timezone.utc) - timedelta(days=2),
            ))
            db.commit()
            booking_id = booking.id

        statements = []
        def record_insert(_connection, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("INSERT INTO CLASS_REVIEWS"):
                statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", record_insert)
        try:
            with patch("app.postgres_api._column_exists", return_value=False):
                code, result = self.call(
                    "PUT", f"/api/me/bookings/{booking_id}/review", "member", {"rating": 5, "comment": "Good"}
                )
        finally:
            event.remove(self.engine, "before_cursor_execute", record_insert)

        self.assertEqual(code, 200)
        self.assertEqual(result["rating"], 5)
        self.assertEqual(len(statements), 1)
        self.assertNotIn("trainer_id", statements[0].casefold())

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
