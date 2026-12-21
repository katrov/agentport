import base64
import hashlib
import http.server
import json
import os
import pathlib
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FAKE_PNG = b"\x89PNG\r\n\x1a\nfake"


def recv_exact(conn, size):
    data = b""
    while len(data) < size:
        chunk = conn.recv(size - len(data))
        if not chunk:
            raise OSError("socket closed")
        data += chunk
    return data


class _FakeWs:
    """Минимальный WebSocket-сервер с одним CDP-ответом Page.captureScreenshot."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.error = None

    def start(self):
        self.thread.start()

    def serve(self):
        try:
            conn, _ = self.sock.accept()
            with conn:
                request = b""
                while b"\r\n\r\n" not in request:
                    request += conn.recv(4096)
                key = ""
                for line in request.decode("latin1").split("\r\n"):
                    if line.lower().startswith("sec-websocket-key:"):
                        key = line.split(":", 1)[1].strip()
                accept = base64.b64encode(
                    hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
                ).decode()
                conn.sendall((
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode())
                first, second = recv_exact(conn, 2)
                if first & 0x0F != 1:
                    raise OSError("expected text frame")
                length = second & 0x7F
                if length == 126:
                    length = int.from_bytes(recv_exact(conn, 2), "big")
                elif length == 127:
                    length = int.from_bytes(recv_exact(conn, 8), "big")
                mask = recv_exact(conn, 4)
                payload = bytearray(recv_exact(conn, length))
                for i in range(length):
                    payload[i] ^= mask[i % 4]
                command = json.loads(payload)
                if command.get("method") != "Page.captureScreenshot":
                    raise OSError("unexpected CDP command")
                body = json.dumps({
                    "id": command["id"],
                    "result": {"data": base64.b64encode(FAKE_PNG).decode()},
                }).encode()
                frame = bytearray([0x81])
                if len(body) < 126:
                    frame.append(len(body))
                elif len(body) < 65536:
                    frame.extend([126, len(body) >> 8, len(body) & 0xFF])
                else:
                    frame.append(127)
                    frame.extend(len(body).to_bytes(8, "big"))
                conn.sendall(bytes(frame) + body)
        except Exception as exc:  # noqa: BLE001 - сохраняем для ассерта в тесте
            self.error = exc

    def close(self):
        self.sock.close()


class _Handler(http.server.BaseHTTPRequestHandler):
    tabs = []

    def do_GET(self):  # noqa: N802
        if self.path != "/json/list":
            self.send_error(404)
            return
        body = json.dumps(type(self).tabs).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


@unittest.skipIf(os.name == "nt" or not shutil.which("node"), "Node.js required")
class AgentBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = _FakeWs()
        cls.ws.start()
        _Handler.tabs = [
            {"id": "one", "type": "page", "title": "Example",
             "url": "https://example.com",
             "webSocketDebuggerUrl": f"ws://127.0.0.1:{cls.ws.port}/one"},
            {"id": "worker", "type": "service_worker", "title": "SW",
             "url": "https://example.com/sw.js",
             "webSocketDebuggerUrl": f"ws://127.0.0.1:{cls.ws.port}/sw"},
        ]
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.ws.close()

    def test_tabs_json_filters_pages(self):
        env = os.environ.copy()
        env["BROWSER_CDP_URL"] = f"http://127.0.0.1:{self.server.server_address[1]}"
        env["NO_PROXY"] = "*"
        env["no_proxy"] = "*"
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                    "http_proxy", "https_proxy", "all_proxy"):
            env.pop(key, None)
        result = subprocess.run(
            ["node", str(ROOT / "scripts" / "agentport-browser.js"), "tabs", "--json"],
            env=env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        tabs = json.loads(result.stdout)
        self.assertEqual(tabs, [{
            "id": "one", "title": "Example", "url": "https://example.com",
        }])

    def test_unknown_command_fails(self):
        env = os.environ.copy()
        env["BROWSER_CDP_URL"] = f"http://127.0.0.1:{self.server.server_address[1]}"
        result = subprocess.run(
            ["node", str(ROOT / "scripts" / "agentport-browser.js"), "nope"],
            env=env, capture_output=True, text=True, timeout=30,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("неизвестная команда", result.stderr)

    def test_screenshot_png(self):
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            out = fh.name
        pathlib.Path(out).unlink()
        env = os.environ.copy()
        env["BROWSER_CDP_URL"] = f"http://127.0.0.1:{self.server.server_address[1]}"
        env["NO_PROXY"] = "*"
        env["no_proxy"] = "*"
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                    "http_proxy", "https_proxy", "all_proxy"):
            env.pop(key, None)
        try:
            result = subprocess.run(
                ["node", str(ROOT / "scripts" / "agentport-browser.js"),
                 "screenshot", "--url", "example.com", "--out", out],
                env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(pathlib.Path(out).read_bytes(), FAKE_PNG)
            self.assertEqual(result.stdout.strip(), out)
            self.assertIsNone(self.ws.error)
        finally:
            pathlib.Path(out).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
