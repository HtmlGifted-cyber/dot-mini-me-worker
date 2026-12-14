import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ollama_backend as backend

calls = []
installed = True
class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        calls.append(("GET", self.path))
        self.reply({"models": [{"name":backend.MODEL}] if installed else []})

    def do_POST(self):
        calls.append(("POST", self.path))
        p = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert p["model"] == "qwen2.5:3b" and p["stream"] is False
        assert p["messages"][0]["content"] == "Pinned guidance."
        assert "local evidence" in p["messages"][1]["content"]
        assert p["format"] == {"type":"object"} and "tools" not in p
        result = json.dumps({"verdict":"FIX","evidence":"Local only","next_step":"Narrow claim"})
        self.reply({"done":True,"done_reason":"stop","message":{"content":result}})

with HTTPServer(("127.0.0.1", 0), Fixture) as server:
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with patch.object(backend, "PORT", server.server_port):
            assert backend.review("Pinned guidance.", "local evidence", {"type":"object"})["verdict"] == "FIX"
            assert calls == [("GET","/api/tags"),("POST","/api/chat")]
            installed = False
            try:
                backend.review("Pinned guidance.", "local evidence", {"type":"object"})
            except LookupError:
                pass
            else:
                raise AssertionError("model absence not detected")
            assert calls[-1] == ("GET","/api/tags") and len(calls) == 3
    finally:
        server.shutdown()
        t.join()
print("PASS: local request shape, exact model, and no inference when missing")
