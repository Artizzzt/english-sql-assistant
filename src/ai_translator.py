"""Optional Gemini-powered structured query-plan translator.

Asks Gemini for a Pydantic QueryPlan (never raw SQL), validates every table,
column, join, operator, and value against the known SQLite schema, and builds
fixed, parameterized SQL in Python.
"""

import os
from pathlib import Path
from typing import Any, Literal
import unicodedata

from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

ALLOWED_SCHEMA: dict[str, dict[str, str]] = {
    "departments": {
        "dept_id": "int",
        "dept_name": "str",
        "building": "str",
    },
    "students": {
        "student_id": "int",
        "name": "str",
        "email": "str",
        "year": "int",
        "gpa": "float",
        "dept_id": "int",
    },
    "courses": {
        "course_id": "int",
        "course_code": "str",
        "title": "str",
        "credits": "int",
        "dept_id": "int",
    },
    "enrollments": {
        "enrollment_id": "int",
        "student_id": "int",
        "course_id": "int",
        "semester": "str",
        "grade": "float",
    },
}

_TABLE_ALIASES: dict[str, str] = {
    "departments": "d",
    "students": "s",
    "courses": "c",
    "enrollments": "e",
}

_JOIN_CLAUSES: dict[tuple[str, str], str] = {
    ("students", "departments"): "departments d ON s.dept_id = d.dept_id",
    ("departments", "students"): "students s ON d.dept_id = s.dept_id",
    ("courses", "departments"): "departments d ON c.dept_id = d.dept_id",
    ("departments", "courses"): "courses c ON d.dept_id = c.dept_id",
    ("enrollments", "students"): "students s ON e.student_id = s.student_id",
    ("students", "enrollments"): "enrollments e ON s.student_id = e.student_id",
    ("enrollments", "courses"): "courses c ON e.course_id = c.course_id",
    ("courses", "enrollments"): "enrollments e ON c.course_id = e.course_id",
}

_NUMERIC_RANGES: dict[tuple[str, str], tuple[float, float | None]] = {
    ("students", "gpa"): (0.0, 4.0),
    ("students", "year"): (1, 4),
    ("courses", "credits"): (1, None),
    ("enrollments", "grade"): (0.0, 100.0),
}

_COMPARISON_SQL_OPS: dict[str, str] = {
    "=": "=",
    "!=": "!=",
    ">": ">",
    ">=": ">=",
    "<": "<",
    "<=": "<=",
}

_SYSTEM_PROMPT = """You are a query-plan generator for a read-only university SQLite database.
Never output SQL. Always return a structured QueryPlan matching the schema below.

Allowed tables and columns:
- departments(dept_id, dept_name, building)
- students(student_id, name, email, year, gpa, dept_id)
- courses(course_id, course_code, title, credits, dept_id)
- enrollments(enrollment_id, student_id, course_id, semester, grade)

Allowed foreign-key joins:
- students.dept_id = departments.dept_id
- courses.dept_id = departments.dept_id
- enrollments.student_id = students.student_id
- enrollments.course_id = courses.course_id

Rules:
1. Only read-only queries are allowed. If the user asks to insert, update, delete, drop, alter, or create anything, set supported=false with a clear reason.
2. If the question is ambiguous, asks for columns/tables outside this schema, or cannot be answered reliably, set supported=false with a helpful reason.
3. Use qualified "table.column" names in select_columns, group_by, agg_column, filters, and order_by.
4. For intent="select", list the columns to return in select_columns.
5. For intent="count" or intent="avg", set agg_column (e.g. "students.student_id" or "students.gpa") and put grouping columns (if any) in group_by. When ordering by an aggregate, use "total_count" (for count) or "avg_value" (for avg).
6. For string equality/contains filters, use exact operator "=" or "contains" (allowed operators: "=", "!=", ">", ">=", "<", "<=", "contains", "is_null", "is_not_null", with no extra spaces). For missing/present grades, use "is_null" or "is_not_null" with value=null.
"""


class FilterCondition(BaseModel):
    """Structured WHERE predicate in a query plan."""

    column: str
    operator: str
    value: str | int | float | None = None


class OrderByClause(BaseModel):
    """Structured ORDER BY item in a query plan."""

    column: str
    direction: Literal["ASC", "DESC"] = "ASC"


class QueryPlan(BaseModel):
    """Structured query plan returned by Gemini (never raw SQL)."""

    supported: bool
    reason: str | None = None
    intent: Literal["select", "count", "avg"] = "select"
    base_table: str | None = None
    join_tables: list[str] = Field(default_factory=list)
    select_columns: list[str] = Field(default_factory=list)
    group_by: list[str] = Field(default_factory=list)
    agg_column: str | None = None
    filters: list[FilterCondition] = Field(default_factory=list)
    order_by: list[OrderByClause] = Field(default_factory=list)


class PlanValidationError(ValueError):
    """Raised when a QueryPlan references disallowed tables, columns, operators, or values."""


def load_local_env(env_path: Path | None = None) -> None:
    """Load key=value pairs from local .env without overriding existing environment variables."""
    target = env_path or (BASE_DIR / ".env")
    if not target.is_file():
        return

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def get_gemini_api_key() -> str:
    """Return GEMINI_API_KEY from environment (loading local .env if present)."""
    load_local_env()
    return os.environ.get("GEMINI_API_KEY", "").strip()


def _resolve_column(raw_col: str, included_tables: set[str]) -> tuple[str, str, str]:
    """Validate a column reference and return (aliased_sql_col, table, column)."""
    cleaned = raw_col.strip()
    if "." in cleaned:
        parts = cleaned.split(".")
        if len(parts) != 2:
            raise PlanValidationError(f"Invalid column reference: '{raw_col}'.")
        table, col = parts[0].strip(), parts[1].strip()
    else:
        matches = [t for t in included_tables if cleaned in ALLOWED_SCHEMA.get(t, {})]
        if len(matches) != 1:
            raise PlanValidationError(f"Ambiguous or unknown column: '{raw_col}'.")
        table, col = matches[0], cleaned

    if table not in ALLOWED_SCHEMA:
        raise PlanValidationError(f"Disallowed table: '{table}'.")
    if table not in included_tables:
        raise PlanValidationError(f"Column '{table}.{col}' requires joining '{table}'.")
    if col not in ALLOWED_SCHEMA[table]:
        raise PlanValidationError(f"Disallowed column: '{table}.{col}'.")

    return f"{_TABLE_ALIASES[table]}.{col}", table, col


def _normalize_operator(operator: str) -> str:
    """Normalize Unicode, remove combining/format marks, lowercase, and trim."""
    if not isinstance(operator, str):
        raise PlanValidationError(f"Disallowed operator: '{operator}'.")
    normalized = unicodedata.normalize("NFKC", operator)
    cleaned = "".join(
        ch
        for ch in normalized
        if not unicodedata.category(ch).startswith("M") and unicodedata.category(ch) != "Cf"
    )
    return cleaned.strip().lower()


def _validate_filter_value(
    table: str, col: str, operator: str, value: str | int | float | None
) -> tuple[str, list[Any]]:
    """Validate filter operator and value, returning (sql_fragment, params)."""
    col_type = ALLOWED_SCHEMA[table][col]
    sql_col = f"{_TABLE_ALIASES[table]}.{col}"
    op = _normalize_operator(operator)

    if op == "is_null":
        if value is not None:
            raise PlanValidationError("is_null filter must not include a value.")
        return f"{sql_col} IS NULL", []

    if op == "is_not_null":
        if value is not None:
            raise PlanValidationError("is_not_null filter must not include a value.")
        return f"{sql_col} IS NOT NULL", []

    if value is None:
        raise PlanValidationError(f"Filter on '{table}.{col}' requires a value.")

    if op == "contains":
        if col_type != "str" or not isinstance(value, str) or not value.strip():
            raise PlanValidationError(f"'contains' requires a non-empty string on '{table}.{col}'.")
        return f"LOWER({sql_col}) LIKE LOWER(?)", [f"%{value.strip()}%"]

    if op not in _COMPARISON_SQL_OPS:
        raise PlanValidationError(f"Disallowed operator: '{operator}'.")

    sql_op = _COMPARISON_SQL_OPS[op]

    if col_type == "str":
        if op not in {"=", "!="} or not isinstance(value, str) or not value.strip():
            raise PlanValidationError(f"Invalid string comparison on '{table}.{col}'.")
        return f"LOWER({sql_col}) {sql_op} LOWER(?)", [value.strip()]

    if isinstance(value, bool):
        raise PlanValidationError(f"Invalid numeric value for '{table}.{col}'.")

    try:
        numeric_val: int | float = int(value) if col_type == "int" and float(value).is_integer() else float(value)
        if col_type == "int" and not isinstance(numeric_val, int):
            raise ValueError("Expected integer")
    except (TypeError, ValueError) as exc:
        raise PlanValidationError(f"Invalid numeric value for '{table}.{col}'.") from exc

    bounds = _NUMERIC_RANGES.get((table, col))
    if bounds is not None:
        min_val, max_val = bounds
        if numeric_val < min_val or (max_val is not None and numeric_val > max_val):
            bound_desc = f">= {min_val}" if max_val is None else f"between {min_val} and {max_val}"
            raise PlanValidationError(f"Value for '{table}.{col}' must be {bound_desc}.")

    return f"{sql_col} {sql_op} ?", [numeric_val]


def build_sql_from_plan(plan: QueryPlan) -> tuple[str, tuple[Any, ...]]:
    """Validate a QueryPlan against the schema and compile parameterized SQL."""
    if not plan.supported:
        raise PlanValidationError(plan.reason or "Unsupported or ambiguous question.")

    base_table = (plan.base_table or "").strip()
    if not base_table or base_table not in ALLOWED_SCHEMA:
        raise PlanValidationError(f"Disallowed base table: '{plan.base_table}'.")

    included_order: list[str] = [base_table]
    included_set: set[str] = {base_table}
    join_keyword = "LEFT JOIN" if plan.intent in {"count", "avg"} else "JOIN"
    join_lines: list[str] = []

    for raw_join in plan.join_tables:
        join_table = raw_join.strip()
        if join_table not in ALLOWED_SCHEMA:
            raise PlanValidationError(f"Disallowed join table: '{raw_join}'.")
        if join_table in included_set:
            continue

        edge_clause = None
        for existing in included_order:
            edge_clause = _JOIN_CLAUSES.get((existing, join_table))
            if edge_clause:
                break

        if not edge_clause:
            raise PlanValidationError(
                f"Cannot join '{join_table}' without a valid foreign-key path."
            )

        join_lines.append(f"{join_keyword} {edge_clause}")
        included_order.append(join_table)
        included_set.add(join_table)

    # SELECT and GROUP BY clauses
    group_by_cols: list[str] = []
    agg_alias: str | None = None

    if plan.intent == "select":
        if not plan.select_columns:
            raise PlanValidationError("Select query must specify at least one allowed column.")
        if plan.group_by:
            raise PlanValidationError("GROUP BY is only allowed for count or avg queries.")
        select_exprs = [_resolve_column(col, included_set)[0] for col in plan.select_columns]
    else:
        if not plan.agg_column:
            raise PlanValidationError(f"'{plan.intent}' query must specify agg_column.")
        agg_sql_col, agg_table, agg_col_name = _resolve_column(plan.agg_column, included_set)
        if plan.intent == "avg" and ALLOWED_SCHEMA[agg_table][agg_col_name] not in {"int", "float"}:
            raise PlanValidationError(f"Cannot compute average on non-numeric column '{agg_table}.{agg_col_name}'.")

        group_by_cols = [_resolve_column(col, included_set)[0] for col in plan.group_by]
        if plan.intent == "count":
            agg_alias = "total_count"
            agg_expr = f"COUNT({agg_sql_col}) AS {agg_alias}"
        else:
            agg_alias = "avg_value"
            agg_expr = f"ROUND(AVG({agg_sql_col}), 2) AS {agg_alias}"

        select_exprs = [*group_by_cols, agg_expr]

    # WHERE clause
    where_clauses: list[str] = []
    params: list[Any] = []
    for cond in plan.filters:
        sql_col, table, col = _resolve_column(cond.column, included_set)
        _ = sql_col  # validated by _resolve_column
        fragment, cond_params = _validate_filter_value(table, col, cond.operator, cond.value)
        where_clauses.append(fragment)
        params.extend(cond_params)

    # ORDER BY clause
    order_exprs: list[str] = []
    for item in plan.order_by:
        direction = item.direction.upper()
        if direction not in {"ASC", "DESC"}:
            raise PlanValidationError(f"Invalid sort direction: '{item.direction}'.")
        if agg_alias and item.column.strip() == agg_alias:
            order_exprs.append(f"{agg_alias} {direction}")
        else:
            sql_col, _, _ = _resolve_column(item.column, included_set)
            order_exprs.append(f"{sql_col} {direction}")

    base_alias = _TABLE_ALIASES[base_table]
    sql_parts = [
        f"SELECT {', '.join(select_exprs)}",
        f"FROM {base_table} {base_alias}",
        *join_lines,
    ]
    if where_clauses:
        sql_parts.append(f"WHERE {' AND '.join(where_clauses)}")
    if group_by_cols:
        sql_parts.append(f"GROUP BY {', '.join(group_by_cols)}")
    if order_exprs:
        sql_parts.append(f"ORDER BY {', '.join(order_exprs)}")

    return "\n".join(sql_parts) + ";", tuple(params)


def request_query_plan(question: str, api_key: str) -> QueryPlan:
    """Call Google Gemini via google-genai SDK to produce a Pydantic QueryPlan."""
    from google import genai
    from google.genai import types

    model_name = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_PROMPT,
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=QueryPlan,
        ),
    )

    if isinstance(getattr(response, "parsed", None), QueryPlan):
        return response.parsed

    raw_text = getattr(response, "text", None)
    if not raw_text:
        raise ValueError("Gemini returned an empty response.")
    return QueryPlan.model_validate_json(raw_text)
