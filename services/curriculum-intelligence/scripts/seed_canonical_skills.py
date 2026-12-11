"""Initialize the controlled canonical skill catalog."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.canonical_skills import build_skill_definitions
from app.core.config import DatabaseSettings
from app.database.connection import (
    create_database_engine,
    create_session_factory,
)
from app.models.canonical_skill import CanonicalSkill


def seed_canonical_skills(session: Session) -> tuple[int, int]:
    """Insert missing skills and reject conflicting definitions."""
    inserted = 0
    unchanged = 0

    for definition in build_skill_definitions():
        existing = session.scalar(
            select(CanonicalSkill).where(CanonicalSkill.skill_code == definition["skill_code"])
        )

        if existing is None:
            session.add(CanonicalSkill(**definition))
            inserted += 1
            continue

        differences = [
            attribute
            for attribute, value in definition.items()
            if getattr(existing, attribute) != value
        ]

        if differences:
            raise ValueError(
                f"Conflicting definition for {existing.skill_code}: {', '.join(differences)}"
            )

        unchanged += 1

    session.flush()

    return inserted, unchanged


def main() -> None:
    """Seed the catalog within an atomic database transaction."""
    engine = create_database_engine(DatabaseSettings())
    session_factory = create_session_factory(engine)

    try:
        with session_factory.begin() as session:
            inserted, unchanged = seed_canonical_skills(session)

        print(f"Skills inserted: {inserted}")
        print(f"Skills unchanged: {unchanged}")
        print("Canonical skill catalog initialized successfully")

    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
