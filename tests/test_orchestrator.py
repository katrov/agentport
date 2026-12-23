import importlib.util
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", repo, *args], capture_output=True, text=True, timeout=60,
    )


def make_repo(root, slug):
    repo = os.path.join(root, slug)
    if os.path.isdir(repo):
        return repo
    os.makedirs(repo)
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.email", "agent@agentport.local")
    git(repo, "config", "user.name", "agentport")
    with open(os.path.join(repo, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("# " + slug + "\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "init")
    return repo


class OrchestratorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.projects = os.path.join(cls.tmp.name, "projects")
        cls.work = os.path.join(cls.tmp.name, "work")
        cls.db = os.path.join(cls.tmp.name, "teams.db")
        os.makedirs(cls.projects)
        os.environ["AGENTPORT_PROJECTS"] = cls.projects
        os.environ["AGENTPORT_WORK_ROOT"] = cls.work
        os.environ["AGENTPORT_TEAMS_DB"] = cls.db
        cls.api = load_module("orchestrator", "sessions/orchestrator.py")
        make_repo(cls.projects, "app")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in ("AGENTPORT_PROJECTS", "AGENTPORT_WORK_ROOT", "AGENTPORT_TEAMS_DB"):
            os.environ.pop(key, None)

    def setUp(self):
        try:
            os.remove(self.db)
        except OSError:
            pass

    def test_team_and_task_lifecycle(self):
        team = self.api.create_team("release", "app", goal="ship")
        self.assertEqual(team["project"], "app")

        task = self.api.create_task(team["id"], "Migrate API")
        self.assertEqual(task["status"], "queued")
        self.assertEqual(task["repos"], '["app/app"]')

        task, workspace, env = self.api.assign_task(task["id"], "claude-9", "claude", "opus")
        self.assertEqual(task["status"], "working")
        self.assertEqual(task["tool"], "claude")
        self.assertEqual(task["model"], "opus")
        self.assertEqual(env["AGENTPORT_TASK_MODEL"], "opus")
        self.assertTrue(os.path.isdir(os.path.join(workspace, "app", "app")))
        self.assertTrue(os.path.isfile(os.path.join(workspace, "TASK.md")))
        self.assertTrue(os.path.isfile(os.path.join(workspace, "env.json")))
        self.assertIn("AGENTPORT_PORT_BASE", env)

        done = self.api.complete_task(task["id"], summary="ok")
        self.assertEqual(done["status"], "done")

    def test_worktrees_are_isolated(self):
        team = self.api.create_team("parallel", "app")
        a = self.api.create_task(team["id"], "Task A", write_scopes=["app:a/**"])
        b = self.api.create_task(team["id"], "Task B", write_scopes=["app:b/**"])
        _, wa, _ = self.api.assign_task(a["id"], "claude-1")
        _, wb, _ = self.api.assign_task(b["id"], "claude-2")
        self.assertNotEqual(wa, wb)
        wts = self.api.workspaces_for_task(a["id"])
        self.assertEqual(len(wts), 1)
        self.assertEqual(wts[0]["repo_id"], "app/app")
        self.assertIn(f"ap/{a['id']}/app/app", wts[0]["branch"])

    def test_multi_project_team(self):
        make_repo(self.projects, "web")
        team = self.api.create_team("multi", ["app", "web"], goal="both")
        self.assertEqual(sorted(team["projects"]), ["app", "web"])
        task = self.api.create_task(team["id"], "Cross project")
        self.assertEqual(sorted(self.api._task_repo_keys(task)), ["app/app", "web/web"])
        task, workspace, env = self.api.assign_task(task["id"], "claude-7")
        self.assertTrue(os.path.isdir(os.path.join(workspace, "app", "app")))
        self.assertTrue(os.path.isdir(os.path.join(workspace, "web", "web")))
        wts = self.api.workspaces_for_task(task["id"])
        self.assertEqual(sorted(w["repo_id"] for w in wts), ["app/app", "web/web"])

    def test_update_team(self):
        make_repo(self.projects, "web")
        team = self.api.create_team("old", "app", goal="old goal")
        updated = self.api.update_team(
            team["id"], slug="new", projects=["app", "web"], goal="new goal",
        )
        self.assertEqual(updated["slug"], "new")
        self.assertEqual(updated["projects"], ["app", "web"])
        self.assertEqual(updated["goal"], "new goal")

    def test_scope_conflict_blocks_assign(self):
        team = self.api.create_team("conflict", "app")
        a = self.api.create_task(team["id"], "Task A", write_scopes=["app:src/**"])
        b = self.api.create_task(team["id"], "Task B", write_scopes=["app:src/**"])
        self.api.assign_task(a["id"], "claude-1")
        with self.assertRaises(ValueError):
            self.api.assign_task(b["id"], "claude-2")

    def test_integration_merges_change(self):
        team = self.api.create_team("integrate", "app")
        task = self.api.create_task(team["id"], "Add feature")
        task, workspace, _ = self.api.assign_task(task["id"], "claude-3")
        repo_dir = os.path.join(workspace, "app", "app")
        with open(os.path.join(repo_dir, "FEATURE.md"), "w", encoding="utf-8") as fh:
            fh.write("feature\n")
        git(repo_dir, "add", ".")
        git(repo_dir, "commit", "-m", "feature")
        self.api.complete_task(task["id"], summary="feature")
        conn = self.api.db()
        conn.execute(
            "INSERT INTO integration_queue (task_id, status, updated_at) VALUES (?,?,?)",
            (task["id"], "queued", 0),
        )
        conn.execute("UPDATE tasks SET status='integrating' WHERE id=?", (task["id"],))
        conn.commit()
        conn.close()
        self.api._run_integration(task["id"])
        final = self.api.get_task(task["id"])
        self.assertEqual(final["status"], "integrated")
        it_dir = os.path.join(self.work, "app", self.api.INTEGRATION_DIR, "app")
        self.assertTrue(os.path.isfile(os.path.join(it_dir, "FEATURE.md")))


if __name__ == "__main__":
    unittest.main()
