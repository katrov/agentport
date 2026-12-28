import importlib.util
import os
import pathlib
import sqlite3
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SchemaMigrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.api = load_module("orchestrator_schema", "sessions/orchestrator.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_v3_db_gets_missing_attempts_table(self):
        path = os.path.join(self.tmp.name, "teams.db")
        with mock.patch.object(self.api, "DB_PATH", path):
            conn = sqlite3.connect(path)
            conn.executescript(self.api.SCHEMA)
            conn.execute("DROP TABLE task_attempts")
            conn.execute("PRAGMA user_version=3")
            conn.commit()
            conn.close()

            conn = self.api.db()
            try:
                tables = {row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                version = conn.execute("PRAGMA user_version").fetchone()[0]
            finally:
                conn.close()
        self.assertIn("task_attempts", tables)
        self.assertEqual(version, 6)

    def test_new_db_has_current_schema(self):
        path = os.path.join(self.tmp.name, "fresh.db")
        with mock.patch.object(self.api, "DB_PATH", path):
            conn = self.api.db()
            try:
                tables = {row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                version = conn.execute("PRAGMA user_version").fetchone()[0]
            finally:
                conn.close()
        self.assertIn("task_attempts", tables)
        self.assertEqual(version, 6)

    def test_v4_db_gets_team_feature_columns(self):
        path = os.path.join(self.tmp.name, "v4.db")
        with mock.patch.object(self.api, "DB_PATH", path):
            conn = sqlite3.connect(path)
            conn.executescript(self.api.SCHEMA)
            for column in ("webhook_url", "webhook_secret", "test_command",
                           "require_tests", "human_review"):
                conn.execute(f"ALTER TABLE teams DROP COLUMN {column}")
            conn.execute("PRAGMA user_version=4")
            conn.commit()
            conn.close()

            conn = self.api.db()
            try:
                columns = {row[1] for row in conn.execute("PRAGMA table_info(teams)")}
                version = conn.execute("PRAGMA user_version").fetchone()[0]
            finally:
                conn.close()
        for column in ("webhook_url", "webhook_secret", "test_command",
                       "require_tests", "human_review"):
            self.assertIn(column, columns)
        self.assertEqual(version, 6)

    def test_v5_db_gets_hierarchy_columns(self):
        path = os.path.join(self.tmp.name, "v5.db")
        with mock.patch.object(self.api, "DB_PATH", path):
            conn = sqlite3.connect(path)
            conn.executescript(self.api.SCHEMA)
            for column in ("parent_id", "plan"):
                conn.execute(f"ALTER TABLE tasks DROP COLUMN {column}")
            conn.execute("PRAGMA user_version=5")
            conn.commit()
            conn.close()

            conn = self.api.db()
            try:
                columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
                version = conn.execute("PRAGMA user_version").fetchone()[0]
            finally:
                conn.close()
        self.assertIn("parent_id", columns)
        self.assertIn("plan", columns)
        self.assertEqual(version, 6)

    def test_schema_has_task_attempts_columns(self):
        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(self.api.SCHEMA)
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            columns = {row[1] for row in conn.execute(
                "PRAGMA table_info(task_attempts)")}
        finally:
            conn.close()
        self.assertIn("task_attempts", tables)
        self.assertIn("attempt", columns)
        self.assertIn("status", columns)


if __name__ == "__main__":
    unittest.main()
