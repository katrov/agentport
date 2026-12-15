import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class AntigravitySessionTest(unittest.TestCase):
    def test_startwm_has_selkies_marker(self):
        for name in ("selkies-startwm.sh", "selkies-startwm-wayland.sh"):
            text = (ROOT / "desktop" / name).read_text(encoding="utf-8")
            self.assertIn("\n# selkies-session\n", text, name)

    def test_autostarts_launch_antigravity_in_workspace(self):
        for name in ("antigravity-autostart", "antigravity-autostart-wayland"):
            text = (ROOT / "desktop" / name).read_text(encoding="utf-8")
            self.assertIn("/usr/bin/antigravity", text, name)
            self.assertIn("/workspace", text, name)


if __name__ == "__main__":
    unittest.main()
