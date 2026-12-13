import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ProjectsApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = load_module("projects_api", "projects/api.py")

    def test_safe_slug(self):
        self.assertEqual(self.api.safe_slug("my-app"), "my-app")
        with self.assertRaises(self.api.ProjectError):
            self.api.safe_slug("../etc")
        with self.assertRaises(self.api.ProjectError):
            self.api.safe_slug("My App")

    def test_create_list_delete(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(self.api, "PROJECTS_DIR", d):
                project = self.api.create_project("my-app", "My App")
                self.assertFalse(project["git"])
                self.assertIn("AGENTS.md", project["rules"])
                self.assertIn("CLAUDE.md", project["rules"])
                self.assertEqual([x["slug"] for x in self.api.list_projects()], ["my-app"])
                self.api.delete_project("my-app")
                self.assertEqual(self.api.list_projects(), [])

    def test_clone_rejects_bad_url(self):
        with self.assertRaises(self.api.ProjectError):
            self.api.clone_project("file:///etc", "x")


if __name__ == "__main__":
    unittest.main()
