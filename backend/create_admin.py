"""Create an Admin login in the existing PostgreSQL users table.

This script deliberately does not create or migrate tables. Run it from the
backend directory so app.config loads backend/.env.
"""

import re
import sys
from getpass import getpass

from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.database import SessionLocal, engine
from app.postgres_models import PgMember, PgUser
from app.security import hash_password


DATABASE_NAME = "gym_booking"
EMAIL_PATTERN = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
USERNAME_PATTERN = re.compile(r"[a-z0-9._-]{3,50}")


class ScriptError(Exception):
    """A safe, user-facing setup or validation error."""


class DuplicateIdentifier(ScriptError):
    """The requested login identifier is already in use."""


def verify_postgres_schema() -> None:
    """Refuse to run unless the existing PostgreSQL users schema is present."""
    if engine.dialect.name != "postgresql":
        raise ScriptError("Refusing to run: DATABASE_URL must use PostgreSQL.")

    try:
        with engine.connect() as connection:
            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()
    except SQLAlchemyError as exc:
        raise ScriptError(
            "Could not connect to the configured PostgreSQL database. Check backend/.env."
        ) from exc

    if database_name != DATABASE_NAME:
        raise ScriptError(
            f"Refusing to run: connected database is not {DATABASE_NAME}."
        )

    inspector = inspect(engine)
    if not inspector.has_table("users", schema="public"):
        raise ScriptError("Refusing to run: public.users does not exist.")

    columns = {
        column["name"]
        for column in inspector.get_columns("users", schema="public")
    }
    required_columns = {"user_id", "username", "password_hash", "role"}
    missing_columns = required_columns - columns
    if missing_columns:
        raise ScriptError(
            "Refusing to run: public.users is missing required columns."
        )

    primary_key = inspector.get_pk_constraint("users", schema="public")
    if primary_key.get("constrained_columns") != ["user_id"]:
        raise ScriptError("Refusing to run: public.users must use user_id as its primary key.")

    unique_username = any(
        constraint.get("column_names") == ["username"]
        for constraint in inspector.get_unique_constraints("users", schema="public")
    )
    if not unique_username:
        raise ScriptError(
            "Refusing to run: public.users has no unique constraint on username."
        )


def normalize_identifier(raw_identifier: str) -> str:
    identifier = raw_identifier.strip().lower()
    if not identifier:
        raise ScriptError("Enter an Admin username or email-style login.")
    if len(identifier) > 50:
        raise ScriptError("The login identifier must be no more than 50 characters.")

    if "@" in identifier:
        if not EMAIL_PATTERN.fullmatch(identifier):
            raise ScriptError("Enter a valid email-style login identifier.")
    elif not USERNAME_PATTERN.fullmatch(identifier):
        raise ScriptError(
            "Use 3–50 characters: lowercase letters, numbers, dots, underscores, or hyphens."
        )
    return identifier


def validate_password(password: str) -> None:
    if (
        len(password) < 10
        or len(password) > 128
        or not re.search(r"[A-Za-z]", password)
        or not re.search(r"\d", password)
    ):
        raise ScriptError(
            "Use 10–128 characters, including at least one letter and one number."
        )


def create_admin(identifier: str, password: str) -> None:
    """Insert one Admin in a single transaction; never write profile/table DDL."""
    encoded_password = hash_password(password)

    try:
        with SessionLocal.begin() as db:
            username_exists = db.scalar(
                select(PgUser.id)
                .where(func.lower(PgUser.username) == identifier)
                .limit(1)
            )
            if username_exists is not None:
                raise DuplicateIdentifier(
                    "That username is already registered. No account was changed."
                )

            # The PostgreSQL users table has no email column. When an email is
            # used as the Admin username, reject an existing Member email too:
            # login checks members.email before users.username.
            if "@" in identifier:
                email_exists = db.scalar(
                    select(PgMember.id)
                    .where(func.lower(PgMember.email) == identifier)
                    .limit(1)
                )
                if email_exists is not None:
                    raise DuplicateIdentifier(
                        "That email is already used by a Member account. No account was changed."
                    )

            db.add(
                PgUser(
                    username=identifier,
                    password_hash=encoded_password,
                    role="admin",
                )
            )
    except DuplicateIdentifier:
        raise
    except IntegrityError as exc:
        constraint_name = getattr(
            getattr(getattr(exc, "orig", None), "diag", None),
            "constraint_name",
            None,
        )
        if constraint_name == "users_username_key":
            raise DuplicateIdentifier(
                "That username is already registered. No account was changed."
            ) from exc
        raise ScriptError(
            "The database rejected the account. The transaction was rolled back."
        ) from exc
    except SQLAlchemyError as exc:
        raise ScriptError(
            "The Admin account could not be saved. The transaction was rolled back."
        ) from exc


def main() -> None:
    try:
        verify_postgres_schema()
        identifier = normalize_identifier(
            input("Admin username (or email-style login): ")
        )
        password = getpass("Create Admin password (input is hidden): ")
        validate_password(password)
        if password != getpass("Enter that password again: "):
            raise ScriptError("The passwords did not match. No account was created.")

        create_admin(identifier, password)
    except ScriptError as exc:
        sys.exit(str(exc))

    print("Admin account created. The password was not displayed.")


if __name__ == "__main__":
    main()
