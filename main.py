"""Entry point to initialize the university SQLite database."""

from src.db import get_table_counts, init_db


def main() -> None:
    db_path = init_db()
    counts = get_table_counts(db_path)

    print(f"Database initialized successfully at: {db_path}")
    for table, count in counts.items():
        print(f"  - {table}: {count} rows")


if __name__ == "__main__":
    main()
