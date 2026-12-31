import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {rel}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class WorkflowEngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.projects = pathlib.Path(cls.tmp.name, "projects")
        cls.work = pathlib.Path(cls.tmp.name, "work")
        cls.projects.mkdir()
        repo = cls.projects / "app"
        repo.mkdir()
        def git(*args):
            return subprocess.run(["git", "-C", str(repo), *args], check=True,
                                  capture_output=True, timeout=30)
        git("init", "-b", "main")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "test")
        (repo / "README.md").write_text("app\n")
        git("add", ".")
        git("commit", "-m", "init")
        os.environ.update({
            "AGENTPORT_PROJECTS": str(cls.projects),
            "AGENTPORT_WORK_ROOT": str(cls.work),
            "AGENTPORT_TEAMS_DB": str(pathlib.Path(cls.tmp.name, "teams.db")),
        })
        cls.store = load("orchestrator", "sessions/orchestrator.py")
        cls.engine = load("workflow_engine", "sessions/workflow_engine.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for key in ("AGENTPORT_PROJECTS", "AGENTPORT_WORK_ROOT", "AGENTPORT_TEAMS_DB"):
            os.environ.pop(key, None)
        sys.modules.pop("orchestrator", None)
        sys.modules.pop("workflow_engine", None)

    def setUp(self):
        try:
            os.unlink(os.environ["AGENTPORT_TEAMS_DB"])
        except OSError:
            pass
        shutil.rmtree(self.work, ignore_errors=True)

    def test_fan_out_fan_in_and_structured_handoff(self):
        team = self.store.create_team("workflow", "app")
        workflow = self.engine.create_workflow(team["id"], "audit-fix", {
            "stages": [
                {"id": "audit", "title": "Audit {item}", "brief": "Inspect {item}", "items": ["auth", "billing"]},
                {"id": "fix", "title": "Fix", "brief": "Apply fixes", "depends_on": ["audit"]},
            ]
        })
        run = self.engine.run_workflow(workflow["id"], {"ticket": "R-1"})
        self.assertEqual(run["status"], "running")
        first = self.store.list_tasks(team_id=team["id"])
        self.assertEqual([task["title"] for task in first], ["Audit auth", "Audit billing"])
        self.assertEqual(self.store.latest_run(team["id"])["status"], "running")
        for task in first:
            assigned, _root, _env = self.store.assign_task(task["id"], "codex")
            self.store.accept_task(task["id"], assigned["attempt"])
            self.store.complete_task(task["id"], summary=json.dumps({"item": task["title"], "ok": True}))
        self.engine.tick()
        all_tasks = self.store.list_tasks(team_id=team["id"])
        second = [task for task in all_tasks if task["title"] == "Fix"]
        self.assertEqual(len(second), 1)
        self.assertIn("Structured outputs from predecessor stages", second[0]["brief"])
        assigned, _root, _env = self.store.assign_task(second[0]["id"], "codex-2")
        self.store.accept_task(second[0]["id"], assigned["attempt"])
        self.store.complete_task(second[0]["id"], summary="fixed")
        self.engine.tick()
        final = self.engine.get_run(run["id"])
        self.assertEqual(final["status"], "completed")
        self.assertEqual([stage["status"] for stage in final["stages"]], ["completed", "completed"])

    def test_definition_rejects_cycles_and_invalid_stage_ids(self):
        team = self.store.create_team("validation", "app")
        with self.assertRaisesRegex(ValueError, "cyclic"):
            self.engine.create_workflow(team["id"], "cycle", {"stages": [
                {"id": "a", "depends_on": ["b"]}, {"id": "b", "depends_on": ["a"]}
            ]})
        with self.assertRaisesRegex(ValueError, "bad or duplicate"):
            self.engine.create_workflow(team["id"], "bad", {"stages": [{"id": "Not Valid"}]})

    def test_schedule_is_durable_and_toggleable(self):
        schedules = load("workflow_schedules", "sessions/workflow_schedules.py")
        team = self.store.create_team("scheduled", "app")
        workflow = self.engine.create_workflow(team["id"], "nightly", {"stages": [{"id": "run"}]})
        schedule = schedules.create(workflow["id"], 60)
        self.assertEqual(schedule["enabled"], 1)
        disabled = schedules.set_enabled(schedule["id"], False)
        self.assertEqual(disabled["enabled"], 0)
        self.assertEqual(schedules.list_schedules(workflow["id"])[0]["id"], schedule["id"])

    def test_policy_blocks_disallowed_task_and_tool(self):
        policy = load("policies", "sessions/policies.py")
        team = self.store.create_team("policy", "app")
        policy.set_policy(team["id"], {"allowed_tools": ["codex"], "allowed_roles": ["dev"], "max_priority": 1})
        with self.assertRaisesRegex(ValueError, "role"):
            self.store.create_task(team["id"], "bad role", role="qa", priority=1)
        with self.assertRaisesRegex(ValueError, "priority"):
            self.store.create_task(team["id"], "bad priority", role="dev", priority=2)
        task = self.store.create_task(team["id"], "allowed", role="dev", priority=1)
        with self.assertRaisesRegex(ValueError, "tool"):
            self.store.assign_task(task["id"], "omp")


if __name__ == "__main__":
    unittest.main()
