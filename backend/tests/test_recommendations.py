"""Tests for personal class recommendations (owner: Nazym, Week 14).

The recommendation logic is plain Python, so these tests need no database,
no Gemini key and no internet.
"""

import unittest
from datetime import datetime, timedelta, timezone

from app.recommendations import explain, recommend_classes
from app.support import ClassContext

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)  # Tue 1 Dec, 11:00 in Almaty


def gym_class(title, class_type, trainer, days, hour_utc, places=5):
    start = (NOW + timedelta(days=days)).replace(hour=hour_utc, minute=0)
    return ClassContext(
        title=title, class_type=class_type, trainer=trainer,
        starts_at=start.isoformat().replace("+00:00", "Z"), remaining_capacity=places,
    )


class RecommendationTests(unittest.TestCase):
    def test_prefers_the_users_usual_type_trainer_and_time(self):
        history = [
            gym_class("Morning Yoga", "yoga", "Aidos Seitkali", -7, 4),
            gym_class("Morning Yoga", "yoga", "Aidos Seitkali", -3, 4),
        ]
        upcoming = [
            gym_class("Evening Boxing", "boxing", "Arman Zhaksylyk", 1, 13),
            gym_class("Stretching", "yoga", "Dana Ospan", 2, 13),
            gym_class("Morning Yoga", "yoga", "Aidos Seitkali", 3, 4),
        ]
        recs = recommend_classes(upcoming, [], history, now=NOW)
        self.assertEqual([r.gym_class.title for r in recs], ["Morning Yoga", "Stretching"])
        self.assertEqual(recs[0].reasons, ["same_type", "same_trainer", "usual_time"])
        self.assertIn("Aidos Seitkali", explain(recs[0], "en"))

    def test_skips_booked_full_past_and_far_away_classes(self):
        booked = gym_class("Morning Yoga", "yoga", "Aidos", 1, 4)
        upcoming = [
            booked,
            gym_class("Full Yoga", "yoga", "Aidos", 1, 5, places=0),
            gym_class("Old Yoga", "yoga", "Aidos", -1, 4),
            gym_class("Far Yoga", "yoga", "Aidos", 30, 4),
            gym_class("Open Yoga", "yoga", "Aidos", 2, 4),
        ]
        recs = recommend_classes(upcoming, [booked], now=NOW)
        self.assertEqual([r.gym_class.title for r in recs], ["Open Yoga"])

    def test_same_title_and_time_at_different_branch_is_not_treated_as_booked_class(self):
        booked = gym_class("Morning Yoga", "yoga", "Aidos", 1, 4)
        booked.class_id = 10
        other_branch = gym_class("Morning Yoga", "yoga", "Aidos", 1, 4)
        other_branch.class_id = 11
        recs = recommend_classes([other_branch], [booked], now=NOW)
        self.assertEqual([item.gym_class.class_id for item in recs], [11])

    def test_new_user_gets_the_soonest_classes_with_places(self):
        upcoming = [gym_class(f"Class {day}", "pilates", "Dana", day, 6) for day in (4, 1, 3, 2)]
        recs = recommend_classes(upcoming, [], now=NOW)
        self.assertEqual([r.gym_class.title for r in recs], ["Class 1", "Class 2", "Class 3"])
        self.assertEqual(recs[0].reasons, ["new_user"])
        self.assertIn("check current availability", explain(recs[0], "en"))

    def test_reasons_are_translated(self):
        history = [gym_class("Boxing", "boxing", "Arman", -2, 13)]
        recs = recommend_classes([gym_class("Boxing", "boxing", "Arman", 2, 13)], [], history, now=NOW)
        self.assertIn("Arman", explain(recs[0], "kk"))
        self.assertIn("жаттықтырушымен", explain(recs[0], "kk"))
        self.assertIn("тренера", explain(recs[0], "ru"))


if __name__ == "__main__":
    unittest.main()
