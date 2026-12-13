"""English-to-SQL translator with optional Gemini AI and rule-based fallback."""

from dataclasses import dataclass
import re
from typing import Any

from src.ai_translator import (
    PlanValidationError,
    build_sql_from_plan,
    get_gemini_api_key,
    request_query_plan,
)

SUPPORTED_EXAMPLES = (
    "show all students",
    "show students with GPA above 3.5",
    "show students with GPA below 3.0",
    "show students in Information Technology",
    "show courses in Computer Science",
    "how many students per department",
    "show average GPA per department",
)

_WRITE_KEYWORDS_RE = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate)\b",
    re.IGNORECASE,
)

_ALL_STUDENTS_RE = re.compile(
    r"^(?:show|list|get)\s+all\s+students$",
    re.IGNORECASE,
)

_STUDENTS_GPA_RE = re.compile(
    r"^(?:show|list|get)?\s*students\s+with\s+gpa\s+"
    r"(above|greater\s+than|over|>|below|less\s+than|under|<)\s+"
    r"(-?\d+(?:\.\d+)?)$",
    re.IGNORECASE,
)

_STUDENTS_IN_DEPT_RE = re.compile(
    r"^(?:show|list|get)?\s*students\s+in\s+(.+)$",
    re.IGNORECASE,
)

_COURSES_IN_DEPT_RE = re.compile(
    r"^(?:show|list|get)?\s*courses\s+in\s+(.+)$",
    re.IGNORECASE,
)

_STUDENTS_PER_DEPT_RE = re.compile(
    r"^(?:how\s+many|count|number\s+of)\s+students\s+(?:per|in\s+each)\s+department$",
    re.IGNORECASE,
)

_AVG_GPA_PER_DEPT_RE = re.compile(
    r"^(?:show|list|get)?\s*(?:average|avg)\s+gpa\s+(?:per|in\s+each)\s+department$",
    re.IGNORECASE,
)

_GPA_SQL_TEMPLATES = {
    ">": (
        "SELECT s.student_id, s.name, s.email, s.year, s.gpa, d.dept_name\n"
        "FROM students s\n"
        "JOIN departments d ON s.dept_id = d.dept_id\n"
        "WHERE s.gpa > ?\n"
        "ORDER BY s.gpa DESC, s.student_id;"
    ),
    "<": (
        "SELECT s.student_id, s.name, s.email, s.year, s.gpa, d.dept_name\n"
        "FROM students s\n"
        "JOIN departments d ON s.dept_id = d.dept_id\n"
        "WHERE s.gpa < ?\n"
        "ORDER BY s.gpa ASC, s.student_id;"
    ),
}


@dataclass(frozen=True)
class TranslationResult:
    """Result of translating an English question into a parameterized SQL query."""

    sql: str | None = None
    params: tuple[Any, ...] = ()
    error: str | None = None

    @property
    def is_supported(self) -> bool:
        """Return True when translation produced a SQL query without errors."""
        return self.sql is not None and self.error is None


def _normalize(question: str) -> str:
    """Trim whitespace, collapse internal spaces, and strip trailing punctuation."""
    cleaned = re.sub(r"\s+", " ", question.strip())
    return cleaned.rstrip("?.! ")


def _unsupported_message(reason: str) -> str:
    examples = "; ".join(f'"{ex}"' for ex in SUPPORTED_EXAMPLES)
    return f"{reason} Supported question types: {examples}."


def _validate_department(raw_dept: str) -> tuple[str | None, str | None]:
    """Validate a single department filter and return (dept_name, error_message)."""
    dept_name = raw_dept.strip()
    if not dept_name or re.search(r"\b(?:and|or)\b", dept_name, re.IGNORECASE):
        return None, _unsupported_message(
            "Ambiguous department filter. Please ask about one department at a time."
        )
    return dept_name, None


def translate_rule_based(question: str) -> TranslationResult:
    """Translate using deterministic rule-based patterns (read-only SELECT only)."""
    if not isinstance(question, str) or not question.strip():
        return TranslationResult(error=_unsupported_message("Please enter a question."))

    normalized = _normalize(question)

    if _WRITE_KEYWORDS_RE.search(normalized):
        return TranslationResult(
            error="Write or schema-modifying operations are not supported; only read-only questions are allowed."
        )

    # 1. "show all students"
    if _ALL_STUDENTS_RE.match(normalized):
        sql = (
            "SELECT s.student_id, s.name, s.email, s.year, s.gpa, d.dept_name\n"
            "FROM students s\n"
            "JOIN departments d ON s.dept_id = d.dept_id\n"
            "ORDER BY s.student_id;"
        )
        return TranslationResult(sql=sql, params=())

    # 2. "show students with GPA above/below <number>"
    gpa_match = _STUDENTS_GPA_RE.match(normalized)
    if gpa_match:
        op_text = gpa_match.group(1).lower()
        threshold = float(gpa_match.group(2))
        if not 0.0 <= threshold <= 4.0:
            return TranslationResult(
                error="Invalid GPA threshold: GPA must be between 0.0 and 4.0."
            )
        op_symbol = ">" if op_text in {"above", "greater than", "over", ">"} else "<"
        return TranslationResult(sql=_GPA_SQL_TEMPLATES[op_symbol], params=(threshold,))

    # 3. "show students in <department>"
    students_dept_match = _STUDENTS_IN_DEPT_RE.match(normalized)
    if students_dept_match:
        dept_name, error = _validate_department(students_dept_match.group(1))
        if error:
            return TranslationResult(error=error)
        sql = (
            "SELECT s.student_id, s.name, s.email, s.year, s.gpa, d.dept_name\n"
            "FROM students s\n"
            "JOIN departments d ON s.dept_id = d.dept_id\n"
            "WHERE LOWER(d.dept_name) = LOWER(?)\n"
            "ORDER BY s.student_id;"
        )
        return TranslationResult(sql=sql, params=(dept_name,))

    # 4. "show courses in <department>"
    courses_match = _COURSES_IN_DEPT_RE.match(normalized)
    if courses_match:
        dept_name, error = _validate_department(courses_match.group(1))
        if error:
            return TranslationResult(error=error)
        sql = (
            "SELECT c.course_id, c.course_code, c.title, c.credits, d.dept_name\n"
            "FROM courses c\n"
            "JOIN departments d ON c.dept_id = d.dept_id\n"
            "WHERE LOWER(d.dept_name) = LOWER(?)\n"
            "ORDER BY c.course_code;"
        )
        return TranslationResult(sql=sql, params=(dept_name,))

    # 5. "how many students per department"
    if _STUDENTS_PER_DEPT_RE.match(normalized):
        sql = (
            "SELECT d.dept_name, COUNT(s.student_id) AS student_count\n"
            "FROM departments d\n"
            "LEFT JOIN students s ON d.dept_id = s.dept_id\n"
            "GROUP BY d.dept_id, d.dept_name\n"
            "ORDER BY student_count DESC, d.dept_name;"
        )
        return TranslationResult(sql=sql, params=())

    # 6. "show average GPA per department"
    if _AVG_GPA_PER_DEPT_RE.match(normalized):
        sql = (
            "SELECT d.dept_name, ROUND(AVG(s.gpa), 2) AS avg_gpa\n"
            "FROM departments d\n"
            "LEFT JOIN students s ON d.dept_id = s.dept_id\n"
            "GROUP BY d.dept_id, d.dept_name\n"
            "ORDER BY avg_gpa DESC, d.dept_name;"
        )
        return TranslationResult(sql=sql, params=())

    return TranslationResult(
        error=_unsupported_message("Unsupported or ambiguous question.")
    )


def translate(question: str) -> TranslationResult:
    """Translate an English question into parameterized SQL.

    Uses Gemini structured query plans when GEMINI_API_KEY is configured,
    falling back to the rule-based translator when the key is missing or the
    AI call fails.
    """
    if not isinstance(question, str) or not question.strip():
        return TranslationResult(error=_unsupported_message("Please enter a question."))

    normalized = _normalize(question)
    if _WRITE_KEYWORDS_RE.search(normalized):
        return TranslationResult(
            error="Write or schema-modifying operations are not supported; only read-only questions are allowed."
        )

    api_key = get_gemini_api_key()
    if not api_key:
        return translate_rule_based(question)

    try:
        plan = request_query_plan(normalized, api_key)
    except Exception:
        return translate_rule_based(question)

    if not plan.supported:
        return TranslationResult(
            error=plan.reason or _unsupported_message("Unsupported or ambiguous question.")
        )

    try:
        sql, params = build_sql_from_plan(plan)
    except PlanValidationError as exc:
        return TranslationResult(error=str(exc))

    return TranslationResult(sql=sql, params=params)
