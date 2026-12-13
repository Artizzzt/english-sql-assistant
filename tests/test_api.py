"""Standard-library unittest tests for the FastAPI endpoints in src.api."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import src.api as api
from src.db import DB_PATH, get_connection, get_table_counts, init_db


class TestFastAPIEndpoints(unittest.TestCase):
    """Endpoint tests using an isolated temporary SQLite database."""

    def setUp(self) -> None:
        env_patch = patch.dict(os.environ, {"GEMINI_API_KEY": ""})
        env_patch.start()
        self.addCleanup(env_patch.stop)

        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)
        self.temp_db_path = Path(self._temp_dir.name) / "test_university.db"

        init_patch = patch.object(
            api, "init_db", side_effect=lambda: init_db(self.temp_db_path)
        )
        conn_patch = patch.object(
            api, "get_connection", side_effect=lambda: get_connection(self.temp_db_path)
        )
        self.mock_init_db = init_patch.start()
        self.mock_get_connection = conn_patch.start()
        self.addCleanup(init_patch.stop)
        self.addCleanup(conn_patch.stop)

        self.client = TestClient(api.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_health_endpoint(self) -> None:
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_schema_endpoint(self) -> None:
        response = self.client.get("/schema")
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertIn("tables", payload)
        tables = payload["tables"]
        self.assertEqual(
            set(tables.keys()),
            {"departments", "students", "courses", "enrollments"},
        )

        student_cols = {col["name"] for col in tables["students"]}
        self.assertEqual(
            student_cols,
            {"student_id", "name", "email", "year", "gpa", "dept_id"},
        )

    def test_supported_query(self) -> None:
        response = self.client.post(
            "/query",
            json={"question": "show students with GPA above 3.5"},
        )
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertTrue(payload["supported"])
        self.assertEqual(payload["params"], [3.5])
        self.assertIn("WHERE s.gpa > ?", payload["sql"])
        self.assertEqual(
            payload["columns"],
            ["student_id", "name", "email", "year", "gpa", "dept_name"],
        )
        self.assertEqual(len(payload["rows"]), 4)
        self.assertTrue(all(row["gpa"] > 3.5 for row in payload["rows"]))
        self.assertEqual(payload["limit"], 50)
        self.assertFalse(payload["truncated"])

    def test_unsupported_query_does_not_hit_database(self) -> None:
        self.mock_get_connection.reset_mock()

        response = self.client.post(
            "/query",
            json={"question": "show enrollments"},
        )
        self.assertEqual(response.status_code, 400)

        payload = response.json()
        self.assertFalse(payload["supported"])
        self.assertIn("Unsupported or ambiguous question", payload["error"])
        self.mock_get_connection.assert_not_called()

    def test_fifty_row_cap_and_truncation_flag(self) -> None:
        conn = get_connection(self.temp_db_path)
        try:
            with conn:
                extra_students = [
                    (f"Student {i}", f"student{i}@university.edu", (i % 4) + 1, 3.2, 1)
                    for i in range(1, 51)
                ]
                conn.executemany(
                    "INSERT INTO students (name, email, year, gpa, dept_id) VALUES (?, ?, ?, ?, ?);",
                    extra_students,
                )
        finally:
            conn.close()

        response = self.client.post(
            "/query",
            json={"question": "show all students"},
        )
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertTrue(payload["supported"])
        self.assertEqual(payload["limit"], 50)
        self.assertTrue(payload["truncated"])
        self.assertEqual(len(payload["rows"]), 50)

        if DB_PATH.exists():
            self.assertEqual(get_table_counts(DB_PATH)["students"], 6)


if __name__ == "__main__":
    unittest.main()
