"""Add the trainer registry and nullable class-to-trainer relationship.

Run from ``backend/`` with ``python -m migrations.add_trainers --apply``.
The default invocation is read-only and does not make schema changes.
"""

import argparse

from sqlalchemy import Index, Engine, inspect

from app.database import engine
from app.models import GymClass, Trainer


class MigrationError(RuntimeError):
    """Raised when the existing schema needs manual review before upgrade."""


def _validate_trainer_table(connection) -> None:
    inspector = inspect(connection)
    columns = {column["name"]: column for column in inspector.get_columns("trainers")}
    expected = {"id", "full_name", "specialization", "experience", "description"}
    missing = expected - columns.keys()
    if missing:
        raise MigrationError(
            "Existing trainers table is incompatible; missing columns: "
            + ", ".join(sorted(missing))
        )
    if inspector.get_pk_constraint("trainers").get("constrained_columns") != ["id"]:
        raise MigrationError("Existing trainers table must use id as its primary key.")
    if not any(
        unique.get("column_names") == ["full_name"]
        for unique in inspector.get_unique_constraints("trainers")
    ):
        raise MigrationError("Existing trainers table must have a unique full_name constraint.")
    checks = inspector.get_check_constraints("trainers")
    if not any(
        "experience" in (check.get("sqltext") or "").lower()
        and "50" in (check.get("sqltext") or "")
        for check in checks
    ):
        raise MigrationError("Existing trainers table must constrain experience to 0–50.")


def upgrade(target_engine: Engine) -> None:
    """Apply the additive migration atomically and idempotently.

    Existing trainer-name text is not read or changed. Every old class keeps
    trainer_id=NULL until an administrator explicitly links a trainer.
    """
    if target_engine.dialect.name not in {"sqlite", "postgresql"}:
        raise MigrationError("This migration supports SQLite and PostgreSQL only.")

    with target_engine.begin() as connection:
        inspector = inspect(connection)
        if not inspector.has_table("gym_classes"):
            raise MigrationError("Expected gym_classes table was not found; no changes made.")

        if not inspector.has_table("trainers"):
            Trainer.__table__.create(bind=connection, checkfirst=True)
        _validate_trainer_table(connection)

        class_columns = {
            column["name"] for column in inspect(connection).get_columns("gym_classes")
        }
        if "trainer_id" not in class_columns:
            connection.exec_driver_sql(
                "ALTER TABLE gym_classes "
                "ADD COLUMN trainer_id INTEGER "
                "REFERENCES trainers(id) ON DELETE RESTRICT"
            )

        trainer_fk_exists = any(
            foreign_key.get("constrained_columns") == ["trainer_id"]
            and foreign_key.get("referred_table") == "trainers"
            and foreign_key.get("referred_columns") == ["id"]
            for foreign_key in inspect(connection).get_foreign_keys("gym_classes")
        )
        if not trainer_fk_exists:
            raise MigrationError(
                "gym_classes.trainer_id exists without the expected foreign key; "
                "manual review is required."
            )

        trainer_index = next(
            index
            for index in GymClass.__table__.indexes
            if index.name == "ix_gym_classes_trainer_id"
        )
        trainer_index.create(bind=connection, checkfirst=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="apply the additive migration; without this flag nothing is changed",
    )
    args = parser.parse_args()
    if not args.apply:
        print("Read-only mode: no migration applied. Re-run with --apply to add trainers.")
        return
    upgrade(engine)
    print("Trainer migration applied successfully.")


if __name__ == "__main__":
    main()
