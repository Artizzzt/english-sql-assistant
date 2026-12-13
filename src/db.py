"""Database setup and connection helpers for the English-to-SQL project."""

from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "university.db"
SCHEMA_PATH = BASE_DIR / "sql" / "schema.sql"
SEED_PATH = BASE_DIR / "sql" / "seed.sql"

TABLES = ("departments", "students", "courses", "enrollments")


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with foreign key enforcement enabled."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path = DB_PATH) -> Path:
    """Create tables from schema.sql and insert sample rows from seed.sql.

    Safe to call multiple times: schema.sql uses CREATE TABLE IF NOT EXISTS,
    and seed.sql uses INSERT OR IGNORE with explicit primary keys.
    """
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    seed_sql = SEED_PATH.read_text(encoding="utf-8")

    conn = get_connection(db_path)
    try:
        conn.executescript(schema_sql)
        conn.executescript(seed_sql)
    finally:
        conn.close()

    return db_path


def get_table_counts(db_path: Path = DB_PATH) -> dict[str, int]:
    """Return the current row count for each core table."""
    conn = get_connection(db_path)
    try:
        counts: dict[str, int] = {}
        for table in TABLES:
            row = conn.execute(f"SELECT COUNT(*) AS count FROM {table};").fetchone()
            counts[table] = int(row["count"])
        return counts
    finally:
        conn.close()
