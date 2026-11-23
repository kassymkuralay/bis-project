import os

# Keep test collection isolated from the developer's configured database.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"

import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.auth import get_db
from app.database import Base
from app.main import app
from app.models import GymClass, Trainer, User
from app.security import create_access_token, hash_password
from migrations.add_trainers import upgrade


def _sqlite_engine(path: str):
    test_engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(test_engine, "connect")
    def _enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return test_engine


def _asgi_request(method: str, url: str, body=None, token: str | None = None):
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
    response_start = next(item for item in sent if item["type"] == "http.response.start")
    response_body = b"".join(
        item.get("body", b"") for item in sent if item["type"] == "http.response.body"
    )
    return response_start["status"], json.loads(response_body) if response_body else None


class MigrationTests(unittest.TestCase):
    def test_migration_preserves_old_data_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "legacy.sqlite")
            legacy_engine = _sqlite_engine(path)
            with legacy_engine.begin() as connection:
                connection.exec_driver_sql(
                    "CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(100) NOT NULL, "
                    "email VARCHAR(254) NOT NULL UNIQUE, password_hash VARCHAR(512) NOT NULL, "
                    "role VARCHAR(20) NOT NULL, created_at DATETIME NOT NULL)"
                )
                connection.exec_driver_sql(
                    "CREATE TABLE gym_classes (id INTEGER PRIMARY KEY, title VARCHAR(120) NOT NULL, "
                    "description VARCHAR(1000) NOT NULL, trainer VARCHAR(100) NOT NULL, "
                    "starts_at DATETIME NOT NULL, duration_minutes INTEGER NOT NULL, "
                    "capacity INTEGER NOT NULL, booked_count INTEGER NOT NULL, location VARCHAR(120) NOT NULL)"
                )
                connection.exec_driver_sql(
                    "CREATE TABLE bookings (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, "
                    "gym_class_id INTEGER NOT NULL, status VARCHAR(20) NOT NULL, created_at DATETIME NOT NULL, "
                    "FOREIGN KEY(user_id) REFERENCES users(id), "
                    "FOREIGN KEY(gym_class_id) REFERENCES gym_classes(id))"
                )
                connection.exec_driver_sql(
                    "CREATE TABLE revoked_tokens (jti VARCHAR(64) PRIMARY KEY, expires_at DATETIME NOT NULL)"
                )
                connection.exec_driver_sql(
                    "INSERT INTO users VALUES (1, 'Member', 'member@example.test', 'hash', 'member', '2026-01-01')"
                )
                connection.exec_driver_sql(
                    "INSERT INTO gym_classes VALUES (1, 'Yoga', '', 'Legacy Trainer', "
                    "'2026-01-02', 45, 10, 1, 'Studio A')"
                )
                connection.exec_driver_sql(
                    "INSERT INTO bookings VALUES (1, 1, 1, 'booked', '2026-01-01')"
                )
                connection.exec_driver_sql(
                    "INSERT INTO revoked_tokens VALUES ('revoked-test-token', '2027-01-01')"
                )

            upgrade(legacy_engine)
            upgrade(legacy_engine)

            with legacy_engine.connect() as connection:
                class_row = connection.execute(
                    text("SELECT trainer, trainer_id, booked_count FROM gym_classes WHERE id=1")
                ).one()
                self.assertEqual(class_row.trainer, "Legacy Trainer")
                self.assertIsNone(class_row.trainer_id)
                self.assertEqual(class_row.booked_count, 1)
                self.assertEqual(connection.execute(text("SELECT count(*) FROM bookings")).scalar_one(), 1)
                self.assertEqual(connection.execute(text("SELECT count(*) FROM revoked_tokens")).scalar_one(), 1)
                self.assertEqual(
                    {column["name"] for column in inspect(connection).get_columns("trainers")},
                    {"id", "full_name", "specialization", "experience", "description"},
                )
                self.assertTrue(
                    any(
                        foreign_key["constrained_columns"] == ["trainer_id"]
                        and foreign_key["referred_table"] == "trainers"
                        for foreign_key in inspect(connection).get_foreign_keys("gym_classes")
                    )
                )
                self.assertIn(
                    "ix_gym_classes_trainer_id",
                    {index["name"] for index in inspect(connection).get_indexes("gym_classes")},
                )
            legacy_engine.dispose()


class TrainerApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = _sqlite_engine(str(Path(self.temp_dir.name) / "api.sqlite"))
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.sessions() as db:
            self.member = User(
                name="Member", email="member@example.test", password_hash="unused", role="member"
            )
            self.staff = User(
                name="Staff", email="staff@example.test", password_hash="unused", role="staff"
            )
            self.admin = User(
                name="Admin", email="admin@example.test", password_hash="unused", role="admin"
            )
            db.add_all([self.member, self.staff, self.admin])
            db.commit()
            self.member_id, self.staff_id, self.admin_id = self.member.id, self.staff.id, self.admin.id
        self.tokens = {
            "member": create_access_token(self.member_id)[0],
            "staff": create_access_token(self.staff_id)[0],
            "admin": create_access_token(self.admin_id)[0],
        }

        def override_db():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override_db

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        self.temp_dir.cleanup()

    def request(self, method, path, body=None, role=None):
        return _asgi_request(method, path, body, self.tokens.get(role) if role else None)

    def create_class(self, trainer="Legacy Coach"):
        with self.sessions() as db:
            gym_class = GymClass(
                title="Mobility", description="", trainer=trainer,
                starts_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
                duration_minutes=45, capacity=5, booked_count=0, location="Studio A",
            )
            db.add(gym_class)
            db.commit()
            return gym_class.id

    def test_public_list_staff_admin_mutations_and_validation(self):
        self.assertEqual(self.request("GET", "/api/trainers")[0], 200)
        payload = {
            "full_name": "  Alex   Trainer ",
            "specialization": "Strength",
            "experience": 8,
            "description": "Coaches strength classes.",
        }
        self.assertEqual(self.request("POST", "/api/trainers", payload)[0], 401)
        self.assertEqual(self.request("POST", "/api/trainers", payload, "member")[0], 403)
        status_code, trainer = self.request("POST", "/api/trainers", payload, "staff")
        self.assertEqual(status_code, 201)
        self.assertEqual(trainer["full_name"], "Alex Trainer")
        self.assertEqual(
            self.request("PATCH", f"/api/trainers/{trainer['id']}", {"experience": 9}, "member")[0],
            403,
        )
        self.assertEqual(
            self.request("DELETE", f"/api/trainers/{trainer['id']}", role="member")[0], 403
        )
        self.assertEqual(self.request("POST", "/api/trainers", payload, "admin")[0], 409)
        invalid = {**payload, "full_name": "Invalid Trainer", "experience": 51}
        self.assertEqual(self.request("POST", "/api/trainers", invalid, "admin")[0], 422)
        self.assertEqual(self.request("GET", "/api/trainers?search=strength")[1][0]["id"], trainer["id"])
        status_code, changed = self.request(
            "PATCH", f"/api/trainers/{trainer['id']}", {"specialization": "Mobility"}, "admin"
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(changed["specialization"], "Mobility")

    def test_class_legacy_compatibility_link_update_sync_and_delete_protection(self):
        trainer_payload = {
            "full_name": "Casey Coach", "specialization": "Yoga", "experience": 4,
            "description": None,
        }
        _, trainer = self.request("POST", "/api/trainers", trainer_payload, "staff")
        legacy_class_id = self.create_class()
        legacy_payload = {
            "title": "Legacy API Class", "description": "", "trainer": "Old Coach",
            "starts_at": "2030-01-01T09:00:00Z", "duration_minutes": 45,
            "capacity": 10, "location": "Studio A",
        }
        status_code, legacy_api_class = self.request("POST", "/api/classes", legacy_payload, "staff")
        self.assertEqual(status_code, 201)
        self.assertEqual(legacy_api_class["trainer"], "Old Coach")
        self.assertIsNone(legacy_api_class["trainer_id"])
        linked_payload = {
            "title": "Yoga Flow", "description": "", "trainer_id": trainer["id"],
            "starts_at": "2030-01-01T10:00:00Z", "duration_minutes": 45,
            "capacity": 10, "location": "Studio B",
        }
        status_code, linked = self.request("POST", "/api/classes", linked_payload, "staff")
        self.assertEqual(status_code, 201)
        self.assertEqual(linked["trainer"], "Casey Coach")
        self.assertEqual(linked["trainer_id"], trainer["id"])
        self.assertEqual(self.request("DELETE", f"/api/trainers/{trainer['id']}", role="admin")[0], 409)

        status_code, changed = self.request(
            "PATCH", f"/api/trainers/{trainer['id']}", {"full_name": "Casey C."}, "admin"
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(changed["full_name"], "Casey C.")
        with self.sessions() as db:
            self.assertEqual(db.get(GymClass, linked["id"]).trainer, "Casey C.")
            self.assertEqual(db.get(GymClass, legacy_class_id).trainer_id, None)

        self.assertEqual(
            self.request("PATCH", f"/api/classes/{linked['id']}", {"trainer_id": None}, "staff")[0],
            200,
        )
        self.assertEqual(self.request("DELETE", f"/api/trainers/{trainer['id']}", role="staff")[0], 204)
        self.assertEqual(self.request("GET", "/api/classes")[0], 200)

    def test_existing_auth_profile_booking_and_cancellation_smoke(self):
        registration = {
            "name": "Test Member", "email": "new@example.test", "password": "strongpass123",
            "date_of_birth": "1999-05-15", "terms_accepted": True, "privacy_accepted": True,
        }
        status_code, result = self.request("POST", "/api/auth/register", registration)
        self.assertEqual(status_code, 201)
        token = result["access_token"]
        status_code, signed_in = self.request(
            "POST", "/api/auth/login", {"email": registration["email"], "password": registration["password"]}
        )
        self.assertEqual(status_code, 200)
        self.assertTrue(signed_in["access_token"])
        self.assertEqual(_asgi_request("GET", "/api/auth/me", token=token)[0], 200)
        status_code, profile = _asgi_request(
            "PATCH", "/api/auth/me", {"name": "Updated Member", "email": "updated@example.test"}, token
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(profile["name"], "Updated Member")

        class_id = self.create_class()
        status_code, booking = _asgi_request("POST", f"/api/classes/{class_id}/book", token=token)
        self.assertEqual(status_code, 201)
        self.assertEqual(booking["gym_class"]["trainer"], "Legacy Coach")
        status_code, bookings = _asgi_request("GET", "/api/me/bookings", token=token)
        self.assertEqual(status_code, 200)
        self.assertEqual(len(bookings), 1)
        self.assertEqual(_asgi_request("DELETE", f"/api/classes/{class_id}/booking", token=token)[0], 204)


if __name__ == "__main__":
    unittest.main()
