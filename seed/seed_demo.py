"""Demo data for local development (SQLite only).

Creates demo accounts, trainers and upcoming classes so a new person can try
the whole system in a minute. Safe to run more than once: existing rows are
kept, missing ones are added. It refuses to touch PostgreSQL (the deployed
database), so it can never overwrite real data.

Run from the backend folder (with the virtual environment active):

    cd backend
    python ../seed/seed_demo.py

Demo passwords below are for local testing only. They are not used anywhere
in production.
"""

import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import Booking, GymClass, Trainer, User  # noqa: E402
from app.security import hash_password  # noqa: E402

ALMATY = timezone(timedelta(hours=5))

DEMO_USERS = [
    # (name, email, role, demo password)
    ("Gym Administrator", "admin@gym.kz", "admin", "AdminDemo123!"),
    ("Aru Member", "aru@gym.kz", "member", "MemberDemo123!"),
]

DEMO_TRAINERS = [
    # (full name, specialization, years of experience, description)
    ("Aidos Seitkali", "Yoga", 6, "Calm, technique-first yoga and mobility."),
    ("Dana Nurlanova", "Pilates", 5, "Core strength and posture."),
    ("Arman Zhaksylyk", "Boxing", 8, "Boxing technique and cardio."),
]

DEMO_CLASSES = [
    # (title, trainer, days from today, Almaty hour, minutes, capacity, studio, price KZT, description)
    ("Morning Yoga", "Aidos Seitkali", 1, 9, 45, 12, "Studio A", 0, "Gentle morning yoga and stretching"),
    ("Pilates Core", "Dana Nurlanova", 2, 10, 45, 20, "Studio B", 2500, "Core strength and posture"),
    ("Evening Boxing", "Arman Zhaksylyk", 2, 18, 60, 15, "Main Hall", 3000, "Boxing technique and cardio workout"),
    ("Stretch & Mobility", "Aidos Seitkali", 3, 19, 40, 10, "Studio A", 0, "Recovery and flexibility"),
    ("Pilates Core", "Dana Nurlanova", 5, 10, 45, 20, "Studio B", 2500, "Core strength and posture"),
    ("Morning Yoga", "Aidos Seitkali", 6, 9, 45, 12, "Studio A", 0, "Gentle morning yoga and stretching"),
]


def class_start(days: int, hour: int) -> datetime:
    """A start time N days from today at a given Almaty hour, stored in UTC like the app does."""
    day = datetime.now(ALMATY).date() + timedelta(days=days)
    return datetime(day.year, day.month, day.day, hour, tzinfo=ALMATY).astimezone(timezone.utc)


def main() -> None:
    if engine.dialect.name != "sqlite":
        sys.exit("Refusing to seed: this script is for the local SQLite database only.")
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        users = {}
        for name, email, role, password in DEMO_USERS:
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(name=name, email=email, role=role, password_hash=hash_password(password))
                db.add(user)
            users[email] = user

        trainers = {}
        for full_name, specialization, experience, description in DEMO_TRAINERS:
            trainer = db.scalar(select(Trainer).where(Trainer.full_name == full_name))
            if trainer is None:
                trainer = Trainer(full_name=full_name, specialization=specialization,
                                  experience=experience, description=description)
                db.add(trainer)
            trainers[full_name] = trainer
        db.flush()

        classes = []
        for title, trainer_name, days, hour, minutes, capacity, studio, price, description in DEMO_CLASSES:
            starts_at = class_start(days, hour)
            gym_class = db.scalar(
                select(GymClass).where(GymClass.title == title, GymClass.starts_at == starts_at)
            )
            if gym_class is None:
                gym_class = GymClass(
                    title=title, description=description, trainer=trainer_name,
                    trainer_id=trainers[trainer_name].id, starts_at=starts_at,
                    duration_minutes=minutes, capacity=capacity, booked_count=0,
                    location=studio, price=Decimal(price),
                )
                db.add(gym_class)
            classes.append(gym_class)
        db.flush()

        # One active booking for the demo member, so "My bookings" and the AI
        # recommendations have something to show from the first login.
        aru, first_class = users["aru@gym.kz"], classes[1]
        exists = db.scalar(
            select(Booking).where(Booking.user_id == aru.id, Booking.gym_class_id == first_class.id)
        )
        if exists is None:
            db.add(Booking(user_id=aru.id, gym_class_id=first_class.id, status="booked"))
            first_class.booked_count += 1

        db.commit()

    print("Demo data is ready:")
    for _name, email, role, password in DEMO_USERS:
        print(f"  {role:<6} {email}  /  {password}")
    print(f"  {len(DEMO_TRAINERS)} trainers, {len(DEMO_CLASSES)} upcoming classes")


if __name__ == "__main__":
    main()
