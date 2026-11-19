"""Add JWT revocation storage to the isolated PostgreSQL test database only.

The migration is deliberately separate from application startup. It reads
``.env.staging`` explicitly and refuses every database except
``gym_booking_app_test``. It never reads the active ``.env`` file.

Run from ``backend/`` with ``python -m migrations.add_revoked_tokens --apply``.
Without ``--apply`` it only reports whether the table is already present.
"""

import argparse
from ipaddress import ip_address
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import Engine, create_engine, inspect
from sqlalchemy.engine import make_url

from app.postgres_models import PgRevokedToken

TEST_DATABASE = "gym_booking_app_test"


class MigrationError(RuntimeError):
    """Raised when the target is not the isolated test database or is incompatible."""


def validate_test_url(url) -> None:
    """Reject every target except the local isolated PostgreSQL test database."""
    if url.drivername != "postgresql+psycopg" or url.database != TEST_DATABASE:
        raise MigrationError("Refusing any target except gym_booking_app_test using psycopg.")
    host = url.host
    if host is None:
        raise MigrationError("An explicit local PostgreSQL host is required.")
    if host.casefold() == "localhost":
        return
    try:
        if ip_address(host).is_loopback:
            return
    except ValueError:
        pass
    raise MigrationError("Refusing migration to a non-local PostgreSQL host.")


def upgrade(target_engine: Engine) -> bool:
    """Create only ``revoked_tokens`` if absent; return whether it was created."""
    validate_test_url(target_engine.url)

    with target_engine.begin() as connection:
        inspector = inspect(connection)
        if inspector.has_table("revoked_tokens"):
            columns = {column["name"] for column in inspector.get_columns("revoked_tokens")}
            primary_key = inspector.get_pk_constraint("revoked_tokens").get("constrained_columns")
            if not {"jti", "expires_at"}.issubset(columns) or primary_key != ["jti"]:
                raise MigrationError("Existing revoked_tokens table has an incompatible shape.")
            return False

        PgRevokedToken.__table__.create(bind=connection, checkfirst=False)
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="apply the additive test migration")
    args = parser.parse_args()

    env_path = Path(__file__).resolve().parents[1] / ".env.staging"
    raw_url = dotenv_values(env_path).get("DATABASE_URL")
    if not raw_url:
        raise SystemExit("Staging DATABASE_URL is missing; no connection made.")

    url = make_url(raw_url)
    try:
        validate_test_url(url)
    except MigrationError as exc:
        raise SystemExit(f"{exc} No connection made.") from None

    target_engine = create_engine(url, pool_pre_ping=True)
    try:
        if not args.apply:
            inspector = inspect(target_engine)
            exists = inspector.has_table("revoked_tokens")
            print("revoked_tokens exists:", exists)
            print("No migration applied. Use --apply only for the isolated test database.")
            return
        created = upgrade(target_engine)
        print("revoked_tokens migration:", "created" if created else "already present; no change")
    except MigrationError as exc:
        raise SystemExit(str(exc)) from None
    finally:
        target_engine.dispose()


if __name__ == "__main__":
    main()
