import re
import sys
from getpass import getpass

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models import User
from app.security import hash_password


def main() -> None:
    email = input("Admin email: ").strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        sys.exit("Enter a valid email address.")
    password = getpass("Create admin password (input is hidden): ")
    if len(password) < 10 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        sys.exit("Use at least 10 characters, including a letter and a number.")
    if password != getpass("Enter that password again: "):
        sys.exit("The passwords did not match. No account was created.")

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email)):
            sys.exit("That email is already registered. No account was changed.")
        db.add(
            User(
                name="Gym Administrator",
                email=email,
                password_hash=hash_password(password),
                role="admin",
            )
        )
        db.commit()
    print("Admin account created. The password was not displayed.")


if __name__ == "__main__":
    main()
