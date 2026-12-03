"""Personal class recommendations for the AI support chat (owner: Nazym, Week 14).

The system, not the AI, decides what to recommend: this module scores upcoming
classes against the user's own booking history with simple, explainable rules.
The AI only puts the result into friendly words, so it cannot invent classes.

Scoring (higher is better):
- +3 for every past/active booking of the same class type (e.g. "yoga")
- +2 for every booking with the same trainer
- +1 if the class starts within one hour of the user's usual training time
Classes the user already booked, full classes and classes more than
14 days away are never recommended. A user without history gets the
soonest classes that still have places ("new user" reason).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Protocol, Sequence

ALMATY = timezone(timedelta(hours=5))
LOOKAHEAD_DAYS = 14
MAX_RECOMMENDATIONS = 3


class ClassLike(Protocol):
    """Any object with these fields (the chat's ClassContext model fits)."""

    class_id: int | None
    title: str
    trainer: str
    class_type: str | None
    starts_at: str
    remaining_capacity: int | None


@dataclass
class Recommendation:
    gym_class: ClassLike
    score: int
    reasons: list[str] = field(default_factory=list)  # codes: same_type, same_trainer, usual_time, new_user


def parse_start(value: str) -> datetime | None:
    """ISO text -> aware datetime (naive values are treated as UTC, like the rest of the app)."""
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _key(item: ClassLike) -> tuple[str, int | str, str | None]:
    # Prefer the stable class identity: separate branches can schedule an
    # identically named class at the same time. Keep the legacy fallback for
    # older clients that do not send class_id.
    if item.class_id is not None:
        return "id", item.class_id, None
    return "legacy", f"{item.title.strip().casefold()}|{item.starts_at}", _norm(getattr(item, "location", None))


def _norm(value: str | None) -> str:
    return (value or "").strip().casefold()


def recommend_classes(
    upcoming: Sequence[ClassLike],
    my_bookings: Sequence[ClassLike],
    booking_history: Sequence[ClassLike] = (),
    now: datetime | None = None,
) -> list[Recommendation]:
    now = now or datetime.now(timezone.utc)
    horizon = now + timedelta(days=LOOKAHEAD_DAYS)
    already_booked = {_key(item) for item in my_bookings}

    # The user's profile: what, with whom and at what hour they usually train.
    history = list(my_bookings) + list(booking_history)
    types = Counter(_norm(item.class_type) for item in history if _norm(item.class_type))
    trainers = Counter(_norm(item.trainer) for item in history if _norm(item.trainer))
    hours = [moment.astimezone(ALMATY).hour for item in history if (moment := parse_start(item.starts_at))]
    usual_hour = round(sum(hours) / len(hours)) if hours else None

    results: list[Recommendation] = []
    for item in upcoming:
        start = parse_start(item.starts_at)
        if start is None or not (now <= start <= horizon):
            continue
        if _key(item) in already_booked or item.remaining_capacity == 0:
            continue
        rec = Recommendation(gym_class=item, score=0)
        if types[_norm(item.class_type)]:
            rec.score += 3 * types[_norm(item.class_type)]
            rec.reasons.append("same_type")
        if trainers[_norm(item.trainer)]:
            rec.score += 2 * trainers[_norm(item.trainer)]
            rec.reasons.append("same_trainer")
        if usual_hour is not None and abs(start.astimezone(ALMATY).hour - usual_hour) <= 1:
            rec.score += 1
            rec.reasons.append("usual_time")
        if not history:
            rec.reasons.append("new_user")
        results.append(rec)

    if history:
        results = [rec for rec in results if rec.score > 0]
    # Best score first; for equal scores the sooner class wins.
    results.sort(key=lambda rec: (-rec.score, parse_start(rec.gym_class.starts_at)))
    return results[:MAX_RECOMMENDATIONS]


REASON_TEXT = {
    "en": {"same_type": "you often choose {type}", "same_trainer": "you have trained with {trainer}",
           "usual_time": "it is at your usual time", "new_user": "it starts soon; check current availability"},
    "ru": {"same_type": "вы часто выбираете {type}", "same_trainer": "вы уже занимались у тренера {trainer}",
           "usual_time": "это ваше привычное время", "new_user": "занятие скоро; проверьте наличие мест"},
    "kk": {"same_type": "сіз {type} сабағын жиі таңдайсыз", "same_trainer": "сіз {trainer} жаттықтырушымен жаттыққансыз",
           "usual_time": "бұл сіздің әдеттегі уақытыңыз", "new_user": "сабақ жақында; бос орынды тексеріңіз"},
}


def explain(rec: Recommendation, language: str) -> str:
    texts = REASON_TEXT.get(language, REASON_TEXT["en"])
    item = rec.gym_class
    return ", ".join(
        texts[code].format(type=item.class_type or item.title, trainer=item.trainer) for code in rec.reasons
    )
