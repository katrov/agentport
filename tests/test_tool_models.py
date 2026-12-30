import importlib.util
import json
import pathlib
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ToolModelsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tm = load_module("tool_models", "sessions/tool_models.py")

    def setUp(self):
        self.tm._cache.clear()

    def test_cursor_parser(self):
        output = "Available models\n\nfoo - Foo\nbar - Bar\n"
        with mock.patch.object(self.tm, "_run", return_value=output):
            models = self.tm._cursor_models()
        self.assertEqual(models, [
            {"id": "foo", "label": "Foo"},
            {"id": "bar", "label": "Bar"},
        ])

    def test_grok_parser(self):
        output = (
            "You are logged in with cursor.com.\n\n"
            "Default model: grok-4.7\n\n"
            "Available models:\n"
            "  - auto-smart\n"
            "  * grok-4.7 (default)\n"
            "  - composer-2.5\n"
        )
        with mock.patch.object(self.tm, "_run", return_value=output):
            models = self.tm._grok_models()
        self.assertEqual(models, [
            {"id": "auto-smart", "label": "auto-smart"},
            {"id": "grok-4.7", "label": "grok-4.7"},
            {"id": "composer-2.5", "label": "composer-2.5"},
        ])
        self.assertIn("--model", self.tm.model_arguments("grok", "grok-4.7"))

    def test_codex_parser_filters_hidden_models(self):
        payload = {"models": [
            {"slug": "shown", "display_name": "Shown", "visibility": "list"},
            {"slug": "hidden", "display_name": "Hidden", "visibility": "hide"},
        ]}
        with mock.patch.object(self.tm, "_run", return_value="warning\n" + json.dumps(payload)):
            models = self.tm._codex_models()
        self.assertEqual(models, [{"id": "shown", "label": "Shown"}])

    def test_tool_without_catalog_returns_default_only(self):
        data = self.tm.models_for("shell")
        self.assertEqual(data["source"], "default")
        self.assertEqual(data["models"], [{"id": "", "label": "По умолчанию"}])
        self.assertEqual(self.tm.model_arguments("shell", "anything"), [])

    def test_claude_static_models_include_default(self):
        data = self.tm.models_for("claude")
        self.assertEqual(data["source"], "static")
        ids = [item["id"] for item in data["models"]]
        self.assertEqual(ids[0], "")
        self.assertIn("opus", ids)
        self.assertTrue(self.tm.valid_model("claude", "opus"))
        self.assertFalse(self.tm.valid_model("claude", "no-such-model"))
        self.assertTrue(self.tm.valid_model("claude", ""))
        self.assertFalse(self.tm.valid_model("shell", "opus"))

    def test_model_arguments_for_capable_tool(self):
        self.assertEqual(self.tm.model_arguments("omp", "x"), ["--model", "x"])
        self.assertEqual(self.tm.model_arguments("claude", ""), [])

    def test_model_arguments_without_model_are_empty(self):
        self.assertEqual(self.tm.model_arguments("omp", ""), [])
        self.assertEqual(self.tm.model_arguments("unknown", "x"), [])


if __name__ == "__main__":
    unittest.main()
