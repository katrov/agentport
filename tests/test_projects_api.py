import importlib.util
import io
import os
import pathlib
import tempfile
import unittest
import zipfile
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
        self.assertEqual(self.api.safe_slug("katrov.dev"), "katrov.dev")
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

    def test_ensure_default_project_skips_existing(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "agentport"))
            with mock.patch.object(self.api, "PROJECTS_DIR", d), \
                 mock.patch.object(self.api, "clone_project") as clone:
                self.assertFalse(self.api.ensure_default_project())
                clone.assert_not_called()

    def test_ensure_default_project_clones_configured_main(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(self.api, "PROJECTS_DIR", d), \
                 mock.patch.dict(os.environ, {
                     "AGENTPORT_DEFAULT_PROJECT_URL": "https://example.com/fork.git",
                     "AGENTPORT_DEFAULT_PROJECT_BRANCH": "main",
                 }), \
                 mock.patch.object(self.api, "clone_project") as clone:
                clone.side_effect = lambda url, slug, branch="": os.makedirs(
                    os.path.join(d, slug))
                self.assertTrue(self.api.ensure_default_project())
                clone.assert_called_once_with(
                    "https://example.com/fork.git", "agentport", branch="main")

    def test_ensure_default_project_ignores_clone_error(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(self.api, "PROJECTS_DIR", d), \
                 mock.patch.object(self.api, "clone_project",
                                   side_effect=self.api.ProjectError("boom")):
                self.assertFalse(self.api.ensure_default_project())

    def test_upload_project_extracts_zip(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(self.api, "PROJECTS_DIR", d):
                zpath = pathlib.Path(d) / "proj.zip"
                with zipfile.ZipFile(zpath, "w") as archive:
                    archive.writestr("my-app/src/main.py", "print('hi')\n")
                    archive.writestr("my-app/README.md", "# hi\n")
                project = self.api.upload_project("my-app", str(zpath))
                self.assertEqual(project["slug"], "my-app")
                self.assertTrue((pathlib.Path(d) / "my-app" / "src" / "main.py").is_file())
                self.assertTrue((pathlib.Path(d) / "my-app" / "README.md").is_file())

    def test_rel_path(self):
        self.assertEqual(self.api.rel_path("src/main.py"), "src/main.py")
        self.assertEqual(self.api.rel_path("src\\main.py"), "src/main.py")
        self.assertEqual(self.api.rel_path("./src/a/"), "src/a")
        for bad in ("../x", "/etc", "a/../b", ".."):
            with self.assertRaises(self.api.ProjectError):
                self.api.rel_path(bad)

    def test_write_project_file_and_finish(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(self.api, "PROJECTS_DIR", d):
                data = b"print('hi')\n"
                self.api.write_project_file("my-app", "src/main.py", io.BytesIO(data), len(data))
                self.api.finish_upload("my-app")
                project = self.api.project_meta("my-app")
                self.assertIn("AGENTS.md", project["rules"])
                self.assertTrue((pathlib.Path(d) / "my-app" / "src" / "main.py").is_file())

    def test_upload_project_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(self.api, "PROJECTS_DIR", d):
                zpath = pathlib.Path(d) / "bad.zip"
                with zipfile.ZipFile(zpath, "w") as archive:
                    archive.writestr("../evil.txt", "x")
                with self.assertRaises(self.api.ProjectError):
                    self.api.upload_project("bad", str(zpath))

    def test_clone_is_full_and_allows_dotted_slug(self):
        with tempfile.TemporaryDirectory() as d:
            def fake_run(cmd, **kwargs):
                os.makedirs(cmd[-1], exist_ok=True)
                return mock.Mock(returncode=0, stdout="", stderr="")
            with mock.patch.object(self.api, "PROJECTS_DIR", d), \
                    mock.patch.object(self.api.subprocess, "run", side_effect=fake_run) as run:
                project = self.api.clone_project("https://github.com/katrov/katrov.dev", "")
            self.assertEqual(project["slug"], "katrov.dev")
            cmd = run.call_args.args[0]
            self.assertEqual(cmd[:2], ["git", "clone"])
            self.assertNotIn("--depth", cmd)
            self.assertNotIn("--single-branch", cmd)
            self.assertNotIn("--no-single-branch", cmd)


if __name__ == "__main__":
    unittest.main()
