import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from providers import suggest


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        assert body["messages"][0]["content"].endswith("test")
        data = '{"strength":120,"keep":10,"zoom":111,"smooth":52}'
        if self.path == "/v1/messages":
            assert self.headers["x-api-key"] == "demo"
            r = {"content": [{"text": data}]}
        else:
            assert (
                self.path == "/v1/chat/completions"
                and self.headers["Authorization"] == "Bearer demo"
            )
            r = {"choices": [{"message": {"content": data}}]}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(r).encode())


class Test(unittest.TestCase):
    def test_protocols(self):
        with HTTPServer(("127.0.0.1", 0), Handler) as s:
            for name in ("Claude", "OpenAI"):
                threading.Thread(target=s.handle_request, daemon=True).start()
                self.assertEqual(
                    suggest(
                        name,
                        f"http://127.0.0.1:{s.server_port}/v1",
                        "model",
                        "demo",
                        "test",
                    )["strength"],
                    100,
                )
