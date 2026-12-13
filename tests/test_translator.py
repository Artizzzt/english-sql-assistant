"""Standard-library unittest tests for src.translator."""

import os
import sqlite3
import unittest
from unittest.mock import patch

from src.db import SEED_PATH, SCHEMA_PATH
from src.translator import translate


class TestTranslatorSupportedQueries(unittest.TestCase):
    """Tests for all supported question patterns and their SQL parameters."""

    def setUp(self) -> None:
        env_patch = patch.dict(os.environ, {"GEMINI_API_KEY": ""})
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_show_all_students(self) -> None:
        for question in ("show all students", "  List ALL Students? ", "get all students."):
            with self.subTest(question=question):
                result = translate(question)
                self.assertTrue(result.is_supported)
                self.assertIsNone(result.error)
                self.assertEqual(result.params, ())
                self.assertIsNotNone(result.sql)
                self.assertIn("FROM students s", result.sql)
                self.assertIn("JOIN departments d ON s.dept_id = d.dept_id", result.sql)

    def test_show_students_with_gpa_above(self) -> None:
        for question, expected_gpa in (
            ("show students with GPA above 3.5", 3.5),
            ("students with gpa > 3", 3.0),
            ("list students with gpa greater than 0.0", 0.0),
            ("get students with gpa over 4.0?", 4.0),
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertTrue(result.is_supported)
                self.assertIsNone(result.error)
                self.assertEqual(result.params, (expected_gpa,))
                self.assertIsNotNone(result.sql)
                self.assertIn("WHERE s.gpa > ?", result.sql)
                self.assertNotIn(str(expected_gpa), result.sql)

    def test_show_students_with_gpa_below(self) -> None:
        for question, expected_gpa in (
            ("show students with GPA below 3.0", 3.0),
            ("students with gpa < 3.5", 3.5),
            ("list students with gpa less than 2.5", 2.5),
            ("get students with gpa under 4.0?", 4.0),
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertTrue(result.is_supported)
                self.assertIsNone(result.error)
                self.assertEqual(result.params, (expected_gpa,))
                self.assertIsNotNone(result.sql)
                self.assertIn("WHERE s.gpa < ?", result.sql)
                self.assertNotIn(str(expected_gpa), result.sql)

    def test_show_students_in_department(self) -> None:
        for question, expected_dept in (
            ("show students in Information Technology", "Information Technology"),
            ("list students in computer science?", "computer science"),
            ("students in Physics", "Physics"),
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertTrue(result.is_supported)
                self.assertIsNone(result.error)
                self.assertEqual(result.params, (expected_dept,))
                self.assertIsNotNone(result.sql)
                self.assertIn("FROM students s", result.sql)
                self.assertIn("WHERE LOWER(d.dept_name) = LOWER(?)", result.sql)
                self.assertNotIn(expected_dept, result.sql)

    def test_unknown_department_returns_no_rows(self) -> None:
        result = translate("show students in Physics")
        self.assertTrue(result.is_supported)
        self.assertEqual(result.params, ("Physics",))

        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            conn.executescript(SEED_PATH.read_text(encoding="utf-8"))
            rows = conn.execute(result.sql, result.params).fetchall()
            self.assertEqual(rows, [])
        finally:
            conn.close()

    def test_show_courses_in_department(self) -> None:
        for question, expected_dept in (
            ("show courses in Computer Science", "Computer Science"),
            ("list courses in information technology?", "information technology"),
            ("courses in Mathematics", "Mathematics"),
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertTrue(result.is_supported)
                self.assertIsNone(result.error)
                self.assertEqual(result.params, (expected_dept,))
                self.assertIsNotNone(result.sql)
                self.assertIn("FROM courses c", result.sql)
                self.assertIn("WHERE LOWER(d.dept_name) = LOWER(?)", result.sql)
                self.assertNotIn(expected_dept, result.sql)

    def test_how_many_students_per_department(self) -> None:
        for question in (
            "how many students per department",
            "How many students in each department?",
            "count students per department",
            "number of students per department",
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertTrue(result.is_supported)
                self.assertIsNone(result.error)
                self.assertEqual(result.params, ())
                self.assertIsNotNone(result.sql)
                self.assertIn("COUNT(s.student_id) AS student_count", result.sql)
                self.assertIn("LEFT JOIN students s ON d.dept_id = s.dept_id", result.sql)
                self.assertIn("GROUP BY d.dept_id, d.dept_name", result.sql)

    def test_show_average_gpa_per_department(self) -> None:
        for question in (
            "show average GPA per department",
            "average gpa per department?",
            "list avg gpa in each department",
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertTrue(result.is_supported)
                self.assertIsNone(result.error)
                self.assertEqual(result.params, ())
                self.assertIsNotNone(result.sql)
                self.assertIn("ROUND(AVG(s.gpa), 2) AS avg_gpa", result.sql)
                self.assertIn("LEFT JOIN students s ON d.dept_id = s.dept_id", result.sql)
                self.assertIn("GROUP BY d.dept_id, d.dept_name", result.sql)


class TestTranslatorRejections(unittest.TestCase):
    """Tests for empty, unsupported, invalid, ambiguous, and write-like inputs."""

    def setUp(self) -> None:
        env_patch = patch.dict(os.environ, {"GEMINI_API_KEY": ""})
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_empty_input(self) -> None:
        for question in ("", "   ", "\t\n"):
            with self.subTest(question=repr(question)):
                result = translate(question)
                self.assertFalse(result.is_supported)
                self.assertIsNone(result.sql)
                self.assertEqual(result.params, ())
                self.assertIsNotNone(result.error)
                self.assertIn("Please enter a question", result.error)

    def test_unsupported_questions(self) -> None:
        for question in (
            "show enrollments",
            "show courses with credits above 3",
            "average credits per department",
            "show students with GPA above 3.5 and year 3",
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertFalse(result.is_supported)
                self.assertIsNone(result.sql)
                self.assertEqual(result.params, ())
                self.assertIsNotNone(result.error)
                self.assertIn("Unsupported or ambiguous question", result.error)

    def test_invalid_gpa_values(self) -> None:
        for question in (
            "show students with GPA above -0.1",
            "show students with GPA above 4.1",
            "show students with GPA below -1",
            "show students with GPA below 4.5",
            "show students with GPA above 99",
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertFalse(result.is_supported)
                self.assertIsNone(result.sql)
                self.assertEqual(result.params, ())
                self.assertIsNotNone(result.error)
                self.assertIn("between 0.0 and 4.0", result.error)

        non_numeric = translate("show students with GPA above high")
        self.assertFalse(non_numeric.is_supported)
        self.assertIsNone(non_numeric.sql)
        self.assertIsNotNone(non_numeric.error)

    def test_ambiguous_department_names(self) -> None:
        for question in (
            "show courses in Computer Science or Mathematics",
            "show courses in Computer Science and Information Technology",
            "show students in Computer Science or Mathematics",
            "show students in Information Technology and Mathematics",
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertFalse(result.is_supported)
                self.assertIsNone(result.sql)
                self.assertEqual(result.params, ())
                self.assertIsNotNone(result.error)
                self.assertIn("Ambiguous department filter", result.error)

        missing_dept = translate("show courses in   ")
        self.assertFalse(missing_dept.is_supported)
        self.assertIsNone(missing_dept.sql)
        self.assertIsNotNone(missing_dept.error)

    def test_write_like_requests(self) -> None:
        for question in (
            "delete all students",
            "DROP TABLE students",
            "insert a new student",
            "update students gpa to 4.0",
            "create table temp (id int)",
            "alter table students",
        ):
            with self.subTest(question=question):
                result = translate(question)
                self.assertFalse(result.is_supported)
                self.assertIsNone(result.sql)
                self.assertEqual(result.params, ())
                self.assertIsNotNone(result.error)
                self.assertIn("read-only", result.error)


if __name__ == "__main__":
    unittest.main()
