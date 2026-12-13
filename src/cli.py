"""Interactive command-line interface for the English-to-SQL assistant."""

import sqlite3

from src.db import get_connection
from src.translator import SUPPORTED_EXAMPLES, TranslationResult, translate


def _print_help() -> None:
    """Display available CLI commands and supported question examples."""
    print("\nSupported question examples:")
    for example in SUPPORTED_EXAMPLES:
        print(f"  - {example}")
    print("\nCommands:")
    print("  help  Show this help message")
    print("  exit  Quit the assistant\n")


def _format_value(value: object) -> str:
    """Format a database cell value for terminal display."""
    return "NULL" if value is None else str(value)


def _print_results(columns: list[str], rows: list[sqlite3.Row]) -> None:
    """Print column names and result rows in a simple aligned table."""
    if not columns:
        print("Query returned no columns.")
        return

    formatted_rows = [[_format_value(row[col]) for col in columns] for row in rows]
    widths = [
        max(len(col), *(len(r[i]) for r in formatted_rows)) if formatted_rows else len(col)
        for i, col in enumerate(columns)
    ]

    header = " | ".join(col.ljust(widths[i]) for i, col in enumerate(columns))
    separator = "-+-".join("-" * widths[i] for i in range(len(columns)))
    print(f"\n{header}")
    print(separator)

    if not formatted_rows:
        print("(0 rows)")
    else:
        for row_values in formatted_rows:
            print(" | ".join(row_values[i].ljust(widths[i]) for i in range(len(columns))))
    print()


def _handle_result(conn: sqlite3.Connection, result: TranslationResult) -> None:
    """Execute a supported TranslationResult or display its error message."""
    if not result.is_supported:
        print(f"\nError: {result.error}\n")
        return

    print("\nGenerated SQL:")
    print(result.sql)
    if result.params:
        print(f"Parameters: {result.params}")

    cursor = conn.execute(result.sql, result.params)
    columns = [desc[0] for desc in cursor.description] if cursor.description else []
    rows = cursor.fetchall()
    _print_results(columns, rows)


def run_cli() -> None:
    """Run the interactive English-to-SQL question loop."""
    print("English-to-SQL Assistant (Rule-Based)")
    print("Type 'help' for examples or 'exit' to quit.\n")

    conn = get_connection()
    try:
        while True:
            try:
                question = input("Ask> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nGoodbye!")
                break

            command = question.lower()
            if command in {"exit", "quit"}:
                print("Goodbye!")
                break
            if command == "help":
                _print_help()
                continue

            result = translate(question)
            try:
                _handle_result(conn, result)
            except sqlite3.Error as exc:
                print(f"\nDatabase error: {exc}\n")
    finally:
        conn.close()


if __name__ == "__main__":
    run_cli()
