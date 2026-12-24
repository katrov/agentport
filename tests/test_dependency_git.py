import importlib.util
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("dependency_git", ROOT / "sessions/dependency_git.py")
dependency_git = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dependency_git)


class DependencyGitTest(unittest.TestCase):
    def git(self, *args):
        return subprocess.run(
            ["git", "-C", self.repo, *args], check=True, capture_output=True, text=True, timeout=60,
        ).stdout.strip()

    def commit(self, path, text):
        (self.repo / path).write_text(text, encoding="utf-8")
        self.git("add", path)
        self.git("commit", "-m", path)
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = pathlib.Path(temp.name)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "AgentPort")
        self.git("config", "user.email", "agent@agentport.local")
        self.base = self.commit("shared", "initial\n")

    def checkout_state(self):
        return (
            self.git("worktree", "list", "--porcelain"), self.git("show-ref"),
            self.git("diff", "--cached"), self.git("diff"), self.git("status", "--porcelain"),
        )

    def test_linear_history_fast_forwards_and_never_rewinds(self):
        self.assertEqual(dependency_git.prepare_base(self.repo, "main", []), self.base)
        first = self.commit("a", "one")
        second = self.commit("b", "two")
        self.assertEqual(dependency_git.prepare_base(self.repo, self.base, [second, first, second]), second)
        self.assertEqual(dependency_git.prepare_base(self.repo, "refs/heads/main", [first]), second)

    def test_diverged_results_include_base_and_preserve_dirty_checkout(self):
        self.git("switch", "-c", "first")
        first = self.commit("a", "one")
        self.git("switch", "-c", "second", self.base)
        second = self.commit("b", "two")
        self.git("switch", "main")
        main = self.commit("shared", "new base\n")
        (self.repo / "shared").write_text("staged\n", encoding="utf-8")
        self.git("add", "shared")
        (self.repo / "shared").write_text("unstaged\n", encoding="utf-8")
        (self.repo / "a").write_text("local", encoding="utf-8")
        before = self.checkout_state()

        result = dependency_git.prepare_base(self.repo, "main", [first, second, first])

        self.assertEqual(self.checkout_state(), before)
        self.assertEqual((self.repo / "a").read_text(encoding="utf-8"), "local")
        for ancestor in (main, first, second):
            self.git("merge-base", "--is-ancestor", ancestor, result)
        self.assertEqual(self.git("show", f"{result}:a"), "one")
        self.assertEqual(self.git("show", f"{result}:b"), "two")
        self.assertEqual(self.git("show", f"{result}:shared"), "new base")

    def test_conflict_leaves_no_merge_or_temporary_worktree(self):
        self.git("switch", "-c", "dependency")
        other = self.commit("shared", "dependency\n")
        self.git("switch", "main")
        self.commit("shared", "main\n")
        before = self.checkout_state()
        with self.assertRaisesRegex(RuntimeError, "shared"):
            dependency_git.prepare_base(self.repo, "main", [other])
        self.assertEqual(self.checkout_state(), before)
        self.assertFalse((self.repo / ".git/MERGE_HEAD").exists())

    def test_transitive_result_can_already_resolve_a_conflict(self):
        self.git("switch", "-c", "dependency")
        first = self.commit("shared", "first\n")
        self.git("switch", "main")
        second = self.commit("shared", "second\n")
        self.git("merge", "-X", "ours", "-m", "resolve dependency", first)
        resolved = self.git("rev-parse", "HEAD")
        result = dependency_git.prepare_base(self.repo, self.base, [first, second, resolved])
        self.assertEqual(result, resolved)

    def test_missing_base_or_dependency_is_reported(self):
        for base, commits in (("missing", []), ("main", ["missing"])):
            with self.subTest(base=base), self.assertRaisesRegex(RuntimeError, "missing"):
                dependency_git.prepare_base(self.repo, base, commits)


if __name__ == "__main__":
    unittest.main()
