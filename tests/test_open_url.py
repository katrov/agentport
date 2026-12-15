import http.server
import os
import pathlib
import shutil
import subprocess
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _PutHandler(http.server.BaseHTTPRequestHandler):
    requests = []

    def do_PUT(self):  # noqa: N802
        type(self).requests.append((self.command, self.path))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, fmt, *args):
        pass


@unittest.skipIf(os.name == "nt", "POSIX shell scripts")
class OpenUrlTest(unittest.TestCase):
    def open_in_browser(self, script, tools):
        missing = [tool for tool in tools if not shutil.which(tool)]
        if missing:
            self.skipTest("missing tools: " + ", ".join(missing))

        _PutHandler.requests = []
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _PutHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env = os.environ.copy()
            env["BROWSER_CDP_URL"] = "http://127.0.0.1:%d" % server.server_address[1]
            env["NO_PROXY"] = "*"
            env["no_proxy"] = "*"
            for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                        "http_proxy", "https_proxy", "all_proxy"):
                env.pop(key, None)
            result = subprocess.run(
                [str(ROOT / script), "https://example.com"],
                env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                _PutHandler.requests,
                [("PUT", "/json/new?https%3A%2F%2Fexample.com")],
            )
        finally:
            server.shutdown()
            server.server_close()

    def test_open_url_uses_cdp(self):
        self.open_in_browser("bin/open-url", ["curl", "python3"])

    def test_xdg_open_uses_cdp(self):
        self.open_in_browser("desktop/xdg-open", ["curl", "node"])


if __name__ == "__main__":
    unittest.main()
