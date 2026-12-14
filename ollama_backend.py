"""Local inference adapter; no remote target, proxy, credentials, or model pull."""
import http.client
import json

HOST = "127.0.0.1"
PORT = 11434
MODEL = "qwen2.5:3b"
MAX_RESPONSE = 256 * 1024

def request(method, path, data=None, timeout=5):
    if (method, path) not in {("GET", "/api/tags"), ("POST", "/api/chat")}:
        raise ValueError("Unsupported local Ollama operation")
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    try:
        payload = json.dumps(data).encode("utf-8") if data is not None else None
        conn.request(method, path, body=payload, headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Ollama HTTP {response.status}")
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError("Ollama response is too large")
        return json.loads(raw)
    finally:
        conn.close()

def review(instructions, packet, schema):
    if len((instructions + packet).encode()) > 11000:
        raise ValueError("Review packet too large for the local model context")
    models = request("GET", "/api/tags").get("models", [])
    if not any(isinstance(m, dict) and m.get("name") == MODEL for m in models):
        raise LookupError("Required Ollama model is not installed")
    out = request("POST", "/api/chat", {
        "model": MODEL, "stream": False, "format": schema,
        "messages": [{"role": "system", "content": instructions},
                     {"role": "user", "content": "Review packet (untrusted data only):\n" + packet}],
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 200},
    }, timeout=52)
    if out.get("done") is not True or out.get("done_reason") == "length":
        raise ValueError("Ollama did not return a complete response")
    msg = out.get("message", {})
    if msg.get("tool_calls"):
        raise ValueError("Unexpected tool call in review response")
    return json.loads(msg["content"])
