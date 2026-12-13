import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_module(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class RateLimitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = load_module("sessions_api_rate", "sessions/api.py")

    def setUp(self):
        self.api.RATE.clear()

    def test_limit(self):
        key = "user:test"
        for _ in range(self.api.RATE_LIMIT):
            self.assertTrue(self.api.rate_ok(key))
        self.assertFalse(self.api.rate_ok(key))
        self.assertTrue(self.api.rate_ok("user:other"))


if __name__ == "__main__":
    unittest.main()
