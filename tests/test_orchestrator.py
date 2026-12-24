import importlib.util
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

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
        self.assertEqual(task["status"], "claimed")
        self.assertEqual(env["AGENTPORT_TEAM_ROLE"], "worker")
        with self.assertRaises(ValueError):
            self.api.complete_task(task["id"])
        task = self.api.accept_task(task["id"], int(env["AGENTPORT_TASK_ATTEMPT"]))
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
            team["id"], slug="new", projects=["app", "web"], goal="new goal", budget_seconds=60,
        )
        self.assertEqual(updated["slug"], "new")
        self.assertEqual(updated["projects"], ["app", "web"])
        self.assertEqual(updated["goal"], "new goal")
        self.assertEqual(updated["budget_seconds"], 60)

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
        self.api.accept_task(task["id"], task["attempt"])
        self.api.complete_task(task["id"], summary="feature")
        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(task["id"])
        self.api._run_integration(task["id"])
        final = self.api.get_task(task["id"])
        self.assertEqual(final["status"], "integrated")
        it_dir = os.path.join(self.work, "app", self.api.INTEGRATION_DIR, "app")
        self.assertTrue(os.path.isfile(os.path.join(it_dir, "FEATURE.md")))
        self.assertEqual(self.api.integration_queue()[0]["attempt"], 1)
        self.api._run_integration(task["id"])
        self.assertEqual(self.api.integration_queue()[0]["attempt"], 1)

    def test_enabling_review_gate_marks_done_tasks_pending(self):
        team = self.api.create_team("review-existing", "app")
        tid = self.api.create_task(team["id"], "Existing")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        self.api.accept_task(tid, task["attempt"])
        repo = pathlib.Path(root, "app/app")
        (repo / "existing").write_text("ok")
        git(repo, "add", "existing")
        git(repo, "commit", "-m", "existing")
        self.api.complete_task(tid, attempt=task["attempt"])
        self.assertEqual(self.api.get_task(tid)["review_status"], "approved")
        self.api.update_team(team["id"], require_review=True)
        self.assertEqual(self.api.get_task(tid)["review_status"], "pending")

    def test_required_review_blocks_integration_until_approval(self):
        team = self.api.create_team("review", "app")
        self.api.update_team(team["id"], require_review=True)
        tid = self.api.create_task(team["id"], "Reviewed change")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        self.api.accept_task(tid, task["attempt"])
        repo = pathlib.Path(root, "app/app")
        (repo / "reviewed").write_text("ok")
        git(repo, "add", "reviewed")
        git(repo, "commit", "-m", "reviewed")
        done = self.api.complete_task(tid, attempt=task["attempt"])
        self.assertEqual(done["review_status"], "pending")
        with self.assertRaisesRegex(ValueError, "review approval"):
            self.api.enqueue(tid, task["attempt"])
        rejected = self.api.review_task(tid, "rejected", "needs changes", task["attempt"], "reviewer")
        self.assertEqual(rejected["review_status"], "rejected")
        with self.assertRaisesRegex(ValueError, "review approval"):
            self.api.enqueue(tid, task["attempt"])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.api.review_task(tid, "approved", attempt=task["attempt"] + 1, reviewer="reviewer")
        approved = self.api.review_task(tid, "approved", "looks good", task["attempt"], "reviewer")
        self.assertEqual(approved["review_status"], "approved")
        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(tid, task["attempt"])
        self.assertEqual(self.api.get_task(tid)["status"], "integrating")

    def test_retry_preserves_work_and_rejects_stale_results(self):
        team = self.api.create_team("retry", "app")
        tid = self.api.create_task(team["id"], "Retry")["id"]
        first, root, _ = self.api.assign_task(tid, "codex")
        draft = pathlib.Path(root, "app/app/draft")
        draft.write_text("local edits")
        self.api.cancel_task(tid)
        self.api.reopen_task(tid)
        retry, _, _ = self.api.assign_task(tid, "codex-2")
        self.assertEqual(draft.read_text(), "local edits")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.api.accept_task(tid, first["attempt"])
        self.api.accept_task(tid, retry["attempt"])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.api.complete_task(tid, "failed", attempt=first["attempt"])
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            self.api.complete_task(tid)
        self.assertEqual(self.api.get_task(tid)["status"], "working")

    def test_launch_failure_releases_scope(self):
        team = self.api.create_team("startup", "app")
        tid = self.api.create_task(team["id"], "Launch")["id"]
        with self.assertRaisesRegex(RuntimeError, "exited"):
            self.api.assign_task(tid, "codex", launch=mock.Mock(side_effect=RuntimeError("exited")))
        self.assertEqual(self.api.get_task(tid)["status"], "failed")
        other = self.api.create_task(team["id"], "Other")
        self.assertEqual(self.api.assign_task(other["id"], "codex")[0]["status"], "claimed")

    def test_scope_and_commit_checks(self):
        team = self.api.create_team("scoped", "app")
        tid = self.api.create_task(team["id"], "API", write_scopes=["app:src/**"])["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        self.api.accept_task(tid, task["attempt"])
        repo = pathlib.Path(root, "app/app")
        git(repo, "mv", "README.md", "forbidden.md")
        git(repo, "commit", "-m", "rename")
        with self.assertRaisesRegex(ValueError, "outside write scopes"):
            self.api.complete_task(tid)
        git(repo, "mv", "forbidden.md", "README.md")
        git(repo, "commit", "-m", "restore")
        self.api.complete_task(tid)
        (repo / "file").write_text("late")
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            self.api.enqueue(tid)
        git(repo, "add", "file")
        git(repo, "commit", "-m", "late")
        with self.assertRaisesRegex(ValueError, "outside write scopes"):
            self.api.enqueue(tid)

    def test_sequential_integrations_validate_same_worktree(self):
        project = pathlib.Path(make_repo(self.projects, "sequential"))
        (project / "agentport.json").write_text('{"validate":"test -f one"}')
        team = self.api.create_team("sequential", "sequential")
        for name in ("one", "two"):
            tid = self.api.create_task(team["id"], name)["id"]
            task, root, _ = self.api.assign_task(tid, "codex")
            self.api.accept_task(tid, task["attempt"])
            repo = pathlib.Path(root, "sequential/sequential")
            (repo / name).write_text(name)
            git(repo, "add", name)
            git(repo, "commit", "-m", name)
            self.api.complete_task(tid)
            with mock.patch.object(self.api, "_ensure_worker"):
                self.api.enqueue(tid)
            self.api._run_integration(tid)
            self.assertEqual(self.api.get_task(tid)["status"], "integrated")
        target = pathlib.Path(self.work, "sequential", self.api.INTEGRATION_DIR, "sequential")
        self.assertEqual((target / "one").read_text(), "one")
        self.assertEqual((target / "two").read_text(), "two")


if __name__ == "__main__":
    unittest.main()
