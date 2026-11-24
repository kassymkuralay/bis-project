"""Tests for the AI support chat (owner: Nazym, Week 13).

Gemini is never called for real: call_gemini is replaced with a fake,
so the tests need no API key and no internet.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sqlalchemy.orm import sessionmaker

from app import support
from app.auth import get_db
from app.database import Base
from app.main import app
from app.models import User
from app.security import create_access_token
from test_trainers import _asgi_request, _sqlite_engine


class SupportChatTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = _sqlite_engine(str(Path(self.temp_dir.name) / "support.sqlite"))
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.sessions() as db:
            aru = User(name="Aru", email="aru@example.test", password_hash="x", role="member")
            db.add(aru)
            db.commit()
            self.token = create_access_token(aru.id)[0]

        def override_db():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        support._recent_requests.clear()

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()
        self.temp_dir.cleanup()

    def ask(self, body, token="default"):
        return _asgi_request("POST", "/api/support/chat", body, self.token if token == "default" else token)

    def test_login_is_required(self):
        self.assertEqual(self.ask({"message": "hi"}, token=None)[0], 401)

    def test_ai_answer_uses_schedule_and_own_bookings(self):
        captured = {}

        def fake_gemini(system_prompt, history, message):
            captured["prompt"], captured["message"] = system_prompt, message
            return "Morning Yoga starts at 09:00."

        body = {
            "message": "What classes are tomorrow?",
            "language": "en",
            "context": {
                "classes": [{"title": "Morning Yoga", "trainer": "Aidos", "starts_at": "2030-01-01T04:00:00Z", "remaining_capacity": 3}],
                "my_bookings": [{"title": "Evening Boxing", "starts_at": "2030-01-01T14:00:00Z"}],
            },
        }
        with mock.patch.object(support, "call_gemini", side_effect=fake_gemini):
            status, reply = self.ask(body)
        self.assertEqual(status, 200)
        self.assertEqual(reply, {"reply": "Morning Yoga starts at 09:00.", "source": "ai"})
        self.assertIn("Morning Yoga", captured["prompt"])
        self.assertIn("Evening Boxing", captured["prompt"])
        self.assertIn("Aru", captured["prompt"])
        self.assertIn("if unclear, use English", captured["prompt"])
        self.assertIn("tomorrow is", captured["prompt"])

    def test_without_key_faq_answers_in_users_language(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            status, reply = self.ask({"message": "Как отменить бронирование?", "language": "ru"})
        self.assertEqual(status, 200)
        self.assertEqual(reply["source"], "faq")
        self.assertIn("Мои бронирования", reply["reply"])

    def test_gemini_error_falls_back_to_faq(self):
        with mock.patch.object(support, "call_gemini", side_effect=RuntimeError("quota")):
            status, reply = self.ask({"message": "Қалай төлеймін?", "language": "kk"})
        self.assertEqual(status, 200)
        self.assertEqual(reply["source"], "faq")
        self.assertIn("Төлемдер", reply["reply"])

    def test_rate_limit_and_validation(self):
        self.assertEqual(self.ask({"message": ""})[0], 422)
        with mock.patch.object(support, "call_gemini", return_value="ok"):
            for _ in range(support.RATE_LIMIT_REQUESTS):
                self.assertEqual(self.ask({"message": "hi"})[0], 200)
            self.assertEqual(self.ask({"message": "hi"})[0], 429)


if __name__ == "__main__":
    unittest.main()
