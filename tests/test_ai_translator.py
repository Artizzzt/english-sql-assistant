"""Mocked unit tests for the optional Gemini structured query-plan translator."""

import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

import src.api as api
from src.ai_translator import (
    FilterCondition,
    OrderByClause,
    PlanValidationError,
    QueryPlan,
    build_sql_from_plan,
    get_gemini_api_key,
    request_query_plan,
)
from src.db import SCHEMA_PATH, SEED_PATH, get_connection, init_db
from src.translator import translate


class TestGeminiTranslatorWithMocks(unittest.TestCase):
    """Tests for Gemini structured query plans using mocked SDK responses."""

    def test_request_query_plan_uses_structured_schema_and_parsed_response(self) -> None:
        expected_plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="students",
            join_tables=["departments"],
            select_columns=["students.name", "departments.dept_name", "students.gpa"],
            filters=[FilterCondition(column="students.gpa", operator=">=", value=3.7)],
            order_by=[OrderByClause(column="students.gpa", direction="DESC")],
        )
        fake_response = SimpleNamespace(parsed=expected_plan, text=None)
        fake_client = MagicMock()
        fake_client.models.generate_content.return_value = fake_response

        with patch("google.genai.Client", return_value=fake_client) as mock_client_cls:
            plan = request_query_plan("top students", api_key="fake-test-key")

        self.assertEqual(plan, expected_plan)
        mock_client_cls.assert_called_once_with(api_key="fake-test-key")
        call_kwargs = fake_client.models.generate_content.call_args.kwargs
        self.assertEqual(call_kwargs["config"].response_mime_type, "application/json")
        self.assertIs(call_kwargs["config"].response_schema, QueryPlan)

    def test_translate_uses_gemini_plan_and_executes_parameterized_sql(self) -> None:
        plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="enrollments",
            join_tables=["students", "courses"],
            select_columns=[
                "students.name",
                "courses.course_code",
                "enrollments.semester",
                "enrollments.grade",
            ],
            filters=[FilterCondition(column="courses.course_code", operator="=", value="CS204")],
            order_by=[OrderByClause(column="students.name", direction="ASC")],
        )

        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-test-key"}):
            with patch("src.translator.request_query_plan", return_value=plan):
                result = translate("who took CS204?")

        self.assertTrue(result.is_supported)
        self.assertEqual(result.params, ("CS204",))
        self.assertNotIn("CS204", result.sql)
        self.assertNotIn("fake-test-key", result.sql)

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        try:
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            conn.executescript(SEED_PATH.read_text(encoding="utf-8"))
            rows = conn.execute(result.sql, result.params).fetchall()
            names = [row["name"] for row in rows]
            self.assertEqual(names, ["Aarav Patel", "Priya Nair", "Sofia Martinez"])
        finally:
            conn.close()

    def test_translate_aggregation_and_is_null_filters(self) -> None:
        avg_plan = QueryPlan(
            supported=True,
            intent="avg",
            base_table="courses",
            join_tables=["enrollments"],
            group_by=["courses.course_code"],
            agg_column="enrollments.grade",
            filters=[FilterCondition(column="enrollments.grade", operator="is_not_null")],
            order_by=[OrderByClause(column="avg_value", direction="DESC")],
        )

        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-test-key"}):
            with patch("src.translator.request_query_plan", return_value=avg_plan):
                result = translate("average grade per course")

        self.assertTrue(result.is_supported)
        self.assertEqual(result.params, ())
        self.assertIn("ROUND(AVG(e.grade), 2) AS avg_value", result.sql)
        self.assertIn("WHERE e.grade IS NOT NULL", result.sql)
        self.assertIn("GROUP BY c.course_code", result.sql)

    def test_missing_api_key_falls_back_to_rule_based_without_calling_gemini(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            with patch("src.translator.request_query_plan") as mock_gemini:
                supported = translate("show all students")
                unsupported = translate("show enrollments")

        mock_gemini.assert_not_called()
        self.assertTrue(supported.is_supported)
        self.assertFalse(unsupported.is_supported)
        self.assertIn("Unsupported or ambiguous question", unsupported.error)

    def test_ai_failure_falls_back_to_rule_based(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-test-key"}):
            with patch(
                "src.translator.request_query_plan",
                side_effect=RuntimeError("API unreachable"),
            ):
                supported = translate("show students with GPA above 3.5")
                unsupported = translate("show enrollments")

        self.assertTrue(supported.is_supported)
        self.assertEqual(supported.params, (3.5,))
        self.assertFalse(unsupported.is_supported)
        self.assertIn("Unsupported or ambiguous question", unsupported.error)

    def test_ai_unsupported_plan_rejects_without_fallback(self) -> None:
        rejected_plan = QueryPlan(
            supported=False,
            reason="Salary data is not in the university database schema.",
        )

        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-test-key"}):
            with patch("src.translator.request_query_plan", return_value=rejected_plan):
                result = translate("show professor salaries")

        self.assertFalse(result.is_supported)
        self.assertIsNone(result.sql)
        self.assertEqual(result.error, "Salary data is not in the university database schema.")

    def test_write_requests_rejected_before_calling_gemini(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-test-key"}):
            with patch("src.translator.request_query_plan") as mock_gemini:
                result = translate("DROP TABLE students")

        mock_gemini.assert_not_called()
        self.assertFalse(result.is_supported)
        self.assertIn("read-only", result.error)


class TestQueryPlanValidation(unittest.TestCase):
    """Tests that Python rejects disallowed tables, columns, operators, and values."""

    def test_rejects_disallowed_table(self) -> None:
        bad_plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="professors",
            select_columns=["professors.name"],
        )
        with self.assertRaises(PlanValidationError):
            build_sql_from_plan(bad_plan)

    def test_rejects_disallowed_column(self) -> None:
        bad_plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="students",
            select_columns=["students.ssn"],
        )
        with self.assertRaises(PlanValidationError):
            build_sql_from_plan(bad_plan)

    def test_rejects_disallowed_operator(self) -> None:
        bad_plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="students",
            select_columns=["students.name"],
            filters=[FilterCondition(column="students.name", operator="REGEXP", value=".*")],
        )
        with self.assertRaises(PlanValidationError):
            build_sql_from_plan(bad_plan)

    def test_normalizes_whitespace_and_case_in_operator(self) -> None:
        plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="courses",
            select_columns=["courses.course_code", "courses.title"],
            filters=[
                FilterCondition(column="courses.course_code", operator=" = ", value="CS204"),
                FilterCondition(column="courses.title", operator=" CONTAINS ", value="Database"),
            ],
        )
        sql, params = build_sql_from_plan(plan)
        self.assertIn("LOWER(c.course_code) = LOWER(?)", sql)
        self.assertIn("LOWER(c.title) LIKE LOWER(?)", sql)
        self.assertEqual(params, ("CS204", "%Database%"))

    def test_normalizes_unicode_combining_and_format_marks_in_operator(self) -> None:
        plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="courses",
            select_columns=["courses.course_code"],
            filters=[
                FilterCondition(column="courses.course_code", operator=" \u0301= ", value="CS204"),
                FilterCondition(column="courses.title", operator="\u200bCONTAINS\ufeff", value="Database"),
            ],
        )
        sql, params = build_sql_from_plan(plan)
        self.assertIn("LOWER(c.course_code) = LOWER(?)", sql)
        self.assertIn("LOWER(c.title) LIKE LOWER(?)", sql)
        self.assertEqual(params, ("CS204", "%Database%"))

        for bad_op in ("\u0301REGEXP\u200b", "=="):
            with self.subTest(bad_op=repr(bad_op)):
                bad_plan = QueryPlan(
                    supported=True,
                    intent="select",
                    base_table="courses",
                    select_columns=["courses.course_code"],
                    filters=[FilterCondition(column="courses.course_code", operator=bad_op, value="CS204")],
                )
                with self.assertRaises(PlanValidationError):
                    build_sql_from_plan(bad_plan)

    def test_rejects_out_of_range_gpa(self) -> None:
        bad_plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="students",
            select_columns=["students.name"],
            filters=[FilterCondition(column="students.gpa", operator=">", value=4.5)],
        )
        with self.assertRaises(PlanValidationError):
            build_sql_from_plan(bad_plan)

    def test_rejects_unconnected_join(self) -> None:
        bad_plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="students",
            join_tables=["courses"],
            select_columns=["students.name", "courses.title"],
        )
        with self.assertRaises(PlanValidationError):
            build_sql_from_plan(bad_plan)

    def test_rejects_non_numeric_avg(self) -> None:
        bad_plan = QueryPlan(
            supported=True,
            intent="avg",
            base_table="students",
            agg_column="students.name",
        )
        with self.assertRaises(PlanValidationError):
            build_sql_from_plan(bad_plan)

    def test_invalid_plan_from_gemini_does_not_hit_database_in_api(self) -> None:
        bad_plan = QueryPlan(
            supported=True,
            intent="select",
            base_table="students",
            select_columns=["students.password_hash"],
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_db = Path(tmp_dir) / "test.db"
            with (
                patch.dict(os.environ, {"GEMINI_API_KEY": "fake-test-key"}),
                patch("src.translator.request_query_plan", return_value=bad_plan),
                patch.object(api, "init_db", side_effect=lambda: init_db(temp_db)),
                patch.object(api, "get_connection", side_effect=lambda: get_connection(temp_db)) as mock_conn,
            ):
                with TestClient(api.app) as client:
                    mock_conn.reset_mock()
                    response = client.post("/query", json={"question": "show password hashes"})

        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertFalse(body["supported"])
        self.assertIn("Disallowed column", body["error"])
        self.assertNotIn("fake-test-key", response.text)
        mock_conn.assert_not_called()

    def test_local_env_loader_reads_key_without_overriding_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            env_file = Path(tmp_dir) / ".env"
            env_file.write_text('GEMINI_API_KEY="from-dotenv"\n', encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                with patch("src.ai_translator.BASE_DIR", Path(tmp_dir)):
                    self.assertEqual(get_gemini_api_key(), "from-dotenv")
            with patch.dict(os.environ, {"GEMINI_API_KEY": "from-env"}, clear=True):
                with patch("src.ai_translator.BASE_DIR", Path(tmp_dir)):
                    self.assertEqual(get_gemini_api_key(), "from-env")


if __name__ == "__main__":
    unittest.main()
