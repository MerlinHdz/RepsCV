"""Create missing RepsCV SQLite tables without dropping or rewriting data."""

from backend.database import initialize_schema, database_url, make_database
from backend.departments import normalize_existing_departments


def main():
    engine, session_factory = make_database()
    initialize_schema(engine)
    normalize_existing_departments(session_factory)
    engine.dispose()
    print(f"RepsCV schema ready: {database_url()}")


if __name__ == "__main__":
    main()
