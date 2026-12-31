import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile
import threading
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

    def test_context_file_includes_team_goal_and_env(self):
        team = self.api.create_team("ctx", "app", goal="ship it")
        tid = self.api.create_task(team["id"], "Context task")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        context = pathlib.Path(root, "CONTEXT.md").read_text(encoding="utf-8")
        self.assertIn("ship it", context)
        self.assertIn("Context task", context)
        self.assertIn("env.json", context)
        self.assertIn(task["id"], context)

    def test_draft_can_be_edited_and_published(self):
        team = self.api.create_team("drafts", "app")
        draft = self.api.create_task(team["id"], "Draft", brief="first", draft=True)
        self.assertEqual(draft["status"], "draft")
        with self.assertRaisesRegex(ValueError, "Добавьте задачу"):
            self.api.control_run(team["id"], "run")
        updated = self.api.update_task(
            draft["id"], title="Refined", brief="more", role="Dev", priority=1,
            repos=["app/app"], write_scopes=["app:src/**"], depends_on=[],
        )
        self.assertEqual(updated["title"], "Refined")
        self.assertEqual(updated["brief"], "more")
        self.assertEqual(updated["role"], "Dev")
        self.assertEqual(updated["priority"], 1)
        self.assertEqual(json.loads(updated["repos"]), ["app/app"])
        self.assertEqual(json.loads(updated["write_scopes"]), ["app/app:src/**"])
        # Editing explicit dependencies must not remove the implicit parent edge.
        parent = self.api.create_task(team["id"], "Parent", draft=True)
        child = self.api.create_task(team["id"], "Child", parent_id=parent["id"], draft=True)
        self.api.update_task(child["id"], depends_on=[])
        self.assertEqual(self.api.get_task(child["id"])["depends_on"], [parent["id"]])
        published = self.api.publish_task(draft["id"])
        self.assertEqual(published["status"], "queued")
        with self.assertRaisesRegex(ValueError, "только черновик"):
            self.api.update_task(draft["id"], title="Nope")
        run = self.api.control_run(team["id"], "run")
        self.assertEqual(self.api.get_task(draft["id"])["run_id"], run["id"])

    def test_queued_task_can_be_returned_to_draft(self):
        team = self.api.create_team("back-to-draft", "app")
        task = self.api.create_task(team["id"], "Queued")
        self.assertEqual(task["status"], "queued")
        draft = self.api.draft_task(task["id"])
        self.assertEqual(draft["status"], "draft")
        self.assertEqual(draft["run_id"], "")
        with self.assertRaisesRegex(ValueError, "только задачу в очереди"):
            self.api.draft_task(task["id"])
        self.api.publish_task(task["id"])
        self.assertEqual(self.api.get_task(task["id"])["status"], "queued")

    def test_plan_task_hierarchy(self):
        team = self.api.create_team("plan", "app")
        root = self.api.create_task(team["id"], "Epic", plan=True)
        self.assertEqual(root["role"], "Планировщик")
        self.assertEqual(root["plan"], 1)
        child = self.api.create_task(team["id"], "Sub", parent_id=root["id"], role="Разработка")
        self.assertEqual(child["parent_id"], root["id"])
        self.assertEqual(child["role"], "Разработка")
        self.assertEqual(child["depends_on"], [root["id"]])
        with self.assertRaisesRegex(ValueError, "планы"):
            self.api.enqueue(root["id"])
        with self.assertRaisesRegex(ValueError, "unknown parent"):
            self.api.create_task(team["id"], "Bad", parent_id="tk-unknown")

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

    def test_delete_team_removes_tasks_worktrees_and_dependencies(self):
        team = self.api.create_team("delete-me", "app")
        parent = self.api.create_task(team["id"], "Parent")["id"]
        self.api.create_task(
            team["id"], "Child", depends_on=[parent],
        )
        task, root, _ = self.api.assign_task(parent, "codex")
        stopped = []
        result = self.api.delete_team(
            team["id"], stop_sessions=lambda team_id: stopped.append(team_id),
        )
        self.assertEqual(result["tasks"], 2)
        self.assertEqual(stopped, [team["id"]])
        self.assertIsNone(self.api.get_team(team["id"]))
        self.assertEqual(self.api.list_tasks(team_id=team["id"]), [])
        self.assertFalse(os.path.exists(root))
        branch = f"ap/{parent}/app/app"
        self.assertNotIn(
            branch, git(self.api.sync_repos("app")[0]["path"], "branch").stdout,
        )
        conn = self.api.db()
        try:
            self.assertFalse(conn.execute(
                "SELECT 1 FROM tasks WHERE team_id=?", (team["id"],),
            ).fetchone())
            self.assertFalse(conn.execute(
                "SELECT 1 FROM team_members WHERE team_id=?", (team["id"],),
            ).fetchone())
        finally:
            conn.close()

    def test_test_command_gate_blocks_integration(self):
        team = self.api.create_team("test-gate", "app")
        self.api.update_team(team["id"], test_command="false", require_tests=True)
        tid = self.api.create_task(team["id"], "Gate")["id"]
        task, _root, _ = self.api.assign_task(tid, "codex")
        self.api.accept_task(tid, task["attempt"])
        self.api.complete_task(tid, summary="done")
        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(tid)
        self.api._run_integration(tid)
        self.assertEqual(self.api.get_task(tid)["status"], "failed")
        queue = {item["task_id"]: item for item in self.api.integration_queue()}
        self.assertIn("tests failed", queue[tid]["log"])

    def test_test_command_gate_allows_integration(self):
        team = self.api.create_team("test-gate-ok", "app")
        self.api.update_team(team["id"], test_command="true", require_tests=True)
        tid = self.api.create_task(team["id"], "Gate ok")["id"]
        task, _root, _ = self.api.assign_task(tid, "codex")
        self.api.accept_task(tid, task["attempt"])
        self.api.complete_task(tid, summary="done")
        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(tid)
        self.api._run_integration(tid)
        self.assertEqual(self.api.get_task(tid)["status"], "integrated")

    def test_scope_hook_blocks_commits_outside_write_scopes(self):
        team = self.api.create_team("scope-hook", "app")
        tid = self.api.create_task(
            team["id"], "Scoped", write_scopes=["app:src/**"],
        )["id"]
        _task, root, _ = self.api.assign_task(tid, "codex")
        repo = pathlib.Path(root, "app/app")
        os.makedirs(repo / "src", exist_ok=True)
        (repo / "src" / "ok.txt").write_text("ok")
        git(repo, "add", "src/ok.txt")
        self.assertEqual(git(repo, "commit", "-m", "in scope").returncode, 0)
        (repo / "README.md").write_text("outside")
        git(repo, "add", "README.md")
        self.assertNotEqual(git(repo, "commit", "-m", "outside scope").returncode, 0)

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
        git(repo, "-c", "core.hooksPath=/dev/null", "commit", "-m", "rename")
        with self.assertRaisesRegex(ValueError, "outside write scopes"):
            self.api.complete_task(tid)
        git(repo, "mv", "forbidden.md", "README.md")
        git(repo, "-c", "core.hooksPath=/dev/null", "commit", "-m", "restore")
        self.api.complete_task(tid)
        (repo / "file").write_text("late")
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            self.api.enqueue(tid)
        git(repo, "add", "file")
        git(repo, "-c", "core.hooksPath=/dev/null", "commit", "-m", "late")
        with self.assertRaisesRegex(ValueError, "outside write scopes"):
            self.api.enqueue(tid)

    def test_prune_task_removes_worktrees_and_branches(self):
        team = self.api.create_team("prune", "app")
        tid = self.api.create_task(team["id"], "Prune me")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        repo = pathlib.Path(root, "app/app")
        self.assertTrue(os.path.isdir(repo))
        self.api.accept_task(tid, task["attempt"])
        (repo / "feature").write_text("ok")
        git(repo, "add", "feature")
        git(repo, "commit", "-m", "feature")
        self.api.complete_task(tid, summary="feature")
        branch = f"ap/{tid}/app/app"
        self.assertTrue(os.path.isdir(repo))
        self.api.prune_task(tid)
        self.assertEqual(self.api.workspaces_for_task(tid), [])
        self.assertFalse(os.path.isdir(repo))
        self.assertNotIn(branch, git(self.api.sync_repos("app")[0]["path"], "branch").stdout)

    def test_task_attempts_records_lifecycle(self):
        team = self.api.create_team("attempts", "app")
        tid = self.api.create_task(team["id"], "Log attempts")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        self.api.accept_task(tid, task["attempt"])
        repo = pathlib.Path(root, "app/app")
        (repo / "x").write_text("x")
        git(repo, "add", "x")
        git(repo, "commit", "-m", "x")
        self.api.complete_task(tid, summary="done")
        rows = self.api.task_attempts(tid)
        self.assertEqual([r["status"] for r in rows], ["done"])
        self.assertEqual(rows[-1]["summary"], "done")
        self.assertTrue(rows[0]["started_at"] > 0)
        self.assertTrue(rows[0]["finished_at"] > 0)

    def test_prune_refuses_active_and_never_started(self):
        team = self.api.create_team("prune-guard", "app")
        tid = self.api.create_task(team["id"], "Never started")["id"]
        with self.assertRaisesRegex(ValueError, "never started"):
            self.api.prune_task(tid)
        task, root, _ = self.api.assign_task(tid, "codex")
        with self.assertRaisesRegex(ValueError, "active"):
            self.api.prune_task(tid)

    def test_max_attempts_config(self):
        team = self.api.create_team("attempts-config", "app")
        updated = self.api.update_team(team["id"], max_attempts=4)
        self.assertEqual(updated["max_attempts"], 4)
        with self.assertRaisesRegex(ValueError, "1..8"):
            self.api.update_team(team["id"], max_attempts=9)

    def test_integration_conflict_records_files_and_reopen_flow(self):
        team = self.api.create_team("merge-clash", "app")
        # Задачи A и B создаются до интеграции A: обе отталкиваются от main,
        # поэтому слияние B поверх уже интегрированной A даёт конфликт.
        a = self.api.create_task(team["id"], "Change A")["id"]
        task, root, _ = self.api.assign_task(a, "codex")
        self.api.accept_task(a, task["attempt"])
        repo_a = pathlib.Path(root, "app/app")
        (repo_a / "README.md").write_text("# app\nA\n")
        git(repo_a, "add", "README.md")
        git(repo_a, "commit", "-m", "A")
        self.api.complete_task(a)

        b = self.api.create_task(team["id"], "Change B")["id"]
        task, root, _ = self.api.assign_task(b, "codex-2")
        self.api.accept_task(b, task["attempt"])
        repo_b = pathlib.Path(root, "app/app")
        (repo_b / "README.md").write_text("# app\nB\n")
        git(repo_b, "add", "README.md")
        git(repo_b, "commit", "-m", "B")
        self.api.complete_task(b)

        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(a)
        self.api._run_integration(a)
        self.assertEqual(self.api.get_task(a)["status"], "integrated")

        # Слияние B поверх A конфликтует по README.md.
        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(b)
        self.api._run_integration(b)
        final = self.api.get_task(b)
        self.assertEqual(final["status"], "conflict")
        self.assertIn("README.md", final["conflicts"])
        # Возврат в очередь сохраняет конфликты для переназначенного worker.
        self.api.reopen_task(b)
        queued = self.api.get_task(b)
        self.assertEqual(queued["status"], "queued")
        self.assertIn("README.md", queued["conflicts"])
        self.assertIn("конфликта интеграции", queued["result"])

    def test_integration_retry_increments_attempt_and_preserves_conflict_log(self):
        team = self.api.create_team("merge-retry", "app")
        a = self.api.create_task(team["id"], "Change A")["id"]
        task, root, _ = self.api.assign_task(a, "codex")
        self.api.accept_task(a, task["attempt"])
        repo_a = pathlib.Path(root, "app/app")
        (repo_a / "CONFLICT_RETRY.md").write_text("line\nA\n")
        git(repo_a, "add", "CONFLICT_RETRY.md")
        git(repo_a, "commit", "-m", "A")
        self.api.complete_task(a)

        b = self.api.create_task(team["id"], "Change B")["id"]
        task, root, _ = self.api.assign_task(b, "codex-2")
        self.api.accept_task(b, task["attempt"])
        repo_b = pathlib.Path(root, "app/app")
        (repo_b / "CONFLICT_RETRY.md").write_text("line\nB\n")
        git(repo_b, "add", "CONFLICT_RETRY.md")
        git(repo_b, "commit", "-m", "B")
        self.api.complete_task(b)

        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(a)
        self.api._run_integration(a)
        self.assertEqual(self.api.get_task(a)["status"], "integrated")

        # Первая попытка интеграции B даёт конфликт.
        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(b)
        self.api._run_integration(b)
        self.assertEqual(self.api.get_task(b)["status"], "conflict")
        q1 = next(row for row in self.api.integration_queue() if row["task_id"] == b)
        self.assertEqual(q1["attempt"], 1)
        self.assertIn("CONFLICT_RETRY.md", q1["log"])

        # Повторная интеграция увеличивает attempt и сохраняет лог конфликта.
        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(b)
        self.api._run_integration(b)
        self.assertEqual(self.api.get_task(b)["status"], "conflict")
        q2 = next(row for row in self.api.integration_queue() if row["task_id"] == b)
        self.assertEqual(q2["attempt"], 2)
        self.assertIn("CONFLICT_RETRY.md", q2["log"])

        # Reopen после конфликта сохраняет лог в integration_queue и пишет понятное событие.
        self.api.reopen_task(b)
        queued = self.api.get_task(b)
        self.assertEqual(queued["status"], "queued")
        self.assertIn("конфликта интеграции", queued["result"])
        q_after = next(row for row in self.api.integration_queue() if row["task_id"] == b)
        self.assertIn("CONFLICT_RETRY.md", q_after["log"])
        events = self.api.events(team["id"])
        self.assertTrue(any(e["kind"] == "reopen" and "CONFLICT_RETRY.md" in e["message"] for e in events))

        # Задача, упавшая без попытки интеграции, не может быть отправлена в повторную интеграцию.
        c = self.api.create_task(team["id"], "Fail before integration")["id"]
        task_c, _, _ = self.api.assign_task(c, "codex-3")
        self.api.accept_task(c, task_c["attempt"])
        self.api.complete_task(c, status="failed", summary="boom")
        with self.assertRaises(ValueError):
            self.api.enqueue(c)

    def test_manifest_free_repo_infers_default_branch(self):
        make_repo(self.projects, "trunkrepo")
        repo = pathlib.Path(self.projects, "trunkrepo")
        self.assertEqual(git(str(repo), "branch", "-m", "main", "trunk").returncode, 0)
        repos, _ = self.api.project_manifest("trunkrepo")
        self.assertEqual(repos[0]["branch"], "trunk")

    def test_base_branch_overrides_repo_branch(self):
        repo_path = self.api.sync_repos("app")[0]["path"]
        git(repo_path, "checkout", "-b", "feature")
        (pathlib.Path(repo_path) / "FEAT.md").write_text("feat")
        git(repo_path, "add", "FEAT.md")
        git(repo_path, "commit", "-m", "feat")
        git(repo_path, "checkout", "main")
        team = self.api.create_team("base-branch", "app")
        tid = self.api.create_task(team["id"], "From feature", base_branch="feature")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        wt = pathlib.Path(root, "app/app")
        # Worktree создан от ветки feature, а не от main.
        self.assertTrue((wt / "FEAT.md").exists())

    def _integration_branch_commit(self, slug):
        repo_path = self.api.sync_repos(slug)[0]["path"]
        branch = f"agentport/integration/{slug}/{slug}"
        git(repo_path, "checkout", "-b", branch)
        (pathlib.Path(repo_path) / "INTEGRATED.md").write_text("integrated\n")
        git(repo_path, "add", "INTEGRATED.md")
        git(repo_path, "commit", "-m", "integrated")
        git(repo_path, "checkout", "main")
        return repo_path

    def test_integration_branch_is_base(self):
        make_repo(self.projects, "intbase")
        self._integration_branch_commit("intbase")
        team = self.api.create_team("integ-base", "intbase")
        tid = self.api.create_task(team["id"], "From integration")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        wt = pathlib.Path(root, "intbase", "intbase")
        # Новая задача видит изменения, уже смерженные в интеграционную ветку.
        self.assertTrue((wt / "INTEGRATED.md").exists())

    def test_repo_branch_used_without_integration(self):
        make_repo(self.projects, "repobranch")
        project = pathlib.Path(self.projects, "repobranch")
        (project / "agentport.json").write_text(
            json.dumps({"repos": [{"id": "repobranch", "branch": "feature"}]}),
            encoding="utf-8",
        )
        git(str(project), "checkout", "-b", "feature")
        (project / "FEATURE.md").write_text("feature-branch\n")
        git(str(project), "add", "FEATURE.md")
        git(str(project), "commit", "-m", "feature")
        git(str(project), "checkout", "main")
        team = self.api.create_team("repo-branch", "repobranch")
        tid = self.api.create_task(team["id"], "From repo branch")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        wt = pathlib.Path(root, "repobranch", "repobranch")
        # Без интеграционной ветки базой служит ветка репозитория из манифеста.
        self.assertTrue((wt / "FEATURE.md").exists())

    def test_base_branch_overrides_integration(self):
        make_repo(self.projects, "overbase")
        self._integration_branch_commit("overbase")
        repo_path = self.api.sync_repos("overbase")[0]["path"]
        git(repo_path, "checkout", "-b", "feature")
        (pathlib.Path(repo_path) / "FEAT.md").write_text("feat\n")
        git(repo_path, "add", "FEAT.md")
        git(repo_path, "commit", "-m", "feat")
        git(repo_path, "checkout", "main")
        team = self.api.create_team("integ-override", "overbase")
        tid = self.api.create_task(team["id"], "Override base", base_branch="feature")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        wt = pathlib.Path(root, "overbase", "overbase")
        # Явный base_branch перекрывает интеграционную ветку.
        self.assertTrue((wt / "FEAT.md").exists())
        self.assertFalse((wt / "INTEGRATED.md").exists())

    def test_reopen_resets_dependents(self):
        team = self.api.create_team("cascade", "app")
        parent = self.api.create_task(team["id"], "Parent")["id"]
        child = self.api.create_task(team["id"], "Child", depends_on=[parent])["id"]
        task, root, _ = self.api.assign_task(parent, "codex")
        self.api.accept_task(parent, task["attempt"])
        repo = pathlib.Path(root, "app/app")
        (repo / "x").write_text("x")
        git(repo, "add", "x")
        git(repo, "commit", "-m", "x")
        self.api.complete_task(parent, summary="done")
        # Потомок стартует после готовности родителя.
        child_task, _, _ = self.api.assign_task(child, "codex-2")
        self.api.accept_task(child, child_task["attempt"])
        self.assertEqual(self.api.get_task(child)["status"], "working")
        # Возврат родителя в очередь каскадно возвращает потомка в очередь.
        stopped = []
        self.api.reopen_task(parent, stop=lambda task: stopped.append(task["id"]))
        self.assertEqual(self.api.get_task(parent)["status"], "queued")
        reset = self.api.get_task(child)
        self.assertEqual(reset["status"], "queued")
        self.assertIn(child, stopped)
        self.assertGreater(reset["attempt"], child_task["attempt"])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.api.complete_task(child, attempt=child_task["attempt"])

    def test_restore_waits_for_orchestration_worker(self):
        team = self.api.create_team("restore-lock", "app")
        raw = pathlib.Path(self.db).read_bytes()
        done = threading.Event()
        errors = []

        def restore():
            try:
                self.api.restore_backup(raw)
            except Exception as exc:  # pragma: no cover - assertion below reports it
                errors.append(exc)
            finally:
                done.set()

        with self.api._ORCHESTRATION_LOCK:
            thread = threading.Thread(target=restore)
            thread.start()
            self.assertFalse(done.wait(0.1))
        thread.join(5)
        self.assertTrue(done.is_set())
        self.assertEqual(errors, [])
        self.assertEqual(self.api.get_team(team["id"])["id"], team["id"])

    def test_assign_reviewer_and_reset(self):
        team = self.api.create_team("rev-flow", "app")
        self.api.update_team(team["id"], require_review=True, reviewer_role="qa")
        tid = self.api.create_task(team["id"], "Reviewed", role="dev")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        self.api.accept_task(tid, task["attempt"])
        repo = pathlib.Path(root, "app/app")
        (repo / "y").write_text("y")
        git(repo, "add", "y")
        git(repo, "commit", "-m", "y")
        done = self.api.complete_task(tid, summary="done")
        self.assertEqual(done["review_status"], "pending")
        self.api.assign_reviewer(tid, "mb-1", "qa-1")
        self.assertEqual(self.api.get_task(tid)["reviewer_id"], "mb-1")
        with self.assertRaisesRegex(ValueError, "already assigned"):
            self.api.assign_reviewer(tid, "mb-2", "qa-2")
        self.api.review_task(tid, "approved", "ok", task["attempt"], "qa-1")
        self.assertEqual(self.api.get_task(tid)["reviewer_id"], "")

    def test_run_budget_seconds_config(self):
        team = self.api.create_team("run-budget", "app")
        self.api.update_team(team["id"], run_budget_seconds=3600)
        self.assertEqual(self.api.get_team(team["id"])["run_budget_seconds"], 3600)
        with self.assertRaisesRegex(ValueError, "604800"):
            self.api.update_team(team["id"], run_budget_seconds=999999)

    def test_team_stats(self):
        team = self.api.create_team("stats", "app")
        tid = self.api.create_task(team["id"], "Metric", role="dev")["id"]
        task, root, _ = self.api.assign_task(tid, "codex")
        self.api.accept_task(tid, task["attempt"])
        repo = pathlib.Path(root, "app/app")
        (repo / "z").write_text("z")
        git(repo, "add", "z")
        git(repo, "commit", "-m", "z")
        self.api.complete_task(tid, summary="done")
        stats = self.api.team_stats(team["id"])
        self.assertEqual(stats["statuses"].get("done"), 1)
        self.assertEqual(stats["roles"].get("dev"), 1)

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

    def test_sync_integration_branch_before_worktree(self):
        project = pathlib.Path(make_repo(self.projects, "syncint"))
        team = self.api.create_team("syncint", "syncint")
        first = self.api.create_task(team["id"], "First")["id"]
        task, root, _ = self.api.assign_task(first, "codex")
        self.api.accept_task(first, task["attempt"])
        wt1 = pathlib.Path(root, "syncint/syncint")
        (wt1 / "INTEGRATED.md").write_text("from-task-1")
        git(wt1, "add", "INTEGRATED.md")
        git(wt1, "commit", "-m", "task 1")
        self.api.complete_task(first)
        with mock.patch.object(self.api, "_ensure_worker"):
            self.api.enqueue(first)
        self.api._run_integration(first)
        self.assertEqual(self.api.get_task(first)["status"], "integrated")

        # Свежий фикс напрямую в основной ветке репозитория.
        (project / "HOTFIX.md").write_text("hotfix-v1")
        git(project, "add", "HOTFIX.md")
        git(project, "commit", "-m", "hotfix v1")

        second = self.api.create_task(team["id"], "Second")["id"]
        _, root2, _ = self.api.assign_task(second, "codex-2")
        wt2 = pathlib.Path(root2, "syncint/syncint")
        self.assertEqual((wt2 / "INTEGRATED.md").read_text(), "from-task-1")
        self.assertEqual((wt2 / "HOTFIX.md").read_text(), "hotfix-v1")

        # Локальные незакоммиченные правки в integration-worktree не перезаписываются.
        self.api.cancel_task(second)
        it_dir = pathlib.Path(self.work, "syncint", self.api.INTEGRATION_DIR, "syncint")
        (it_dir / "LOCAL_DRAFT.md").write_text("keep-me")
        (project / "HOTFIX2.md").write_text("hotfix-v2")
        git(project, "add", "HOTFIX2.md")
        git(project, "commit", "-m", "hotfix v2")
        third = self.api.create_task(team["id"], "Third")["id"]
        _, root3, _ = self.api.assign_task(third, "codex-3")
        wt3 = pathlib.Path(root3, "syncint/syncint")
        self.assertEqual((it_dir / "LOCAL_DRAFT.md").read_text(), "keep-me")
        self.assertFalse((wt3 / "HOTFIX2.md").exists())

    def test_create_task_rejects_dependency_cycles(self):
        team = self.api.create_team("cycles", "app")
        a = self.api.create_task(team["id"], "A")["id"]
        b = self.api.create_task(team["id"], "B", depends_on=[a])["id"]
        # Прямой самоцикл: новая задача получает id, который уже в depends_on.
        with mock.patch.object(self.api, "_new_id", return_value=a):
            with self.assertRaisesRegex(ValueError, "Циклическая зависимость"):
                self.api.create_task(team["id"], "Self", depends_on=[a])
        # Транзитивный цикл в графе зависимостей: A -> B -> A.
        with self.api._transaction() as conn:
            conn.execute("INSERT INTO task_dependencies(task_id, depends_on) VALUES(?, ?)", (a, b))
        with self.assertRaisesRegex(ValueError, "Циклическая зависимость"):
            self.api.create_task(team["id"], "C", depends_on=[b])


if __name__ == "__main__":
    unittest.main()
