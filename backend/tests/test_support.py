"""Tests for the AI support chat (owner: Nazym, Weeks 13-14).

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
        self.assertIn("unverified browser snapshot", captured["prompt"])
        self.assertIn("Never confirm a booking, payment, price, or available seat", captured["prompt"])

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

    def test_gemini_socket_timeout_uses_remaining_overall_budget(self):
        with mock.patch.object(support.time, "monotonic", return_value=100.0):
            with mock.patch.object(support.urllib.request, "urlopen", side_effect=TimeoutError("slow")) as urlopen:
                with self.assertRaises(support._TryNextModel):
                    support._post_with_retry(
                        "https://example.test/generate",
                        b"{}",
                        "test-key",
                        deadline=104.0,
                    )
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 4.0)

    def test_gemini_models_share_one_overall_deadline(self):
        with mock.patch.dict(os.environ, {
            "GEMINI_API_KEY": "test-key",
            "GEMINI_MODEL": "first,second,third",
        }):
            with mock.patch.object(support.time, "monotonic", side_effect=[100.0, 100.0, 119.0]):
                with mock.patch.object(support, "_post_with_retry", side_effect=support._TryNextModel("slow")) as post:
                    with self.assertRaisesRegex(RuntimeError, "overall timeout"):
                        support.call_gemini("prompt", [], "question")
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs["deadline"], 100.0 + support.OVERALL_TIMEOUT_SECONDS)

    # ---------------------------------------------------------- Week 14
    def _soon(self, days, hour_utc):
        from datetime import datetime, timedelta, timezone
        start = (datetime.now(timezone.utc) + timedelta(days=days)).replace(hour=hour_utc, minute=0, second=0, microsecond=0)
        return start.isoformat().replace("+00:00", "Z")

    def _recommendation_body(self, message, language):
        return {
            "message": message,
            "language": language,
            "context": {
                "classes": [
                    {"title": "Morning Yoga", "class_type": "yoga", "trainer": "Aidos", "starts_at": self._soon(2, 4), "remaining_capacity": 4},
                    {"title": "Evening Boxing", "class_type": "boxing", "trainer": "Arman", "starts_at": self._soon(2, 13), "remaining_capacity": 4},
                ],
                "booking_history": [
                    {"title": "Morning Yoga", "class_type": "yoga", "trainer": "Aidos", "starts_at": self._soon(-5, 4)},
                ],
            },
        }

    def test_prompt_contains_recommendations_chosen_by_code(self):
        captured = {}

        def fake_gemini(system_prompt, history, message):
            captured["prompt"] = system_prompt
            return "Try Morning Yoga."

        with mock.patch.object(support, "call_gemini", side_effect=fake_gemini):
            status, _ = self.ask(self._recommendation_body("What should I attend?", "en"))
        self.assertEqual(status, 200)
        section = captured["prompt"].split("Potential recommendations", 1)[1]
        self.assertIn("Morning Yoga", section)
        self.assertIn("you often choose yoga", section)
        self.assertNotIn("Evening Boxing", section)

    def test_recommendations_work_without_gemini(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            status, reply = self.ask(self._recommendation_body("Маған қандай сабақ ұсынасыз?", "kk"))
        self.assertEqual(status, 200)
        self.assertEqual(reply["source"], "faq")
        self.assertIn("Morning Yoga", reply["reply"])
        self.assertIn("жиі таңдайсыз", reply["reply"])
        self.assertNotIn("Evening Boxing", reply["reply"])

    def test_empty_gemini_model_uses_the_default_list(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "  "}):
            with mock.patch.object(support, "_post_with_retry", return_value={
                "candidates": [{"content": {"parts": [{"text": "hello"}]}}]
            }) as post:
                self.assertEqual(support.call_gemini("prompt", [], "question"), "hello")
        first_model = support.DEFAULT_GEMINI_MODELS.split(",")[0]
        self.assertIn(first_model, post.call_args.args[0])

    def test_rate_limit_and_validation(self):
        self.assertEqual(self.ask({"message": ""})[0], 422)
        with mock.patch.object(support, "call_gemini", return_value="ok"):
            for _ in range(support.RATE_LIMIT_REQUESTS):
                self.assertEqual(self.ask({"message": "hi"})[0], 200)
            self.assertEqual(self.ask({"message": "hi"})[0], 429)


if __name__ == "__main__":
    unittest.main()
